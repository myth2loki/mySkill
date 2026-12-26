#!/usr/bin/env python3
"""本机 session 扫描器:遍历 ~/.claude / ~/.codex 的原始 jsonl,按时间窗口过滤。

设计决策(已确认):
  - 仅按时间过滤(不按仓库归属粗筛),覆盖跨仓库开发场景
  - session 命中条件:session 时间区间与查询窗口相交
    (session_start <= now AND session_end >= window_start)
    避免漏掉跨窗口的长 session
  - time_window_start 为 None 表示无下界(全量模式)

本机原始 jsonl 结构:
  Claude: ~/.claude/projects/<编码项目路径>/<uuid>.jsonl
          每行一个 JSON 对象,timestamp 在 user/assistant 行顶层
  Codex:  ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl
          首行 session_meta 带 timestamp + payload.id;各事件行带 timestamp
"""
from __future__ import annotations

import glob
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass


@dataclass
class LocalSession:
    """一个本机 session 文件的元信息。"""
    source: str            # "claude" | "codex"
    session_id: str
    file_path: str
    start_time: Optional[str]   # ISO
    end_time: Optional[str]     # ISO
    cwd: str = ""               # session 的工作目录


def _expand_globs(patterns: list[str]) -> list[str]:
    out: list[str] = []
    for pattern in patterns:
        out.extend(glob.glob(os.path.expanduser(pattern), recursive=True))
    return sorted(set(out))


def _read_jsonl(path: str) -> list[dict[str, Any]]:
    """读取 jsonl 文件,返回 dict 列表(跳过坏行)。"""
    lines: list[dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        lines.append(obj)
                except Exception:
                    continue
    except Exception:
        return []
    return lines


def _parse_iso(ts: Optional[str]) -> Optional[str]:
    """标准化 ISO 时间字符串,返回可比较的 ISO 串;无法解析返回 None。"""
    if not ts:
        return None
    text = ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return text


def _claude_session_time(lines: list[dict[str, Any]]) -> tuple[Optional[str], Optional[str], str, str]:
    """从 Claude jsonl 行推断 session 起止时间、session_id、cwd。

    Claude: 取所有行顶层 timestamp 的 min/max 作为起止;
            sessionId 从首条 mode 行或文件名取;
            cwd 取首条带顶层 cwd 字段的行。
    """
    timestamps: list[str] = []
    session_id = ""
    cwd = ""
    for obj in lines:
        ts = _parse_iso(obj.get("timestamp"))
        if ts:
            timestamps.append(ts)
        if not session_id and obj.get("type") == "mode":
            session_id = str(obj.get("sessionId") or "")
        if not cwd and obj.get("cwd"):
            cwd = str(obj.get("cwd"))
    start = min(timestamps) if timestamps else None
    end = max(timestamps) if timestamps else None
    return start, end, session_id, cwd


def _codex_session_meta(lines: list[dict[str, Any]]) -> tuple[Optional[str], Optional[str], str, str]:
    """从 Codex jsonl 行推断 session 起止时间、session_id、cwd。

    Codex: session_meta.payload.id 为 session_id,cwd 在 session_meta.payload.cwd;
           起止取所有事件行 timestamp 的 min/max。
    """
    timestamps: list[str] = []
    session_id = ""
    cwd = ""
    for obj in lines:
        ts = _parse_iso(obj.get("timestamp"))
        if ts:
            timestamps.append(ts)
        if obj.get("type") == "session_meta":
            payload = obj.get("payload")
            if isinstance(payload, dict):
                if not session_id and payload.get("id"):
                    session_id = str(payload["id"])
                if not cwd and payload.get("cwd"):
                    cwd = str(payload.get("cwd"))
    start = min(timestamps) if timestamps else None
    end = max(timestamps) if timestamps else None
    return start, end, session_id, cwd


def scan_local_sessions(
    claude_globs: list[str],
    codex_globs: list[str],
    window_start: Optional[str],
    now_iso: str,
) -> list[LocalSession]:
    """扫描本机 session,返回时间窗口内的候选 session。

    window_start 为 None 时不过滤下界(全量)。
    命中条件:session_start <= now AND session_end >= window_start (区间相交)
    """
    sessions: list[LocalSession] = []

    for path in _expand_globs(claude_globs):
        lines = _read_jsonl(path)
        if not lines:
            continue
        start, end, sid, cwd = _claude_session_time(lines)
        if not sid:
            sid = Path(path).stem
        if not _in_window(start, end, window_start, now_iso):
            continue
        sessions.append(LocalSession("claude", sid, path, start, end, cwd))

    for path in _expand_globs(codex_globs):
        lines = _read_jsonl(path)
        if not lines:
            continue
        start, end, sid, cwd = _codex_session_meta(lines)
        if not sid:
            sid = Path(path).stem
        if not _in_window(start, end, window_start, now_iso):
            continue
        sessions.append(LocalSession("codex", sid, path, start, end, cwd))

    return sessions


def _to_dt(ts: Optional[str]):
    """ISO 字符串转 aware datetime(无时区按 UTC);失败返回 None。跨时区可靠比较。"""
    if not ts:
        return None
    import datetime as _dt
    text = ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        d = _dt.datetime.fromisoformat(text)
        if d.tzinfo is None:
            d = d.replace(tzinfo=_dt.timezone.utc)
        return d
    except Exception:
        return None


def _in_window(
    sess_start: Optional[str],
    sess_end: Optional[str],
    window_start: Optional[str],
    now_iso: str,
) -> bool:
    """session 时间区间是否与 [window_start, now] 相交。

    用 datetime 归一化比较(跨时区可靠),None 视为无界。
    相交条件: sess_start <= now AND sess_end >= window_start
    """
    start_dt = _to_dt(sess_start)
    end_dt = _to_dt(sess_end)
    now_dt = _to_dt(now_iso)
    w_start_dt = _to_dt(window_start)
    # now 必须可解析,否则不过滤(返回 True)
    if now_dt is None:
        return True
    # sess_start > now → session 在未来,不命中
    if start_dt is not None and start_dt > now_dt:
        return False
    # sess_end < window_start → session 早于窗口,不命中(window_start None 视为 -inf,跳过)
    if w_start_dt is not None and end_dt is not None and end_dt < w_start_dt:
        return False
    return True
