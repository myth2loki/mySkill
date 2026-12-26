#!/usr/bin/env python3
"""本地出码率排查工具 —— 主入口

根据本地 git 仓库,找上一个 r-tag,计算两 tag 间 diff,再查询本机 Claude/Codex
session 记录,找出每个改动文件对应的 session。

流程:
  ① repo_locator:   定位 current_tag + prev_tag,算 diff 与区间最早 commit 时间
  ② 时间窗口:       earliest_commit_time 往前回溯 N 天(默认 7),或全量
  ③ scanner:        扫本机 session,按时间窗口过滤
  ④ extractor:      从每个 session 提取文件操作(Edit/Write/patch_apply_end/apply_patch)
  ⑤ report:         diff 文件 ↔ session 文件操作匹配,输出报告

用法:
  # 默认:最新 r-tag,近7天窗口
  python local_diagnose.py /path/to/repo

  # 指定 tag
  python local_diagnose.py /path/to/repo --tag r-260709-114026-yiming.chang

  # 全量扫描(不限时间窗口)
  python local_diagnose.py /path/to/repo --all

  # 自定义回溯天数
  python local_diagnose.py /path/to/repo --recent-days 14
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from typing import Optional
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

# 同目录 import
sys.path.insert(0, str(Path(__file__).parent))
from repo_locator import TagRange, analyze_tag_range, is_git_repo  # noqa: E402
from local_session_scanner import LocalSession, _read_jsonl, scan_local_sessions  # noqa: E402
from file_op_extractor import FileOp, extract_ops_from_lines  # noqa: E402
from diagnose_report import match_files, render_report  # noqa: E402
from session_detail import build_detail_for_session, find_session_file, render_session_detail  # noqa: E402
from upload_checker import (
    UploadCheckResult,
    check_session_upload,
    enrich_leak_analysis,
    render_upload_report,
)  # noqa: E402

PKG_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PKG_ROOT / "config.json"


def load_config() -> dict:
    if CONFIG_PATH.exists():
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def get_tz(cfg: dict) -> dt.tzinfo:
    name = os.environ.get("LOCAL_DIAGNOSE_TZ") or cfg.get("timezone", "Asia/Shanghai")
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return dt.timezone(dt.timedelta(hours=8))


def now_iso_local(tz: dt.tzinfo) -> str:
    # 注意:本脚本运行在真实环境,使用 datetime.now 是合理的
    return dt.datetime.now(tz).isoformat()


def _to_local_iso(iso_str: str, tz: dt.tzinfo) -> str:
    """把任意 ISO 时间串转成本地时区 ISO 串,便于与 now 比较。"""
    text = iso_str.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(tz).isoformat()
    except Exception:
        return iso_str


def compute_window_start(
    tag_range: TagRange,
    mode: str,
    recent_days: int,
    tz: dt.tzinfo,
) -> str | None:
    """计算时间窗口下界。recent 模式 = 区间最早 commit - N 天;all 模式 = None。"""
    if mode == "all":
        return None
    anchor = tag_range.earliest_commit_time or tag_range.current_tag_date
    if not anchor:
        return None
    anchor_iso = _to_local_iso(anchor, tz)
    try:
        anchor_dt = dt.datetime.fromisoformat(anchor_iso)
    except Exception:
        return None
    return (anchor_dt - dt.timedelta(days=recent_days)).isoformat()


def compute_window_end(tag_range: TagRange, tz: dt.tzinfo) -> str | None:
    """计算时间窗口上界 = 区间最晚 commit 时间(代码合并完成时间)。

    排查一个 tag 的出码率,只关心产出这些代码的 session —— 它们必然在 commit 之前
    或当时,不可能在 commit 之后。故上界用 latest_commit_time 而非 now,
    避免扫到 commit 之后的无关 session。
    """
    anchor = tag_range.latest_commit_time or tag_range.earliest_commit_time
    if not anchor:
        return None
    return _to_local_iso(anchor, tz)


def extract_all_ops(sessions: list[LocalSession]) -> list[FileOp]:
    """对每个候选 session 提取文件操作。"""
    all_ops: list[FileOp] = []
    for sess in sessions:
        lines = _read_jsonl(sess.file_path)
        if not lines:
            continue
        all_ops.extend(extract_ops_from_lines(lines, sess.source, sess.session_id))
    return all_ops


def _locate_session(session_id: str, cfg: dict) -> Optional[LocalSession]:
    """按 session_id 直接定位本机 session 文件(不全量扫描)。

    Claude: 文件名即 session_id,用 glob 找所有 .jsonl 后按 stem 精确匹配。
    Codex:  文件名可能含 session_id(rollout-...-{uuid}),先按文件名匹配;
            不命中再遍历读 session_meta.payload.id。
    """
    import glob as _glob
    from local_session_scanner import _claude_session_time, _codex_session_meta
    local = cfg.get("local", {})
    sid = session_id.strip()

    # Claude: 文件名 == session_id.jsonl
    for pattern in local.get("claude_glob", ["~/.claude/projects/**/*.jsonl"]):
        for path in _glob.glob(os.path.expanduser(pattern), recursive=True):
            if Path(path).stem != sid:
                continue
            lines = _read_jsonl(path)
            start, end, _, cwd = _claude_session_time(lines)
            return LocalSession("claude", sid, path, start, end, cwd)

    # Codex: 先按文件名含 sid 匹配,再兜底遍历 session_meta.id
    for pattern in local.get("codex_glob", ["~/.codex/sessions/**/*.jsonl"]):
        for path in _glob.glob(os.path.expanduser(pattern), recursive=True):
            if sid not in Path(path).name:
                continue
            lines = _read_jsonl(path)
            start, end, meta_id, cwd = _codex_session_meta(lines)
            if meta_id == sid or sid in Path(path).stem:
                return LocalSession("codex", meta_id or sid, path, start, end, cwd)

    # Codex 兜底:遍历读 session_meta.id
    for pattern in local.get("codex_glob", ["~/.codex/sessions/**/*.jsonl"]):
        for path in _glob.glob(os.path.expanduser(pattern), recursive=True):
            lines = _read_jsonl(path)
            start, end, meta_id, cwd = _codex_session_meta(lines)
            if meta_id == sid:
                return LocalSession("codex", meta_id, path, start, end, cwd)
    return None


def run_detail(session_id: str, output: Optional[str], cfg: dict, tz: dt.tzinfo) -> int:
    """导出指定 session 的完整改动明细。"""
    print(f"▸ 定位 session: {session_id}")
    session = _locate_session(session_id, cfg)
    if session is None:
        print(f"❌ 未找到 session: {session_id}")
        print("   请确认 session_id 正确,且本机存在对应的 Claude/Codex 记录。")
        return 1
    print(f"  来源: {session.source}")
    print(f"  文件: {session.file_path}")
    print(f"  起止: {session.start_time or '?'} ~ {session.end_time or '?'}")

    print(f"▸ 提取改动明细...")
    lines, ops = build_detail_for_session(session)
    write_ops = [o for o in ops if o.op in {"C", "U", "D"}]
    print(f"  改动操作: {len(write_ops)} 条,读操作: {sum(1 for o in ops if o.op == 'R')} 条")

    report = render_session_detail(session, lines, ops)
    if output:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        with open(output, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"\n✅ 明细已导出: {output}")
    else:
        print()
        print(report)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="本地出码率排查:按 r-tag 区间 diff 找本机 session 改动",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("repo_dir", nargs="?", help="本地 git 仓库路径(--detail 模式可省略)")
    parser.add_argument("--tag", default=None, help="当前 r-tag,默认取最新 r-tag")
    parser.add_argument(
        "--mode", choices=["recent", "all"], default="recent",
        help="时间模式:recent=近N天(默认),all=全量",
    )
    parser.add_argument("--all", action="store_true", help="等价于 --mode all")
    parser.add_argument(
        "--recent-days", type=int, default=None,
        help="近N天回溯天数(默认读 config.recent_days=7)",
    )
    parser.add_argument(
        "--detail", default=None, metavar="SESSION_ID",
        help="导出指定 session 的完整改动明细(Markdown),便于交叉验证",
    )
    parser.add_argument(
        "--output", "-o", default=None,
        help="明细导出文件路径(配合 --detail 使用,默认输出到终端)",
    )
    parser.add_argument(
        "--check-upload", action="store_true",
        help="对命中的 session 做上报诊断:判断是否会被 qunar-dev-center 上报及原因",
    )
    parser.add_argument("--config", default=None, help="配置文件路径(默认 config.json)")
    args = parser.parse_args(argv)

    cfg_path = Path(args.config) if args.config else CONFIG_PATH
    if cfg_path.exists():
        with cfg_path.open("r", encoding="utf-8") as f:
            cfg = json.load(f)
    else:
        cfg = {}

    tz = get_tz(cfg)
    recent_days = args.recent_days if args.recent_days is not None else cfg.get("recent_days", 7)
    mode = "all" if args.all else args.mode

    # ── detail 模式:导出单个 session 的完整改动明细 ──
    if args.detail:
        return run_detail(args.detail, args.output, cfg, tz)

    if not args.repo_dir:
        parser.error("缺少仓库路径: 请提供 repo_dir,或使用 --detail <SESSION_ID>")

    repo_dir = str(Path(args.repo_dir).resolve())
    if not is_git_repo(repo_dir):
        print(f"❌ 不是 git 仓库: {repo_dir}", file=sys.stderr)
        return 1

    # ① tag 区间分析
    print(f"▸ 分析 tag 区间: {repo_dir}")
    # 先校验 tag 是否属于该仓库,给出友好提示而非 traceback
    if args.tag:
        import subprocess as _sp
        _check = _sp.run(
            ["git", "-C", repo_dir, "rev-parse", "--verify", args.tag],
            capture_output=True, text=True,
        )
        if _check.returncode != 0:
            print(f"❌ r-tag '{args.tag}' 不在仓库 {repo_dir} 里")
            print("   请确认 tag 名称或仓库路径是否正确。")
            print(f"   可用 tag 列表(按时间倒序前 10):")
            _tags = _sp.run(
                ["git", "-C", repo_dir, "tag", "--sort=-creatordate"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            for t in (_tags.stdout or "").splitlines()[:10]:
                print(f"     {t}")
            return 1
    tag_range = analyze_tag_range(repo_dir, args.tag)
    print(f"  当前 tag: {tag_range.current_tag}")
    print(f"  上一个 tag: {tag_range.prev_tag or '(无)'}")
    if tag_range.earliest_commit_time:
        print(f"  区间最早 commit: {tag_range.earliest_commit_time}")
    print(f"  变更文件数: {len(tag_range.diff_files)}")

    if tag_range.prev_tag is None:
        print("⚠️ 未找到上一个 r-tag,无法继续。", file=sys.stderr)
        return 1

    if not tag_range.diff_files:
        print("ℹ️ 两 tag 间无变更文件。")
        return 0

    # ② 时间窗口:上界用区间最晚 commit 时间(代码合并完成),不扫 commit 之后的 session
    now_iso = now_iso_local(tz)
    window_start = compute_window_start(tag_range, mode, recent_days, tz)
    window_end = compute_window_end(tag_range, tz) or now_iso
    print(f"▸ 时间窗口: {mode} ({window_start or '全量'} → {window_end[:19]})")
    if tag_range.latest_commit_time:
        print(f"  (上界 = 区间最晚 commit,不扫 commit 之后的 session)")

    # ③ 扫本机 session
    local = cfg.get("local", {})
    claude_globs = local.get("claude_glob", ["~/.claude/projects/**/*.jsonl"])
    codex_globs = local.get("codex_glob", ["~/.codex/sessions/**/*.jsonl"])
    print(f"▸ 扫描本机 session (Claude + Codex)...")
    sessions = scan_local_sessions(claude_globs, codex_globs, window_start, window_end)
    print(f"  命中 session: {len(sessions)} 个")

    # ④ 提取文件操作
    print(f"▸ 提取文件操作...")
    file_ops = extract_all_ops(sessions)
    print(f"  提取到文件操作: {len(file_ops)} 条")

    # ⑤ 匹配 + 报告
    print(f"▸ 匹配变更文件 ↔ session...")
    hits = match_files(tag_range.diff_files, file_ops)

    # 漏报分析:对命中 session 判断「被过滤 + 改了 qunar 仓库文件」
    print(f"▸ 漏报分析(被过滤但对 qunar 仓库有贡献的 session)...")
    src_lookup = {s.session_id: s for s in sessions}
    hit_session_ids: set[str] = set()
    for h in hits:
        if h.matched:
            hit_session_ids.update(h.sessions.keys())
    leak_map: dict[str, UploadCheckResult] = {}  # session_id -> 诊断结果
    check_results: list[UploadCheckResult] = []
    for sid in hit_session_ids:
        sess = src_lookup.get(sid)
        if not sess:
            continue
        lines = _read_jsonl(sess.file_path)
        sess_ops = extract_ops_from_lines(lines, sess.source, sess.session_id) if lines else []
        r = check_session_upload(sess)
        enrich_leak_analysis(r, sess_ops)
        check_results.append(r)
        leak_map[sid] = r
    leaked_n = sum(1 for r in check_results if r.is_leaked)
    print(f"  命中 session: {len(check_results)} 个,潜在漏报: {leaked_n} 个")

    report = render_report(
        tag_range, sessions, hits, window_start, window_end[:19], mode, repo_dir, leak_map
    )
    print()
    print(report)

    # ⑥ 上报诊断(可选):复用漏报分析的结果,输出完整诊断报告
    if args.check_upload:
        print()
        print("▸ 上报诊断 (qunar-dev-center 规则)...")
        if not check_results:
            print("  无命中 session,跳过上报诊断。")
            return 0
        upload_report = render_upload_report(check_results, repo_dir)
        print()
        print(upload_report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
