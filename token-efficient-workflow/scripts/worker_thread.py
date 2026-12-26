#!/usr/bin/env python3
"""Run a bounded, isolated, ephemeral Codex worker without parent history."""

from __future__ import annotations

import argparse
import asyncio
import fcntl
import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from thread_rotation import (
    DEFAULT_APP_SERVER_SOCKET,
    DEFAULT_HOME,
    atomic_write_json,
    ensure_daemon,
)
from visual_review_thread import ReviewConnection, consume_notification


MAX_MANIFEST_BYTES = 64 * 1024
ALLOWED_MODES = {"read-only", "workspace-write"}

WORKER_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "status",
        "summary",
        "changes",
        "verification",
        "artifacts",
        "next_action",
    ],
    "properties": {
        "status": {
            "type": "string",
            "enum": ["completed", "failed", "blocked"],
        },
        "summary": {"type": "string", "maxLength": 1200},
        "changes": {
            "type": "array",
            "maxItems": 30,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["path", "summary"],
                "properties": {
                    "path": {"type": "string", "maxLength": 500},
                    "summary": {"type": "string", "maxLength": 500},
                },
            },
        },
        "verification": {
            "type": "array",
            "maxItems": 30,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["check", "status", "evidence"],
                "properties": {
                    "check": {"type": "string", "maxLength": 300},
                    "status": {
                        "type": "string",
                        "enum": ["passed", "failed", "unverified"],
                    },
                    "evidence": {"type": "string", "maxLength": 500},
                },
            },
        },
        "artifacts": {
            "type": "array",
            "maxItems": 30,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["path", "description"],
                "properties": {
                    "path": {"type": "string", "maxLength": 500},
                    "description": {"type": "string", "maxLength": 300},
                },
            },
        },
        "next_action": {"type": "string", "maxLength": 800},
    },
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def require_non_empty_string(data: dict[str, Any], field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"字段 {field} 必须是非空字符串")
    return value.strip()


def require_string_list(
    data: dict[str, Any],
    field: str,
    non_empty: bool = False,
) -> list[str]:
    value = data.get(field)
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ValueError(f"字段 {field} 必须是字符串数组")
    if non_empty and not value:
        raise ValueError(f"字段 {field} 不能为空")
    return [item.strip() for item in value]


def load_manifest(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"worker 清单不存在: {path}")
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError(f"worker 清单超过 {MAX_MANIFEST_BYTES} bytes")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"worker 清单不是有效 JSON: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("worker 清单根节点必须是 JSON object")
    if data.get("version") != 1:
        raise ValueError("worker 清单 version 必须为 1")

    goal = require_non_empty_string(data, "goal")
    cwd = Path(require_non_empty_string(data, "cwd")).expanduser()
    if not cwd.is_absolute() or not cwd.is_dir():
        raise ValueError("cwd 必须是已存在的绝对路径")
    mode = require_non_empty_string(data, "mode")
    if mode not in ALLOWED_MODES:
        raise ValueError("mode 必须是 read-only 或 workspace-write")

    return {
        "version": 1,
        "goal": goal,
        "cwd": str(cwd.resolve()),
        "mode": mode,
        "context": require_string_list(data, "context"),
        "files": require_string_list(data, "files"),
        "acceptance": require_string_list(
            data, "acceptance", non_empty=True
        ),
        "stop_conditions": require_string_list(
            data, "stop_conditions", non_empty=True
        ),
    }


def build_prompt(manifest: dict[str, Any]) -> str:
    return (
        "你是临时 ephemeral worker，当前 thread 不继承主会话历史。"
        "只完成下面清单定义的有边界任务，不要扩展范围。\n\n"
        "执行要求：\n"
        "1. 先读取清单列出的文件和必要源码，再执行任务。\n"
        "2. 达到 acceptance 后立即停止；命中 stop_conditions 时返回 blocked。\n"
        "3. 不得创建新 thread、调用 subagent、递归加载同类 skill 或继续委派。\n"
        "4. read-only 模式不得修改文件；workspace-write 模式只修改完成目标所需的文件。\n"
        "5. 验证结果必须区分 passed、failed、unverified，不得用推测代替证据。\n"
        "6. 只返回符合给定 JSON Schema 的 JSON，不要使用 Markdown 代码块或额外说明。\n\n"
        "任务清单：\n"
        + json.dumps(manifest, ensure_ascii=False, indent=2)
    )


def parse_worker_result(text: str) -> dict[str, Any]:
    candidate = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", candidate, re.S)
    if fenced:
        candidate = fenced.group(1)
    elif not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start >= 0 and end > start:
            candidate = candidate[start : end + 1]
    try:
        result = json.loads(candidate)
    except json.JSONDecodeError as error:
        return {
            "status": "failed",
            "summary": f"worker 未返回有效 JSON: {error}",
            "changes": [],
            "verification": [],
            "artifacts": [],
            "next_action": "检查完整原始输出",
        }
    if not isinstance(result, dict):
        return {
            "status": "failed",
            "summary": "worker 输出根节点不是 JSON object",
            "changes": [],
            "verification": [],
            "artifacts": [],
            "next_action": "检查完整原始输出",
        }
    if result.get("status") not in {"completed", "failed", "blocked"}:
        result["status"] = "failed"
        result["summary"] = "worker 输出缺少合法 status"
    summary = result.get("summary")
    next_action = result.get("next_action")
    changes: list[dict[str, str]] = []
    verification: list[dict[str, str]] = []
    artifacts: list[dict[str, str]] = []

    raw_changes = result.get("changes")
    if isinstance(raw_changes, list):
        for item in raw_changes[:30]:
            if not isinstance(item, dict):
                continue
            path = item.get("path")
            detail = item.get("summary")
            if isinstance(path, str) and isinstance(detail, str):
                changes.append(
                    {
                        "path": path[:500],
                        "summary": detail[:500],
                    }
                )

    raw_verification = result.get("verification")
    if isinstance(raw_verification, list):
        for item in raw_verification[:30]:
            if not isinstance(item, dict):
                continue
            check = item.get("check")
            status = item.get("status")
            evidence = item.get("evidence")
            if (
                isinstance(check, str)
                and status in {"passed", "failed", "unverified"}
                and isinstance(evidence, str)
            ):
                verification.append(
                    {
                        "check": check[:300],
                        "status": status,
                        "evidence": evidence[:500],
                    }
                )

    raw_artifacts = result.get("artifacts")
    if isinstance(raw_artifacts, list):
        for item in raw_artifacts[:30]:
            if not isinstance(item, dict):
                continue
            path = item.get("path")
            description = item.get("description")
            if isinstance(path, str) and isinstance(description, str):
                artifacts.append(
                    {
                        "path": path[:500],
                        "description": description[:300],
                    }
                )

    return {
        "status": result["status"],
        "summary": summary[:1200] if isinstance(summary, str) else "",
        "changes": changes,
        "verification": verification,
        "artifacts": artifacts,
        "next_action": (
            next_action[:800] if isinstance(next_action, str) else ""
        ),
    }


def lock_path(root: Path, cwd: str) -> Path:
    digest = hashlib.sha256(cwd.encode("utf-8")).hexdigest()[:16]
    return root / "worker-locks" / f"{digest}.lock"


async def run_worker(
    socket_path: Path,
    manifest: dict[str, Any],
    timeout: float,
) -> tuple[str, str]:
    try:
        import websockets
    except ImportError as error:
        raise RuntimeError("需要 Python websockets 包才能连接 app-server") from error

    ensure_daemon(socket_path)
    prompt = build_prompt(manifest)
    async with websockets.unix_connect(
        str(socket_path), "ws://localhost/"
    ) as websocket:
        connection = ReviewConnection(websocket, timeout)
        await connection.initialize()
        started = await connection.request(
            "thread/start",
            {
                "cwd": manifest["cwd"],
                "ephemeral": True,
                "sandbox": manifest["mode"],
                "approvalPolicy": "never",
                "developerInstructions": (
                    "当前 thread 已经是最终 ephemeral worker。"
                    "禁止创建新 thread、调用 subagent、递归加载同类 skill、"
                    "继续委派或超出清单范围。直接完成任务并返回一次 JSON。"
                ),
            },
        )
        thread = started.get("thread") or {}
        thread_id = str(thread.get("id") or "")
        if not thread_id:
            raise RuntimeError("thread/start 未返回 worker thread id")

        notifications: list[dict[str, Any]] = []
        started_turn = await connection.request(
            "turn/start",
            {
                "threadId": thread_id,
                "input": [{"type": "text", "text": prompt}],
                "outputSchema": WORKER_OUTPUT_SCHEMA,
            },
            notifications,
        )
        turn = started_turn.get("turn") or {}
        turn_id = str(turn.get("id") or "")
        if not turn_id:
            raise RuntimeError("turn/start 未返回 worker turn id")

        messages: list[str] = []
        completed = False
        for message in notifications:
            done, _ = consume_notification(
                message, thread_id, turn_id, messages
            )
            completed = completed or done
        while not completed:
            message = await connection.receive()
            if "method" not in message:
                continue
            done, _ = consume_notification(
                message, thread_id, turn_id, messages
            )
            completed = done
        return thread_id, messages[-1] if messages else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--socket", type=Path, default=DEFAULT_APP_SERVER_SOCKET)
    parser.add_argument("--timeout", type=float, default=900.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    manifest_path = args.manifest.expanduser().resolve()
    try:
        manifest = load_manifest(manifest_path)
    except ValueError as error:
        parser.error(str(error))

    plan = {
        "manifest": str(manifest_path),
        "goal": manifest["goal"],
        "cwd": manifest["cwd"],
        "mode": manifest["mode"],
        "ephemeral_thread": True,
        "inherit_history": False,
        "parallel_read_only": manifest["mode"] == "read-only",
        "serial_write_per_workspace": manifest["mode"] == "workspace-write",
    }
    if args.dry_run:
        print(json.dumps({"status": "dry_run", **plan}, ensure_ascii=False, indent=2))
        return 0

    worker_id = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + uuid.uuid4().hex[:8]
    )
    root = Path(os.environ.get("TOKEN_WORKFLOW_HOME", DEFAULT_HOME)).expanduser()
    lock_file = None
    if manifest["mode"] == "workspace-write":
        path = lock_path(root, manifest["cwd"])
        path.parent.mkdir(parents=True, exist_ok=True)
        lock_file = path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(
                lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB
            )
        except BlockingIOError:
            lock_file.close()
            result = {
                "worker_id": worker_id,
                "status": "blocked",
                "summary": "同一工作区已有写入型 worker 正在执行",
                "changes": [],
                "verification": [],
                "artifacts": [],
                "next_action": "等待当前写入型 worker 完成后再重试",
            }
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2

    try:
        thread_id, raw_response = asyncio.run(
            run_worker(
                args.socket.expanduser(),
                manifest,
                args.timeout,
            )
        )
    except Exception as error:
        result = {
            "worker_id": worker_id,
            "status": "failed",
            "summary": f"ephemeral worker 执行失败: {error}",
            "changes": [],
            "verification": [],
            "artifacts": [],
            "next_action": "检查 app-server 状态或缩小任务范围",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2
    finally:
        if lock_file is not None:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            lock_file.close()

    parsed = parse_worker_result(raw_response)
    output = {
        "worker_id": worker_id,
        "worker_thread_id": thread_id,
        "ephemeral_thread": True,
        "status": parsed["status"],
        "summary": parsed["summary"],
        "changes": parsed["changes"],
        "verification": parsed["verification"],
        "artifacts": parsed["artifacts"],
        "next_action": parsed["next_action"],
    }
    result_path = root / "ephemeral-workers" / f"{worker_id}.json"
    atomic_write_json(
        result_path,
        {
            "version": 1,
            "worker_id": worker_id,
            "created_at": utc_now(),
            "manifest_path": str(manifest_path),
            "worker_thread_id": thread_id,
            "ephemeral_thread": True,
            "plan": plan,
            "prompt": build_prompt(manifest),
            "raw_response": raw_response,
            "result": parsed,
        },
    )
    output["result_path"] = str(result_path)
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0 if output["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
