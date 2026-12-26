#!/usr/bin/env python3
r"""文件操作提取器:从本机 Claude/Codex session 的原始 jsonl 提取代码改动操作。

识别四种改动方式(覆盖 AI 贡献代码的全部途径):
  - Claude Edit          : message.content[].tool_use name=Edit, input.file_path
  - Claude Write         : message.content[].tool_use name=Write, input.file_path
  - Claude MultiEdit     : 同上,name=MultiEdit
  - Codex patch_apply_end: type=event_msg, payload.type=patch_apply_end, payload.changes{path:{type}}
  - Codex apply_patch    : type=response_item function_call, arguments 含 *** Update/Add/Delete File:

也顺带提取读操作(Read/idea_get_file),便于排查时确认 AI 是否看过某文件。

with_detail=True 时,FileOp.detail 携带改动的具体内容,供 --detail 交叉验证:
  - Edit        : {old_string, new_string, replace_all}
  - MultiEdit   : {edits: [...]}
  - Write       : {content}
  - patch_apply_end : {change_type, unified_diff}
  - apply_patch : {patch_text}
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Any, Optional

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass


# apply_patch 指令解析
_APPLY_PATCH_MARKERS = (
    ("C", "*** Add File:"),
    ("U", "*** Update File:"),
    ("D", "*** Delete File:"),
)


@dataclass
class FileOp:
    source: str            # "claude" | "codex"
    session_id: str
    op: str                # R/C/U/D
    method: str            # Edit/Write/patch_apply_end/apply_patch/Read...
    file_path: str
    timestamp: Optional[str] = None
    line_index: int = 0
    detail: Optional[dict] = None   # with_detail=True 时填充


def _try_parse_json(s: Any) -> Any:
    if isinstance(s, str):
        try:
            return json.loads(s)
        except Exception:
            return None
    return s


def _parse_apply_patch_files(cmd: str) -> list[tuple[str, str]]:
    """从 apply_patch 命令文本解析出 [(op, file_path)]。"""
    result: list[tuple[str, str]] = []
    for op, prefix in _APPLY_PATCH_MARKERS:
        idx = 0
        while True:
            idx = cmd.find(prefix, idx)
            if idx < 0:
                break
            start = idx + len(prefix)
            end = cmd.find(r"\n", start)
            if end < 0:
                end = cmd.find("\n", start)
            if end < 0:
                end = min(start + 300, len(cmd))
            f = cmd[start:end].strip()
            if f:
                result.append((op, f))
            idx = end if end > idx else idx + 1
    return result


def _extract_command_text(arguments: Any) -> str:
    """从 function_call 的 arguments 提取命令文本。"""
    if isinstance(arguments, dict):
        if "cmd" in arguments and isinstance(arguments["cmd"], str):
            return arguments["cmd"]
        if "command" in arguments:
            cmd = arguments["command"]
            if isinstance(cmd, list):
                return " ".join(str(x) for x in cmd)
            if isinstance(cmd, str):
                return cmd
        return json.dumps(arguments, ensure_ascii=False)
    if not isinstance(arguments, str):
        return str(arguments)
    parsed = _try_parse_json(arguments)
    if isinstance(parsed, dict):
        return _extract_command_text(parsed)
    return arguments


def extract_claude_ops(
    lines: list[dict[str, Any]], session_id: str, with_detail: bool = False
) -> list[FileOp]:
    """从 Claude session 行提取文件操作。"""
    records: list[FileOp] = []
    for i, obj in enumerate(lines):
        if obj.get("type") != "assistant":
            continue
        message = obj.get("message")
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        ts = obj.get("timestamp") or message.get("timestamp")

        for item in content:
            if not (isinstance(item, dict) and item.get("type") == "tool_use"):
                continue
            name = (item.get("name") or "").strip()
            inp = item.get("input")
            if not isinstance(inp, dict):
                inp = {}

            # 读操作
            if name in {"Read", "mcp__idea__get_file_text_by_path"}:
                fpath = str(inp.get("file_path") or inp.get("path") or "")
                if fpath:
                    records.append(FileOp("claude", session_id, "R", name, fpath, ts, i))
            # 改操作:Edit / MultiEdit / Write / idea replace
            elif name in {"Edit", "MultiEdit", "mcp__idea__replace_text_in_file"}:
                fpath = str(inp.get("file_path") or inp.get("path") or "")
                if fpath:
                    detail = None
                    if with_detail:
                        if name == "MultiEdit":
                            detail = {"edits": inp.get("edits") or []}
                        elif name == "Edit":
                            detail = {
                                "old_string": inp.get("old_string"),
                                "new_string": inp.get("new_string"),
                                "replace_all": inp.get("replace_all"),
                            }
                        else:
                            detail = {"arguments": inp}
                    records.append(FileOp("claude", session_id, "U", name, fpath, ts, i, detail))
            elif name == "Write":
                fpath = str(inp.get("file_path") or "")
                if fpath:
                    detail = None
                    if with_detail:
                        detail = {"content": inp.get("content")}
                    records.append(FileOp("claude", session_id, "U", "Write", fpath, ts, i, detail))
            # Bash 命令(可能含 apply_patch / 重定向写文件)
            elif name == "Bash":
                cmd = inp.get("command")
                if isinstance(cmd, list):
                    cmd = " ".join(str(x) for x in cmd)
                cmd = str(cmd or "")
                if not cmd:
                    continue
                patch_files = _parse_apply_patch_files(cmd)
                for op, fp in patch_files:
                    detail = {"patch_text": cmd} if with_detail else None
                    records.append(FileOp("claude", session_id, op, "apply_patch(Bash)", fp, ts, i, detail))
    return records


def extract_codex_ops(
    lines: list[dict[str, Any]], session_id: str, with_detail: bool = False
) -> list[FileOp]:
    """从 Codex session 行提取文件操作。"""
    records: list[FileOp] = []
    for i, obj in enumerate(lines):
        payload = obj.get("payload")
        if not isinstance(payload, dict):
            continue
        ts = obj.get("timestamp")
        line_type = obj.get("type")

        # patch_apply_end:最权威的改动来源
        if line_type == "event_msg" and payload.get("type") == "patch_apply_end":
            changes = payload.get("changes")
            if isinstance(changes, dict):
                for fp, meta in changes.items():
                    op = "U"
                    change_type = ""
                    if isinstance(meta, dict):
                        t = str(meta.get("type") or "").lower()
                        if t == "add":
                            op = "C"
                        elif t == "delete":
                            op = "D"
                        change_type = t
                    detail = None
                    if with_detail and isinstance(meta, dict):
                        detail = {
                            "change_type": change_type,
                            "unified_diff": meta.get("unified_diff"),
                        }
                    records.append(FileOp("codex", session_id, op, "patch_apply_end", str(fp), ts, i, detail))

        # function_call:可能含 apply_patch 或 idea replace
        if line_type == "response_item" and payload.get("type") == "function_call":
            name = str(payload.get("name") or "")
            args = payload.get("arguments")

            if name == "mcp__idea__replace_text_in_file":
                arg_obj = _try_parse_json(args)
                fpath = ""
                if isinstance(arg_obj, dict):
                    fpath = str(arg_obj.get("path") or arg_obj.get("file_path") or "")
                if fpath:
                    detail = {"arguments": arg_obj} if with_detail else None
                    records.append(FileOp("codex", session_id, "U", name, fpath, ts, i, detail))
                continue

            if name in {"mcp__idea__get_file_text_by_path"}:
                arg_obj = _try_parse_json(args)
                ref = ""
                if isinstance(arg_obj, dict):
                    ref = str(arg_obj.get("path") or arg_obj.get("query") or "")
                if ref:
                    records.append(FileOp("codex", session_id, "R", name, ref, ts, i))
                continue

            if name not in {"exec_command", "shell_command", "shell", "local_shell"}:
                continue

            cmd = _extract_command_text(args)
            if not cmd:
                continue
            patch_files = _parse_apply_patch_files(cmd)
            if patch_files:
                for op, fp in patch_files:
                    detail = {"patch_text": cmd} if with_detail else None
                    records.append(FileOp("codex", session_id, op, "apply_patch", fp, ts, i, detail))
    return records


def extract_ops_from_lines(
    lines: list[dict[str, Any]], source: str, session_id: str, with_detail: bool = False
) -> list[FileOp]:
    """根据 source 分派到对应提取器。"""
    if source == "claude":
        return extract_claude_ops(lines, session_id, with_detail)
    if source == "codex":
        return extract_codex_ops(lines, session_id, with_detail)
    return []
