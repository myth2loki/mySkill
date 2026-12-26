#!/usr/bin/env python3
"""Prepare and execute safe, hook-driven Codex thread rotation."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import fcntl
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_HOME = Path.home() / ".codex" / "token-efficient-workflow"
DEFAULT_APP_SERVER_SOCKET = (
    Path.home()
    / ".codex"
    / "app-server-control"
    / "app-server-control.sock"
)
MAX_HANDOFF_BYTES = 32 * 1024
APP_SERVER_TIMEOUT_SECONDS = 30


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def append_log(root: Path, message: str) -> None:
    path = root / "hooks.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{utc_now()} {message}\n")


def load_handoff(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"交接文件不存在: {path}")
    if path.stat().st_size > MAX_HANDOFF_BYTES:
        raise ValueError(
            f"交接文件超过 {MAX_HANDOFF_BYTES} bytes，请删除日志或源码副本"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"交接文件不是有效 JSON: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("交接文件根节点必须是 JSON object")
    if data.get("version") != 1:
        raise ValueError("交接文件 version 必须为 1")
    if data.get("continue") is not True:
        raise ValueError('交接文件必须明确写入 "continue": true')

    required_strings = ("phase", "goal", "cwd", "next_action")
    for field in required_strings:
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"交接文件字段 {field} 必须是非空字符串")
    cwd = Path(data["cwd"]).expanduser()
    if not cwd.is_absolute() or not cwd.is_dir():
        raise ValueError(f"交接文件 cwd 必须是已存在的绝对路径: {cwd}")

    required_lists = (
        "confirmed_facts",
        "changed_files",
        "evidence",
        "passed",
        "failed",
        "unverified",
        "stop_conditions",
    )
    for field in required_lists:
        value = data.get(field)
        if not isinstance(value, list) or any(
            not isinstance(item, str) for item in value
        ):
            raise ValueError(f"交接文件字段 {field} 必须是字符串数组")
    return data


def paths_for(root: Path, old_thread_id: str) -> dict[str, Path]:
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", old_thread_id):
        raise ValueError(f"非法 thread id: {old_thread_id}")
    return {
        "handoff": root / "handoffs" / f"{old_thread_id}.json",
        "pending": root / "pending" / f"{old_thread_id}.json",
        "state": root / "rotations" / f"{old_thread_id}.json",
        "lock": root / "locks" / f"{old_thread_id}.lock",
    }


def prepare_rotation(
    root: Path,
    old_thread_id: str,
    handoff_path: Path,
) -> dict[str, Any]:
    handoff = load_handoff(handoff_path)
    paths = paths_for(root, old_thread_id)

    if paths["state"].exists():
        with contextlib.suppress(json.JSONDecodeError):
            state = json.loads(paths["state"].read_text(encoding="utf-8"))
            if state.get("status") == "completed":
                return state

    request = {
        "version": 1,
        "old_thread_id": old_thread_id,
        "handoff_path": str(handoff_path.resolve()),
        "cwd": str(Path(handoff["cwd"]).expanduser().resolve()),
        "phase": handoff["phase"],
        "next_action": handoff["next_action"],
        "prepared_at": utc_now(),
    }
    atomic_write_json(paths["pending"], request)
    return {
        "status": "prepared",
        "old_thread_id": old_thread_id,
        "pending_path": str(paths["pending"]),
        "execute_after_turn": True,
    }


def connection_ready(socket_path: Path) -> bool:
    return socket_path.exists()


def ensure_daemon(socket_path: Path) -> None:
    subprocess.run(
        ["codex", "app-server", "daemon", "start"],
        check=True,
        capture_output=True,
        text=True,
    )
    for _ in range(50):
        if connection_ready(socket_path):
            return
        time.sleep(0.1)
    raise RuntimeError(f"app-server daemon 未创建控制 socket: {socket_path}")


class AppServerConnection:
    def __init__(self, websocket: Any) -> None:
        self.websocket = websocket
        self.request_id = 0

    async def request(
        self, method: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        self.request_id += 1
        current_id = self.request_id
        await self.websocket.send(
            json.dumps(
                {
                    "method": method,
                    "id": current_id,
                    "params": params,
                },
                ensure_ascii=False,
            )
        )
        while True:
            raw = await asyncio.wait_for(
                self.websocket.recv(),
                timeout=APP_SERVER_TIMEOUT_SECONDS,
            )
            try:
                message = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(message, dict):
                continue
            if message.get("id") != current_id:
                continue
            if message.get("error"):
                raise RuntimeError(
                    json.dumps(message["error"], ensure_ascii=False)
                )
            result = message.get("result")
            return result if isinstance(result, dict) else {}

    async def initialize(self) -> None:
        await self.request(
            "initialize",
            {
                "clientInfo": {
                    "name": "token-efficient-workflow",
                    "title": "Token Efficient Workflow",
                    "version": "1.0.0",
                }
            },
        )
        await self.websocket.send(
            json.dumps({"method": "initialized", "params": {}})
        )


async def create_successor(
    socket_path: Path,
    handoff_path: Path,
    handoff: dict[str, Any],
    old_thread_id: str,
    state: dict[str, Any],
    state_path: Path,
) -> dict[str, Any]:
    try:
        import websockets
    except ImportError as error:
        raise RuntimeError("需要 Python websockets 包才能连接 app-server") from error

    prompt = (
        f"读取并执行交接文件 {handoff_path}。"
        f"这是从 thread {old_thread_id} 迁移的继续任务。"
        "只以交接文件、仓库当前状态和现有项目指令为事实源，"
        "不要依赖旧会话历史。"
    )

    async def run() -> dict[str, Any]:
        async with websockets.unix_connect(
            str(socket_path), "ws://localhost/"
        ) as websocket:
            connection = AppServerConnection(websocket)
            await connection.initialize()

            started = await connection.request(
                "thread/start",
                {"cwd": str(Path(handoff["cwd"]).expanduser().resolve())},
            )
            thread = started.get("thread") or {}
            new_thread_id = str(thread.get("id") or "")
            if not new_thread_id:
                raise RuntimeError("thread/start 未返回新 thread id")

            state["successor_thread_id"] = new_thread_id
            state["status"] = "successor_created"
            atomic_write_json(state_path, state)

            turn_result = await connection.request(
                "turn/start",
                {
                    "threadId": new_thread_id,
                    "input": [{"type": "text", "text": prompt}],
                },
            )
            turn = turn_result.get("turn") or {}
            turn_id = str(turn.get("id") or "")
            if not turn_id:
                raise RuntimeError("turn/start 未返回 turn id")

            state["initial_turn_id"] = turn_id
            state["status"] = "turn_started"
            atomic_write_json(state_path, state)
            return {
                "new_thread_id": new_thread_id,
                "initial_turn_id": turn_id,
                "prompt": prompt,
            }

    return await run()


async def archive_old_thread(socket_path: Path, thread_id: str) -> None:
    try:
        import websockets
    except ImportError as error:
        raise RuntimeError("需要 Python websockets 包才能连接 app-server") from error

    async def run() -> None:
        async with websockets.unix_connect(
            str(socket_path), "ws://localhost/"
        ) as websocket:
            connection = AppServerConnection(websocket)
            await connection.initialize()
            await connection.request("thread/archive", {"threadId": thread_id})

    await run()


def archive_with_retry(
    socket_path: Path,
    thread_id: str,
    attempts: int = 4,
) -> tuple[bool, str]:
    last_error = ""
    delays = (0.0, 0.5, 1.0, 2.0)
    for attempt in range(attempts):
        if attempt >= len(delays):
            delay = 2.0
        else:
            delay = delays[attempt]
        if delay:
            time.sleep(delay)
        try:
            asyncio.run(archive_old_thread(socket_path, thread_id))
            return True, ""
        except Exception as error:
            last_error = str(error)
    return False, last_error


def run_pending_rotation(
    root: Path,
    old_thread_id: str,
    socket_path: Path,
) -> tuple[int, dict[str, Any]]:
    paths = paths_for(root, old_thread_id)
    if not paths["pending"].is_file():
        return 0, {"status": "no_pending", "old_thread_id": old_thread_id}

    pending = json.loads(paths["pending"].read_text(encoding="utf-8"))
    handoff_path = Path(str(pending.get("handoff_path") or "")).expanduser()
    handoff = load_handoff(handoff_path)

    existing: dict[str, Any] = {}
    with contextlib.suppress(FileNotFoundError, json.JSONDecodeError):
        existing = json.loads(paths["state"].read_text(encoding="utf-8"))

    if existing.get("status") == "completed":
        with contextlib.suppress(FileNotFoundError):
            paths["pending"].unlink()
        return 0, existing

    if existing.get("status") in {"turn_started", "archive_failed"}:
        ensure_daemon(socket_path)
        archived, error = archive_with_retry(socket_path, old_thread_id)
        if not archived:
            existing["archive_error"] = error
            existing["updated_at"] = utc_now()
            atomic_write_json(paths["state"], existing)
            return 2, existing
        existing.update(
            {
                "status": "completed",
                "archived_old_thread": True,
                "completed_at": utc_now(),
                "archive_error": "",
            }
        )
        atomic_write_json(paths["state"], existing)
        with contextlib.suppress(FileNotFoundError):
            paths["pending"].unlink()
        return 0, existing

    if existing.get("status") == "successor_created":
        return 2, {
            **existing,
            "error": (
                "新 thread 已创建但首条 turn 的接受状态未知；"
                "为避免重复执行，请先人工检查该 thread"
            ),
        }

    ensure_daemon(socket_path)
    state: dict[str, Any] = {
        "version": 1,
        "status": "starting",
        "old_thread_id": old_thread_id,
        "handoff_path": str(handoff_path),
        "started_at": utc_now(),
    }
    atomic_write_json(paths["state"], state)

    try:
        rotation = asyncio.run(
            create_successor(
                socket_path,
                handoff_path,
                handoff,
                old_thread_id,
                state,
                paths["state"],
            )
        )
    except Exception as error:
        if state.get("status") != "successor_created":
            state.update(
                {
                    "status": "failed",
                    "failed_at": utc_now(),
                    "error": str(error),
                }
            )
            atomic_write_json(paths["state"], state)
        return 2, state

    state["prompt"] = rotation["prompt"]
    archived, error = archive_with_retry(socket_path, old_thread_id)
    if not archived:
        state.update(
            {
                "status": "archive_failed",
                "archive_error": error,
                "updated_at": utc_now(),
            }
        )
        atomic_write_json(paths["state"], state)
        return 2, state

    state.update(
        {
            "status": "completed",
            "archived_old_thread": True,
            "completed_at": utc_now(),
        }
    )
    atomic_write_json(paths["state"], state)
    with contextlib.suppress(FileNotFoundError):
        paths["pending"].unlink()
    return 0, state


def run_with_lock(
    root: Path,
    old_thread_id: str,
    socket_path: Path,
) -> tuple[int, dict[str, Any]]:
    paths = paths_for(root, old_thread_id)
    paths["lock"].parent.mkdir(parents=True, exist_ok=True)
    with paths["lock"].open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        return run_pending_rotation(root, old_thread_id, socket_path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--old-thread-id",
        default=os.environ.get("CODEX_THREAD_ID")
        or os.environ.get("CODEX_SESSION_ID")
        or "",
    )
    parser.add_argument("--handoff", type=Path)
    parser.add_argument("--home", type=Path, default=DEFAULT_HOME)
    parser.add_argument("--socket", type=Path, default=DEFAULT_APP_SERVER_SOCKET)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--prepare", action="store_true")
    args = parser.parse_args()

    if not args.old_thread_id:
        parser.error("缺少 --old-thread-id 或 CODEX_THREAD_ID")

    root = args.home.expanduser()
    paths = paths_for(root, args.old_thread_id)
    handoff_path = args.handoff.expanduser() if args.handoff else paths["handoff"]
    try:
        handoff = load_handoff(handoff_path)
    except ValueError as error:
        parser.error(str(error))

    plan = {
        "old_thread_id": args.old_thread_id,
        "handoff_path": str(handoff_path),
        "new_thread_cwd": str(Path(handoff["cwd"]).expanduser().resolve()),
        "phase": handoff["phase"],
        "next_action": handoff["next_action"],
        "operation": "Stop Hook: thread/start -> turn/start -> thread/archive(old)",
    }
    if args.dry_run:
        print(json.dumps({"status": "dry_run", **plan}, ensure_ascii=False, indent=2))
        return 0
    if args.prepare:
        result = prepare_rotation(root, args.old_thread_id, handoff_path)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
