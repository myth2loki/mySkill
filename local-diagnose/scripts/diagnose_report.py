#!/usr/bin/env python3
r"""诊断报告:diff 文件 ↔ session 文件操作匹配,生成可读报告。

匹配规则(复用 search_index 的 basename 匹配,兼容 Unix/Windows 路径):
  - 默认按 basename 精确匹配(纯文件名 / Unix 后缀 /xxx / Windows 后缀 \xxx)
  - file_op.file_path 为空时跳过(Bash 命令类无明确路径)
"""
from __future__ import annotations

import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

from file_op_extractor import FileOp
from local_session_scanner import LocalSession
from repo_locator import TagRange


@dataclass
class FileHit:
    """一个 diff 文件被命中的情况。"""
    diff_path: str
    status: str
    matched: bool = False
    # session_id -> [(op, method, timestamp)]
    sessions: dict[str, list[tuple[str, str, Optional[str]]]] = field(default_factory=dict)


def basename_match(target: str, file_path: str) -> bool:
    """basename 精确匹配,兼容 Unix/Windows 路径后缀。"""
    t = target.lower()
    fp = file_path.lower()
    if not t or not fp:
        return False
    return (
        fp == t
        or fp.endswith("/" + t)
        or fp.endswith("\\" + t)
    )


def match_files(
    diff_files: list[dict],
    file_ops: list[FileOp],
) -> list[FileHit]:
    """把 diff 文件与提取到的文件操作做匹配。"""
    # 按 basename 建索引,加速查找
    ops_by_basename: dict[str, list[FileOp]] = defaultdict(list)
    for op in file_ops:
        if not op.file_path:
            continue
        base = op.file_path.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if base:
            ops_by_basename[base].append(op)

    hits: list[FileHit] = []
    for f in diff_files:
        diff_path = f["path"]
        status = f.get("status", "?")
        hit = FileHit(diff_path=diff_path, status=status)
        base = diff_path.replace("\\", "/").rsplit("/", 1)[-1].lower()
        candidates = ops_by_basename.get(base, [])
        if candidates:
            hit.matched = True
            for op in candidates:
                hit.sessions.setdefault(op.session_id, []).append(
                    (op.op, op.method, op.timestamp)
                )
        hits.append(hit)
    return hits


def _session_source_lookup(sessions: list[LocalSession]) -> dict[str, LocalSession]:
    return {s.session_id: s for s in sessions}


def _normalize_iso(ts: Optional[str]) -> Optional[str]:
    """归一化 ISO 时间为可比较的 UTC 串(统一时区后做字符串比较)。

    'Z' 后缀转 '+00:00';解析失败原样返回。
    """
    if not ts:
        return None
    text = ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return text


def _is_source_session(sess_start: Optional[str], latest_commit_time: Optional[str]) -> bool:
    """session 是否为「来源」:起始时间 ≤ 区间最晚 commit 时间。

    用 datetime 归一化到 UTC 比较,避免时区差异导致的误判。
    无法比较时默认 True(归为来源,避免漏判)。
    """
    import datetime as dt
    s = _normalize_iso(sess_start)
    c = _normalize_iso(latest_commit_time)
    if not s or not c:
        return True
    try:
        sd = dt.datetime.fromisoformat(s)
        cd = dt.datetime.fromisoformat(c)
        if sd.tzinfo is None:
            sd = sd.replace(tzinfo=dt.timezone.utc)
        if cd.tzinfo is None:
            cd = cd.replace(tzinfo=dt.timezone.utc)
        return sd <= cd
    except Exception:
        return True


def _normalize_path(p: Optional[str]) -> str:
    """路径归一化:小写 + 统一反斜杠为正斜杠 + 去尾斜杠,用于目录对比。"""
    if not p:
        return ""
    return p.strip().lower().replace("\\", "/").rstrip("/")


def render_report(
    tag_range: TagRange,
    sessions: list[LocalSession],
    hits: list[FileHit],
    window_start: Optional[str],
    now_iso: str,
    mode: str,
    repo_dir: Optional[str] = None,
    leak_map: Optional[dict] = None,
) -> str:
    """生成文本报告。"""
    lines: list[str] = []
    lines.append("══════════════════════════════════════════════")
    lines.append("          本地出码率排查报告")
    lines.append("══════════════════════════════════════════════")
    lines.append(f"当前 Tag:    {tag_range.current_tag}  ({tag_range.current_tag_date})")
    lines.append(f"上一个 Tag:  {tag_range.prev_tag or '(无)'}")
    lines.append(f"区间 commit: {len(tag_range.commits)} 个")
    if tag_range.earliest_commit_time:
        lines.append(f"区间最早 commit: {tag_range.earliest_commit_time}")
    if tag_range.latest_commit_time:
        lines.append(f"区间最晚 commit: {tag_range.latest_commit_time}")
    lines.append(f"变更文件数:  {len(tag_range.diff_files)}")
    lines.append("")

    if tag_range.prev_tag is None:
        lines.append("⚠️ 未找到上一个 r-tag,无法计算 diff 区间。")
        lines.append("   请确认仓库使用 r-tag 规范,或用 --tag 显式指定。")
        return "\n".join(lines)

    lines.append(f"扫描模式:    {mode}")
    if window_start:
        lines.append(f"时间窗口:    {window_start}  →  {now_iso}")
    else:
        lines.append(f"时间窗口:    全量  →  {now_iso}")
    n_claude = sum(1 for s in sessions if s.source == "claude")
    n_codex = sum(1 for s in sessions if s.source == "codex")
    lines.append(f"命中 session: {len(sessions)} 个 (Claude {n_claude} / Codex {n_codex})")
    lines.append("")

    matched = [h for h in hits if h.matched]
    unmatched = [h for h in hits if not h.matched]
    lines.append("── 变更文件 ↔ Session 命中 ──")
    if not matched:
        lines.append("(无文件命中 session)")
    src_lookup = _session_source_lookup(sessions)
    latest_commit = tag_range.latest_commit_time
    src_total = 0   # 来源 session 计数(去重)
    later_total = 0  # 后续 session 计数(去重)
    for h in matched:
        # 先统计该文件各 session 的上报状态,用于标题行汇总
        file_sessions = []
        for sid, ops in h.sessions.items():
            sess = src_lookup.get(sid)
            start = sess.start_time if sess and sess.start_time else None
            is_source = _is_source_session(start, latest_commit)
            leak = leak_map.get(sid) if leak_map else None
            will_upload = leak.will_upload if leak else None
            file_sessions.append((is_source, start or "", sid, sess, ops, will_upload, leak))
        # 来源在前;同组按时间升序
        file_sessions.sort(key=lambda e: (not e[0], e[1]))
        up_n = sum(1 for *_, w, _ in file_sessions if w is True)
        no_n = sum(1 for *_, w, _ in file_sessions if w is False)
        unk_n = sum(1 for *_, w, _ in file_sessions if w is None)
        # 标题行:文件 + session 数 + 上报汇总
        parts = []
        if up_n: parts.append(f"上报 {up_n}")
        if no_n: parts.append(f"未上报 {no_n}")
        if unk_n: parts.append(f"未知 {unk_n}")
        upload_summary = "(" + " / ".join(parts) + ")" if parts else ""
        leak_file_mark = " ⚠" if no_n > 0 else ""
        header = f"{h.diff_path}  ({h.status})"
        if upload_summary:
            header += f"  — {len(file_sessions)} session {upload_summary}"
        lines.append(f"● {leak_file_mark}{header}".rstrip())
        # 每个 session 一个结构化列表项
        for is_source, start_raw, sid, sess, ops, will_upload, leak in file_sessions:
            tag = f"{sess.source} {sid}" if sess else sid
            start = start_raw[:19] if start_raw else "?"
            mark = "✓来源"  # 窗口上界=latest_commit,扫到的 session 均为来源
            cwd = sess.cwd if sess and sess.cwd else ""
            if will_upload is True:
                up_mark = "✓上报"
            elif will_upload is False:
                up_mark = "✗未上报"
            else:
                up_mark = "未知"
            op_counter: dict[tuple[str, str], int] = defaultdict(int)
            for op, method, _ in ops:
                op_counter[(op, method)] += 1
            summary = ", ".join(f"{m}×{c}" for (_, m), c in sorted(op_counter.items()))
            lines.append(f"  ┌ [{mark}] [{up_mark}] {tag}")
            lines.append(f"  │  时间: {start}")
            lines.append(f"  │  改动: {summary}")
            if cwd:
                lines.append(f"  │  目录: {cwd}")
            # 未上报:显示原因
            if will_upload is False and leak:
                reason = leak.reason.replace("FAIL: ", "").replace("PASS: ", "")
                lines.append(f"  │  ⚠ 未上报原因: {reason}")
            # 漏报:被过滤但改了 qunar 仓库文件
            if leak and leak.is_leaked:
                repos_desc = ", ".join(
                    f"{k.split(':')[-1].replace('.git','')}({v}个文件)"
                    for k, v in leak.qunar_repos_edited.items()
                )
                lines.append(f"  │  ⚠ 漏报:虽未上报,但改了 qunar 仓库文件 [{repos_desc}]")
            lines.append(f"  └")
    lines.append("")

    if unmatched:
        lines.append("── 未命中文件 ──")
        for h in unmatched:
            lines.append(f"[✗] {h.diff_path}  ({h.status})")
        lines.append("")

    # 统计命中 session(全局去重)。窗口上界=latest_commit,扫到的都是来源 session。
    seen_sessions: set[str] = set()
    for h in matched:
        for sid in h.sessions:
            seen_sessions.add(sid)
    src_total = len(seen_sessions)

    # 操作目录分布:如实列出命中 session 的 cwd,不预判相关性。
    # 跨仓库操作是用户真实会有的行为(不规范但存在),工具只呈现事实,由用户判断。
    # 同一仓库可能有多个 clone(路径不同但 basename 同),按 basename 归类。
    repo_norm = _normalize_path(repo_dir)
    repo_base = repo_norm.rsplit("/", 1)[-1] if repo_norm else ""
    # cwd_base -> [(session_id, cwd, is_source)]
    cwd_groups: dict[str, list[tuple[str, str, bool]]] = {}
    seen_sid: set[str] = set()
    for h in matched:
        for sid in h.sessions:
            if sid in seen_sid:
                continue
            seen_sid.add(sid)
            sess = src_lookup.get(sid)
            if not sess or not sess.cwd:
                continue
            sess_cwd = sess.cwd
            sess_base = _normalize_path(sess_cwd).rsplit("/", 1)[-1] or "(未知)"
            cwd_groups.setdefault(sess_base, []).append((sid, sess_cwd))

    lines.append("── 汇总 ──")
    lines.append(f"命中文件: {len(matched)}/{len(hits)}")
    lines.append(f"未命中:   {len(unmatched)}/{len(hits)}")
    if latest_commit:
        lines.append(f"来源 session: {src_total} 个 (时间 ≤ 区间最晚 commit {latest_commit[:19]})")
    if repo_dir:
        lines.append(f"排查仓库目录: {repo_dir}")

    # 漏报统计:被过滤 + 改了 qunar 仓库文件的 session
    if leak_map:
        leaked_sessions = [r for r in leak_map.values() if r.is_leaked]
        if leaked_sessions:
            lines.append("")
            lines.append(f"⚠️ 潜在漏报: {len(leaked_sessions)} 个 session (被 qunar 过滤,但改了 qunar 仓库文件)")
            lines.append("   这些 session 对 qunar 仓库的代码贡献未被服务端统计,排查出码率时重点关注")
            for r in leaked_sessions:
                repos_desc = ", ".join(
                    f"{k.split(':')[-1].replace('.git','')}({v}个文件)"
                    for k, v in r.qunar_repos_edited.items()
                )
                lines.append(f"   • {r.source} {r.session_id}  cwd: {r.cwd}")
                lines.append(f"     改了 qunar 仓库: {repos_desc}")

    # 操作目录分布:按 basename 归类列出
    if cwd_groups:
        lines.append("")
        lines.append("── 操作目录分布 ──")
        for base in sorted(cwd_groups.keys()):
            entries = cwd_groups[base]
            tag = base if base == repo_base else f"{base} (跨仓库操作)"
            lines.append(f"• 仓库 {tag}  — {len(entries)} 个 session")
            for sid, cwd in entries:
                lines.append(f"    - {sid}  cwd: {cwd}")
    if mode == "recent" and unmatched:
        lines.append("")
        lines.append(f"⚠️ {len(unmatched)} 个文件在近7天无 session 命中")
        lines.append("   建议: 加 --all 重试全量扫描,或用 --tag 显式指定区间")

    return "\n".join(lines)
