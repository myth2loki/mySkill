#!/usr/bin/env python3
r"""上报诊断器:按 qunar-dev-center 的上报规则,判断每个 session 是否会被上报。

复刻 qunar-dev-center 的三道关卡逻辑:
  ① 目录归属:文件必须在 ~/.claude/projects/ 或 ~/.codex/sessions/(本工具扫描范围一致,默认通过)
  ② 上下文解析:从文件内容解析 cwd 等路径候选,路径须真实存在,
                  且向上有 .git 或目录下有 .qunar-workspace 标记
  ③ 白名单:git 上下文 remoteUrl 须含 gitlab.corp.qunar.com;
            workspace 上下文(有 .qunar-workspace)直接放行,不查白名单

输出每个 session 的判定:PASS / FAIL(原因),并汇总问题。
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

from local_session_scanner import LocalSession, _read_jsonl

# qunar-dev-center 硬编码的上报白名单(src/lib/config.ts:10)
DEFAULT_GIT_REMOTE_ALLOWLIST = ["gitlab.corp.qunar.com"]

# 上下文解析时从 jsonl 内容抽取的路径候选 key(sessionContextResolver.ts:42-89)
PATH_CANDIDATE_KEYS = (
    "cwd", "workingDirectory", "working_directory",
    "workspacePath", "workspace", "projectPath", "projectRoot", "repoRoot",
)

WORKSPACE_MARKER = ".qunar-workspace"


@dataclass
class UploadCheckResult:
    """单个 session 的上报诊断结果。"""
    session_id: str
    source: str
    cwd: str
    will_upload: bool                 # 是否会被上报
    reason: str                       # PASS / FAIL 原因
    context_type: str = ""            # "git" | "workspace" | "none"
    remote_url: str = ""              # git 上下文的 remote
    workspace_path: str = ""          # workspace 上下文的根路径
    in_workspace: bool = False        # cwd 是否在某个 .qunar-workspace 工作空间下
    workspace_root: str = ""          # 所在 workspace 的根路径(若有)
    problems: list[str] = field(default_factory=list)  # 具体问题清单
    # 漏报分析:被过滤的 session 实际改了哪些 qunar 仓库的文件
    qunar_repos_edited: dict[str, int] = field(default_factory=dict)  # {repo_remote_or_name: file_count}
    is_leaked: bool = False           # 是否为潜在漏报(被过滤 + 改了 qunar 仓库文件)
    leak_summary: str = ""            # 漏报摘要


def _looks_like_path(value: str) -> bool:
    """判断字符串是否像路径(含分隔符或 Windows 盘符)。"""
    if not value or not isinstance(value, str):
        return False
    return "/" in value or "\\" in value or (len(value) >= 2 and value[1] == ":")


def _find_path_candidates(lines: list[dict]) -> list[str]:
    """从 jsonl 行里抽取路径候选(去重保序)。"""
    candidates: list[str] = []
    seen: set[str] = set()
    for obj in lines:
        if not isinstance(obj, dict):
            continue
        # 顶层 + payload 嵌套都查
        scopes = [obj]
        if isinstance(obj.get("payload"), dict):
            scopes.append(obj["payload"])
        if isinstance(obj.get("message"), dict):
            scopes.append(obj["message"])
        for scope in scopes:
            for key in PATH_CANDIDATE_KEYS:
                val = scope.get(key)
                if isinstance(val, str) and _looks_like_path(val) and val not in seen:
                    seen.add(val)
                    candidates.append(val)
    return candidates


def _normalize_path(p: str) -> str:
    """路径归一化:展开 ~、统一分隔为系统分隔。"""
    expanded = os.path.expanduser(p)
    # Windows 下 /mnt/x/... 转 X:\...
    if os.name == "nt":
        low = expanded.lower()
        if low.startswith("/mnt/") and len(low) > 6 and low[6] == "/":
            drive = low[5]
            expanded = f"{drive.upper()}:{expanded[6:]}"
    return os.path.normpath(expanded) if expanded else expanded


def _find_git_root(start_path: str) -> Optional[str]:
    """从 start_path 向上找 .git(最多 30 层),返回 git 根目录。"""
    p = Path(start_path)
    if not p.exists():
        return None
    if p.is_file():
        p = p.parent
    for _ in range(30):
        if (p / ".git").exists():
            return str(p)
        if p.parent == p:
            break
        p = p.parent
    return None


def _get_remote_url(git_root: str) -> Optional[str]:
    """读 .git/config 里的 [remote "origin"] url。"""
    try:
        result = subprocess.run(
            ["git", "config", "--get", "remote.origin.url"],
            cwd=git_root, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        if result.returncode == 0:
            url = result.stdout.strip()
            return url or None
    except Exception:
        pass
    return None


def _find_workspace_root(start_path: str) -> Optional[str]:
    """判断 start_path 自身或其下是否有 .qunar-workspace 标记(workspace 根 = start_path)。
    并向上查找祖先目录中是否有 .qunar-workspace(判断 cwd 是否「在某个 workspace 内」)。
    返回 (workspace_root_for_upload, ancestor_workspace_root)。

    qunar 规则:workspace 上下文 = start_path 目录下存在 .qunar-workspace。
    这里额外判断 cwd 是否落在某个祖先 workspace 内,用于诊断提示。
    """
    # workspace 上下文判定:start_path 目录下有标记
    upload_ws_root = None
    if (Path(start_path) / WORKSPACE_MARKER).exists():
        upload_ws_root = start_path

    # 诊断用:向上找祖先 workspace(cwd 是否在 workspace 内)
    ancestor_ws = None
    p = Path(start_path)
    if p.exists():
        if p.is_file():
            p = p.parent
        for _ in range(30):
            if (p / WORKSPACE_MARKER).exists():
                ancestor_ws = str(p)
                break
            if p.parent == p:
                break
            p = p.parent
    return upload_ws_root, ancestor_ws


def _is_allowed_remote(remote_url: Optional[str], allowlist: list[str]) -> bool:
    """复刻 isAllowedByRemote:白名单空→全拒;remote 空→拒;含任一模式→过。"""
    if not allowlist:
        return False
    if not remote_url:
        return False
    return any(pattern in remote_url for pattern in allowlist)


def _repo_name_from_remote(remote: str) -> str:
    """从 remote URL 提取仓库名(如 git@gitlab.corp.qunar.com:tcdev/ai_coding_tool.git → tcdev/ai_coding_tool)。"""
    if not remote:
        return "(未知)"
    # 取最后一个 : 或 / 后的部分
    name = remote.rsplit(":", 1)[-1] if ":" in remote else remote.rsplit("/", 1)[-1]
    name = name.rsplit("/", 1)[-1] if "/" in name else name
    return name.replace(".git", "")


def find_qunar_repos_in_edits(
    file_ops: list, allowlist: list[str] | None = None
) -> dict[str, int]:
    """分析 session 改过的文件,找出落在 qunar 仓库里的(按 remote 计数)。

    返回 {remote_url: file_count},只含 remote 在白名单的仓库。
    """
    allowlist = allowlist if allowlist is not None else DEFAULT_GIT_REMOTE_ALLOWLIST
    repos: dict[str, int] = {}
    seen_files: set[str] = set()
    for op in file_ops:
        if op.op not in ("C", "U", "D") or not op.file_path:
            continue
        fp = _normalize_path(op.file_path)
        # 同一文件只计一次(一个文件可能被改多次)
        key = fp.lower()
        if key in seen_files:
            continue
        seen_files.add(key)
        gr = _find_git_root(fp)
        if not gr:
            continue
        remote = _get_remote_url(gr)
        if remote and _is_allowed_remote(remote, allowlist):
            repos[remote] = repos.get(remote, 0) + 1
    return repos


def check_session_upload(
    session: LocalSession,
    allowlist: list[str] | None = None,
    file_ops: list | None = None,
) -> UploadCheckResult:
    """诊断单个 session 是否会被上报。

    file_ops 非空时,对被过滤的 session 做漏报分析:检查它改过的文件是否
    落在 qunar 仓库里(若是,则为潜在漏报 —— 对 qunar 仓库有贡献但未上报)。
    """
    allowlist = allowlist if allowlist is not None else DEFAULT_GIT_REMOTE_ALLOWLIST
    result = UploadCheckResult(
        session_id=session.session_id,
        source=session.source,
        cwd=session.cwd,
        will_upload=False,
        reason="",
    )

    # 前置:无 cwd 直接 FAIL(上下文解析关必失败)
    if not session.cwd:
        result.reason = "FAIL: 无法从 session 解析出 cwd(上下文解析关失败)"
        result.problems.append("session 内容里没有 cwd 等路径字段,qunar 无法解析工作目录")
        return result

    cwd = _normalize_path(session.cwd)
    result.cwd = cwd

    # ② 上下文解析:cwd 路径须真实存在
    if not Path(cwd).exists():
        result.reason = f"FAIL: cwd 路径不存在 ({cwd})"
        result.problems.append(f"工作目录已被删除/移动:{cwd} → qunar 解析上下文失败,不上报")
        return result

    # ② 上下文解析:向上找 .git
    git_root = _find_git_root(cwd)
    # workspace 标记:start_path 下有 .qunar-workspace
    upload_ws_root, ancestor_ws = _find_workspace_root(cwd)
    if ancestor_ws:
        result.in_workspace = True
        result.workspace_root = ancestor_ws

    if git_root:
        # git 上下文
        result.context_type = "git"
        remote = _get_remote_url(git_root)
        result.remote_url = remote or ""
        # ③ 白名单
        if _is_allowed_remote(remote, allowlist):
            result.will_upload = True
            result.reason = f"PASS: git 上下文,remote 命中白名单 ({allowlist[0]})"
        else:
            if not remote:
                result.reason = "FAIL: git 仓库无 remote.origin.url(白名单关失败)"
                result.problems.append(f"git 仓库 {git_root} 没有配置 remote.origin.url")
            else:
                result.reason = f"FAIL: git remote 不在白名单 ({remote})"
                result.problems.append(
                    f"remote = {remote},不在 {allowlist} 白名单内 → 不上报"
                )
            # git 优先于 workspace:目录既是 git 仓库又有 .qunar-workspace 时,
            # qunar 按 git 上下文处理,workspace 旁路不生效
            if upload_ws_root:
                result.problems.append(
                    f"注意:该目录虽有 {WORKSPACE_MARKER} 标记,但 qunar 优先按 git 上下文处理,"
                    f"workspace 旁路不生效。若想走 workspace 上报,需移除/重命名 .git 或使其不在 git 仓库下"
                )
        return result

    if upload_ws_root:
        # workspace 上下文:直接放行(旁路白名单)
        result.context_type = "workspace"
        result.workspace_path = upload_ws_root
        result.will_upload = True
        result.reason = f"PASS: workspace 上下文({WORKSPACE_MARKER}),绕过白名单上报"
        return result

    # 既无 git 又无 workspace 标记
    if ancestor_ws:
        # cwd 在某个 workspace 内,但 cwd 自身不是 workspace 根 → qunar 不会把它当 workspace
        result.context_type = "none"
        result.reason = (
            f"FAIL: cwd 在 workspace 内({ancestor_ws})但自身无 {WORKSPACE_MARKER} 标记,"
            f"且无 .git → 上下文解析失败"
        )
        result.problems.append(
            f"工作目录 {cwd} 在 workspace {ancestor_ws} 内,但 qunar 只认 workspace 根目录"
            f"(带 {WORKSPACE_MARKER})或 git 仓库,当前 cwd 两者都不满足"
        )
    else:
        result.context_type = "none"
        result.reason = "FAIL: cwd 既无 .git 也无 .qunar-workspace 标记(上下文解析失败)"
        result.problems.append(
            f"工作目录 {cwd} 不是 git 仓库,也没有 {WORKSPACE_MARKER} 标记 → qunar 不上报"
        )
    return result


def enrich_leak_analysis(
    result: UploadCheckResult,
    file_ops: list,
    allowlist: list[str] | None = None,
) -> UploadCheckResult:
    """对被过滤的 session 补充漏报分析:检查它改过的文件是否落在 qunar 仓库里。

    在 check_session_upload 之后调用(PASS 的 session 不分析)。
    """
    if result.will_upload or not file_ops:
        return result
    allowlist = allowlist if allowlist is not None else DEFAULT_GIT_REMOTE_ALLOWLIST
    qunar_repos = find_qunar_repos_in_edits(file_ops, allowlist)
    if not qunar_repos:
        return result
    result.qunar_repos_edited = qunar_repos
    result.is_leaked = True
    repo_desc = ", ".join(
        f"{_repo_name_from_remote(r)}({c}个文件)" for r, c in qunar_repos.items()
    )
    result.leak_summary = (
        f"潜在漏报:该 session 被 qunar 过滤不上报,但实际改了 qunar 仓库文件 [{repo_desc}]。"
        f"它对这些仓库的代码贡献未被统计(cwd={result.cwd} 不在白名单,但改的文件在 qunar 仓库)"
    )
    result.problems.append(result.leak_summary)
    return result


def render_upload_report(
    results: list[UploadCheckResult],
    repo_dir: str,
) -> str:
    """渲染上报诊断报告。"""
    out: list[str] = []
    out.append("══════════════════════════════════════════════")
    out.append("          上报诊断报告 (qunar-dev-center 规则)")
    out.append("══════════════════════════════════════════════")
    out.append(f"排查仓库: {repo_dir}")
    out.append(f"白名单:   {DEFAULT_GIT_REMOTE_ALLOWLIST}")
    out.append("")

    passed = [r for r in results if r.will_upload]
    failed = [r for r in results if not r.will_upload]
    leaked = [r for r in results if r.is_leaked]
    out.append(f"诊断 session 数: {len(results)}")
    out.append(f"  ✓ 会被上报: {len(passed)}")
    out.append(f"  ✗ 不会上报: {len(failed)}")
    if leaked:
        out.append(f"  ⚠️ 潜在漏报: {len(leaked)} 个 (被过滤但实际改了 qunar 仓库文件)")
    out.append("")

    # 按 cwd 归类(同一目录的 session 合并显示)
    by_cwd: dict[str, list[UploadCheckResult]] = {}
    for r in results:
        by_cwd.setdefault(r.cwd or "(无 cwd)", []).append(r)

    out.append("── 按工作目录分组 ──")
    out.append("")
    for cwd in sorted(by_cwd.keys()):
        group = by_cwd[cwd]
        first = group[0]
        out.append(f"■ 工作目录: {cwd}")
        # 目录级标注
        if first.in_workspace:
            out.append(f"  ⊙ 位于 workspace 内: {first.workspace_root}")
        if first.context_type == "git":
            out.append(f"  ⊙ git remote: {first.remote_url or '(无)'}")
        if first.context_type == "workspace":
            out.append(f"  ⊙ workspace 根({WORKSPACE_MARKER}): {first.workspace_path}")
        out.append(f"  上下文类型: {first.context_type or 'none'}")
        out.append(f"  session 数: {len(group)}")
        for r in group:
            mark = "✓" if r.will_upload else "✗"
            leak_mark = " ⚠️漏报" if r.is_leaked else ""
            out.append(f"    {mark} {r.source} {r.session_id}{leak_mark}")
            out.append(f"      {r.reason}")
            if r.is_leaked:
                out.append(f"      ⚠️ {r.leak_summary}")
            for p in r.problems:
                # leak_summary 已单独显示,这里跳过避免重复
                if r.is_leaked and p == r.leak_summary:
                    continue
                out.append(f"      ⚠ {p}")
        out.append("")

    # 汇总问题
    if failed:
        out.append("── 问题汇总 ──")
        # 按失败类别聚类(取 reason 中冒号后的分类描述,不含 URL 等变量)
        reason_counter: dict[str, int] = {}
        for r in failed:
            # reason 形如 "FAIL: <类别> (<详情>)",取类别部分(到第一个左括号或末尾)
            body = r.reason.split(":", 1)[1].strip() if ":" in r.reason else r.reason
            key = body.split("(")[0].strip().rstrip(":")
            reason_counter[key] = reason_counter.get(key, 0) + 1
        for reason, cnt in sorted(reason_counter.items(), key=lambda x: -x[1]):
            out.append(f"  • {cnt} 个 session — {reason}")
        out.append("")
        # 漏报专项:被过滤但改了 qunar 仓库文件的 session
        if leaked:
            out.append("── 潜在漏报(被过滤但对 qunar 仓库有代码贡献)──")
            for r in leaked:
                repos_desc = ", ".join(
                    f"{_repo_name_from_remote(rem)}({c}个文件)" for rem, c in r.qunar_repos_edited.items()
                )
                out.append(f"  ⚠️ {r.source} {r.session_id}")
                out.append(f"     cwd: {r.cwd}  (被过滤)")
                out.append(f"     改了 qunar 仓库: {repos_desc}")
            out.append("")
            out.append("  说明:这些 session 的 cwd 不在白名单(qunar 据此判定不上报),")
            out.append("  但它们实际改了 qunar 仓库的文件 → 对这些仓库的代码贡献未被统计。")
            out.append("  排查出码率时应重点关注:服务端漏掉了这些 session 的贡献。")
            out.append("")
        out.append("── 修复建议 ──")
        suggestions: list[str] = []
        has_no_remote = any("无 remote.origin.url" in r.reason for r in failed)
        has_remote_not_allowed = any("不在白名单" in r.reason for r in failed)
        has_no_context = any("既无 .git 也无" in r.reason for r in failed)
        has_path_missing = any("路径不存在" in r.reason for r in failed)
        has_in_workspace = any("workspace 内" in r.reason and "自身无" in r.reason for r in failed)
        has_git_and_workspace = any(
            "优先按 git 上下文处理" in p for r in failed for p in r.problems
        )
        if has_path_missing:
            suggestions.append("• 工作目录被删除/移动:这些 session 的开发目录已不在本机,无法补救(历史 session)")
        if has_no_remote:
            suggestions.append("• git 仓库缺 remote:在对应仓库执行 git remote add origin <gitlab.qunar 地址>")
        if has_remote_not_allowed:
            suggestions.append("• remote 不在白名单:仓库需托管到 gitlab.corp.qunar.com 才会被上报")
        if has_git_and_workspace:
            suggestions.append(
                f"• git + workspace 并存:qunar 优先按 git 处理,{WORKSPACE_MARKER} 旁路不生效。"
                f"非 qunar 仓库想走 workspace 上报,需让该目录不在 git 仓库下(如移除 .git)"
            )
        if has_no_context:
            suggestions.append(f"• 非 git 非 workspace:在目录下创建 {WORKSPACE_MARKER} 标记文件,或 git init 并配 qunar remote")
        if has_in_workspace:
            suggestions.append(
                f"• cwd 在 workspace 内但非根:qunar 只认 workspace 根目录(带 {WORKSPACE_MARKER})。"
                f"若希望上报,在 cwd 目录下也创建 {WORKSPACE_MARKER},或确保从 workspace 根目录启动 AI"
            )
        for s in suggestions:
            out.append(f"  {s}")
        if not suggestions:
            out.append("  (无具体建议)")

    return "\n".join(out)
