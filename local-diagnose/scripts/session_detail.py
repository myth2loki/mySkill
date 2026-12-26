#!/usr/bin/env python3
r"""Session 改动明细导出:导出某个命中 session 的完整改动明细,便于交叉验证。

输出 Markdown 报告,包含:
  - session 元信息(source/session_id/起止时间/文件路径)
  - 按文件分组的改动明细(只列改操作 C/U/D,读操作单独列)
  - 每条改动带具体内容:Edit 的 old/new、Write 的 content、patch 的 unified_diff
"""
from __future__ import annotations

import sys
from collections import defaultdict
from typing import Optional

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

from file_op_extractor import FileOp, extract_ops_from_lines
from local_session_scanner import LocalSession, _read_jsonl


def _truncate(text: Optional[str], limit: int = 4000) -> str:
    """长文本截断,超长加省略标记。"""
    if text is None:
        return ""
    s = str(text)
    if len(s) <= limit:
        return s
    return s[:limit] + f"\n... (截断,共 {len(s)} 字符)"


def render_session_detail(
    session: LocalSession,
    lines: list[dict],
    ops: list[FileOp],
) -> str:
    """渲染单个 session 的改动明细为 Markdown。"""
    out: list[str] = []

    # ── 元信息 ──
    out.append(f"# Session 改动明细: {session.session_id}")
    out.append("")
    out.append("| 字段 | 值 |")
    out.append("|------|-----|")
    out.append(f"| 来源 | {session.source} |")
    out.append(f"| Session ID | `{session.session_id}` |")
    out.append(f"| 起始时间 | {session.start_time or '?'} |")
    out.append(f"| 结束时间 | {session.end_time or '?'} |")
    out.append(f"| 操作目录 (cwd) | `{session.cwd or '?'}` |")
    out.append(f"| 文件路径 | `{session.file_path}` |")
    write_ops = [o for o in ops if o.op in {"C", "U", "D"}]
    read_ops = [o for o in ops if o.op == "R"]
    out.append(f"| 改动操作数 | {len(write_ops)} |")
    out.append(f"| 读操作数 | {len(read_ops)} |")
    out.append("")

    # ── 按文件分组的改动明细 ──
    out.append("## 改动明细(按文件分组)")
    out.append("")
    if not write_ops:
        out.append("(无改动操作)")
        out.append("")
    else:
        by_file: dict[str, list[FileOp]] = defaultdict(list)
        for o in write_ops:
            by_file[o.file_path].append(o)
        # 按文件名排序,稳定输出
        for fpath in sorted(by_file.keys()):
            file_ops = by_file[fpath]
            out.append(f"### `{fpath}`")
            out.append("")
            for idx, o in enumerate(file_ops, 1):
                out.append(f"**改动 {idx}** — `{o.method}` ({o.op}) @ {o.timestamp or '?'}")
                out.append("")
                _render_detail_block(out, o)
            out.append("---")
            out.append("")

    # ── 读操作列表(仅文件名,不含内容)──
    if read_ops:
        out.append("## 读操作(参考)")
        out.append("")
        seen = set()
        for o in read_ops:
            key = (o.method, o.file_path)
            if key in seen:
                continue
            seen.add(key)
            out.append(f"- `{o.method}` → `{o.file_path}`")
        out.append("")

    return "\n".join(out)


def _render_detail_block(out: list[str], op: FileOp) -> None:
    """渲染单条改动的具体内容。"""
    d = op.detail or {}
    if op.method in {"Edit", "mcp__idea__replace_text_in_file"}:
        old = _truncate(d.get("old_string"))
        new = _truncate(d.get("new_string"))
        ra = d.get("replace_all")
        if ra:
            out.append(f"(replace_all = {ra})")
            out.append("")
        out.append("**old_string:**")
        out.append("```")
        out.append(old)
        out.append("```")
        out.append("")
        out.append("**new_string:**")
        out.append("```")
        out.append(new)
        out.append("```")
    elif op.method == "MultiEdit":
        edits = d.get("edits") or []
        out.append(f"({len(edits)} 处编辑)")
        out.append("")
        for ei, e in enumerate(edits, 1):
            if not isinstance(e, dict):
                continue
            out.append(f"- 编辑 {ei}:")
            out.append("  ```")
            out.append("  old: " + _truncate(e.get("old_string"), 800).replace("\n", "\n  "))
            out.append("  new: " + _truncate(e.get("new_string"), 800).replace("\n", "\n  "))
            out.append("  ```")
    elif op.method == "Write":
        out.append("**content:**")
        out.append("```")
        out.append(_truncate(d.get("content")))
        out.append("```")
    elif op.method == "patch_apply_end":
        ct = d.get("change_type") or "?"
        diff = _truncate(d.get("unified_diff"))
        out.append(f"change_type: `{ct}`")
        out.append("")
        out.append("**unified_diff:**")
        out.append("```diff")
        out.append(diff)
        out.append("```")
    elif op.method in {"apply_patch", "apply_patch(Bash)"}:
        out.append("**patch_text:**")
        out.append("```")
        out.append(_truncate(d.get("patch_text")))
        out.append("```")
    else:
        # 兜底:打印 detail 原始内容
        if d:
            out.append("**detail:**")
            out.append("```json")
            out.append(_truncate(str(d)))
            out.append("```")
        else:
            out.append("(无明细内容)")
    out.append("")


def find_session_file(session_id: str, sessions: list[LocalSession]) -> Optional[LocalSession]:
    """从已扫描 session 列表中按 session_id 查找。"""
    for s in sessions:
        if s.session_id == session_id:
            return s
    return None


def build_detail_for_session(session: LocalSession) -> tuple[list[dict], list[FileOp]]:
    """读取 session 文件并提取带明细的操作。"""
    lines = _read_jsonl(session.file_path)
    ops = extract_ops_from_lines(lines, session.source, session.session_id, with_detail=True)
    return lines, ops
