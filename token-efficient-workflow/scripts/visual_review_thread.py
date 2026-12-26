#!/usr/bin/env python3
"""Run an isolated, ephemeral visual review with original image inputs."""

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


MAX_MANIFEST_BYTES = 128 * 1024
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_ROLES = {"expected", "actual", "reference"}
ALLOWED_SEVERITIES = {"blocker", "major", "minor"}
ALLOWED_TASK_TYPES = {"visual_acceptance", "ocr_extract"}
DEFAULT_VISUAL_REVIEW_CONCURRENCY = 2
MAX_VISUAL_REVIEW_CONCURRENCY = 16
CACHE_VERSION = 1
OUTPUT_SCHEMA_VERSION = 1
PROMPT_VERSION = 1

REVIEW_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["status", "summary", "findings"],
    "properties": {
        "status": {
            "type": "string",
            "enum": ["pass", "fail", "unverified"],
        },
        "summary": {"type": "string", "maxLength": 800},
        "findings": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "id",
                    "result",
                    "severity",
                    "observed",
                    "expected",
                    "asset_ids",
                ],
                "properties": {
                    "id": {"type": "string", "maxLength": 64},
                    "result": {
                        "type": "string",
                        "enum": ["fail", "unverified"],
                    },
                    "severity": {
                        "type": "string",
                        "enum": ["blocker", "major", "minor"],
                    },
                    "observed": {"type": "string", "maxLength": 500},
                    "expected": {"type": "string", "maxLength": 500},
                    "asset_ids": {
                        "type": "array",
                        "maxItems": 8,
                        "items": {"type": "string", "maxLength": 64},
                    },
                },
            },
        },
    },
}

OCR_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["status", "summary", "text_blocks", "uncertainties"],
    "properties": {
        "status": {
            "type": "string",
            "enum": ["complete", "unverified"],
        },
        "summary": {"type": "string", "maxLength": 800},
        "text_blocks": {
            "type": "array",
            "maxItems": 60,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["image_id", "location", "text"],
                "properties": {
                    "image_id": {"type": "string", "maxLength": 64},
                    "location": {"type": "string", "maxLength": 120},
                    "text": {"type": "string", "maxLength": 500},
                },
            },
        },
        "uncertainties": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["image_id", "detail"],
                "properties": {
                    "image_id": {"type": "string", "maxLength": 64},
                    "detail": {"type": "string", "maxLength": 500},
                },
            },
        },
    },
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def require_non_empty_string(data: dict[str, Any], field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"字段 {field} 必须是非空字符串")
    return value.strip()


def load_manifest(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not path.is_file():
        raise ValueError(f"视觉审查清单不存在: {path}")
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError(f"视觉审查清单超过 {MAX_MANIFEST_BYTES} bytes")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"视觉审查清单不是有效 JSON: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("视觉审查清单根节点必须是 JSON object")
    if data.get("version") != 1:
        raise ValueError("视觉审查清单 version 必须为 1")
    require_non_empty_string(data, "goal")
    task_type = str(data.get("task_type") or "visual_acceptance").strip()
    if task_type not in ALLOWED_TASK_TYPES:
        raise ValueError(
            "task_type 必须是 visual_acceptance 或 ocr_extract"
        )

    device = data.get("device")
    if not isinstance(device, dict):
        raise ValueError("device 必须是 object")
    require_non_empty_string(device, "name")
    viewport = device.get("viewport")
    if not isinstance(viewport, dict):
        raise ValueError("device.viewport 必须是 object")
    for field in ("width", "height", "scale"):
        value = viewport.get(field)
        if not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"device.viewport.{field} 必须是正数")

    images = data.get("images")
    if not isinstance(images, list) or not images:
        raise ValueError("images 必须是非空数组")

    image_ids: set[str] = set()
    assets: list[dict[str, Any]] = []
    normalized_images: list[dict[str, Any]] = []
    has_actual = False
    for index, image in enumerate(images):
        if not isinstance(image, dict):
            raise ValueError(f"images[{index}] 必须是 object")
        image_id = require_non_empty_string(image, "id")
        if image_id in image_ids:
            raise ValueError(f"重复图片 id: {image_id}")
        image_ids.add(image_id)
        role = require_non_empty_string(image, "role")
        if role not in ALLOWED_ROLES:
            raise ValueError(f"图片 {image_id} 的 role 非法: {role}")
        if role == "actual":
            has_actual = True
        image_path = Path(require_non_empty_string(image, "path")).expanduser()
        if not image_path.is_absolute() or not image_path.is_file():
            raise ValueError(f"图片 {image_id} 必须是已存在的本地绝对路径")
        if image_path.suffix.lower() not in IMAGE_SUFFIXES:
            raise ValueError(f"图片 {image_id} 格式不支持: {image_path.suffix}")
        state = str(image.get("state") or "").strip()
        description = str(image.get("description") or "").strip()
        assets.append(
            {
                "id": image_id,
                "role": role,
                "path": str(image_path.resolve()),
                "state": state,
                "description": description,
                "sha256": sha256_file(image_path),
                "bytes": image_path.stat().st_size,
            }
        )
        normalized_images.append(
            {
                "id": image_id,
                "role": role,
                "path": str(image_path.resolve()),
                "state": state,
                "description": description,
            }
        )
    if not has_actual:
        raise ValueError("images 至少需要一张 actual 图片")

    raw_checks = data.get("checks")
    if raw_checks is None:
        raw_checks = [] if task_type == "ocr_extract" else None
    if not isinstance(raw_checks, list):
        raise ValueError("checks 必须是数组")
    if task_type == "visual_acceptance" and not raw_checks:
        raise ValueError("visual_acceptance 的 checks 必须是非空数组")

    check_ids: set[str] = set()
    normalized_checks: list[dict[str, Any]] = []
    for index, check in enumerate(raw_checks):
        if not isinstance(check, dict):
            raise ValueError(f"checks[{index}] 必须是 object")
        check_id = require_non_empty_string(check, "id")
        if check_id in check_ids:
            raise ValueError(f"重复检查 id: {check_id}")
        check_ids.add(check_id)
        expectation = require_non_empty_string(check, "expectation")
        severity = require_non_empty_string(check, "severity")
        if severity not in ALLOWED_SEVERITIES:
            raise ValueError(f"检查 {check_id} 的 severity 非法: {severity}")
        linked_ids = check.get("image_ids")
        if (
            not isinstance(linked_ids, list)
            or not linked_ids
            or any(not isinstance(item, str) for item in linked_ids)
        ):
            raise ValueError(f"检查 {check_id} 的 image_ids 必须是非空字符串数组")
        unknown = sorted(set(linked_ids) - image_ids)
        if unknown:
            raise ValueError(f"检查 {check_id} 引用了未知图片: {unknown}")
        normalized_checks.append(
            {
                "id": check_id,
                "expectation": expectation,
                "severity": severity,
                "image_ids": linked_ids,
            }
        )

    raw_known_strings = data.get("known_strings", [])
    if not isinstance(raw_known_strings, list) or any(
        not isinstance(item, str) or not item.strip()
        for item in raw_known_strings
    ):
        raise ValueError("known_strings 必须是非空字符串数组")
    if len(raw_known_strings) > 100:
        raise ValueError("known_strings 最多 100 项")
    known_strings: list[str] = []
    for item in raw_known_strings:
        value = item.strip()
        if len(value) > 500:
            raise ValueError("known_strings 单项不能超过 500 字符")
        if value not in known_strings:
            known_strings.append(value)

    normalized = {
        "version": 1,
        "task_type": task_type,
        "goal": data["goal"].strip(),
        "device": {
            "name": device["name"].strip(),
            "viewport": viewport,
        },
        "images": normalized_images,
        "known_strings": known_strings,
        "checks": normalized_checks,
    }
    return normalized, assets


def build_prompt(
    manifest: dict[str, Any],
    assets: list[dict[str, Any]],
) -> str:
    review_input = {
        "task_type": manifest["task_type"],
        "goal": manifest["goal"],
        "device": manifest["device"],
        "known_strings": manifest["known_strings"],
        "checks": manifest["checks"],
        "assets": [
            {
                "id": asset["id"],
                "role": asset["role"],
                "state": asset["state"],
                "description": asset["description"],
                "sha256": asset["sha256"],
                "bytes": asset["bytes"],
            }
            for asset in assets
        ],
    }
    common = (
        "当前 thread 是全新的临时会话，没有主会话历史。"
        "只检查随后附带的原始图片，不读取仓库、不运行命令、不修改文件，"
        "也不得把源码推断或旧聊天记忆当作图片事实。\n\n"
    )
    if manifest["task_type"] == "ocr_extract":
        instructions = (
            "你是多模态 OCR reviewer，负责从原始图片提取可见文字。\n\n"
            "要求：\n"
            "1. 按图片和阅读顺序返回可见文字块，保留原字符、数字、标点与大小写，"
            "不要擅自纠错或补全。\n"
            "2. known_strings 是精确文案提示，只用于核对，不得把未看见的文案"
            "补进结果。\n"
            "3. 看不清、被裁切、遮挡、歧义或无法确认的片段写入 uncertainties；"
            "存在影响结论的不确定项时返回 unverified。\n"
            "4. text_blocks 的 location 用简短区域描述，不要伪造像素坐标。\n"
            "5. 只返回符合给定 JSON Schema 的 JSON，不要使用 Markdown 代码块"
            "或额外说明。\n\n"
        )
    else:
        instructions = (
            "你是独立、只读的视觉验收 reviewer。\n\n"
            "要求：\n"
            "1. 使用原始像素判断文本、裁切、遮挡、层级、颜色、阴影、间距、对齐、"
            "比例、交互状态和整体视觉一致性。\n"
            "2. known_strings 只作为精确文案提示；不得把文字存在等同于视觉通过。\n"
            "3. 缺少期望图、截图状态不匹配、内容不可见或无法确定时返回 unverified。\n"
            "4. 同一审查单元内的期望图、实际图和关联状态必须联合判断。\n"
            "5. 只返回符合给定 JSON Schema 的 JSON，不要使用 Markdown 代码块"
            "或额外说明。\n\n"
        )
    return (
        common
        + instructions
        + "审查输入：\n"
        + json.dumps(review_input, ensure_ascii=False, indent=2)
    )


def build_turn_input(
    prompt: str,
    assets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    inputs: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for index, asset in enumerate(assets, start=1):
        inputs.append(
            {
                "type": "text",
                "text": (
                    f"图片 {index}: id={asset['id']}, role={asset['role']}, "
                    f"state={asset['state'] or '未注明'}。"
                ),
            }
        )
        inputs.append(
            {
                "type": "localImage",
                "path": asset["path"],
                "detail": "original",
            }
        )
    return inputs


class ReviewConnection:
    def __init__(self, websocket: Any, timeout: float) -> None:
        self.websocket = websocket
        self.timeout = timeout
        self.request_id = 0

    async def receive(self) -> dict[str, Any]:
        while True:
            raw = await asyncio.wait_for(
                self.websocket.recv(),
                timeout=self.timeout,
            )
            try:
                message = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            if isinstance(message, dict):
                return message

    async def request(
        self,
        method: str,
        params: dict[str, Any],
        notifications: list[dict[str, Any]] | None = None,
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
            message = await self.receive()
            if message.get("id") == current_id:
                if message.get("error"):
                    raise RuntimeError(
                        json.dumps(message["error"], ensure_ascii=False)
                    )
                result = message.get("result")
                return result if isinstance(result, dict) else {}
            if notifications is not None and "method" in message:
                notifications.append(message)

    async def initialize(self) -> None:
        await self.request(
            "initialize",
            {
                "clientInfo": {
                    "name": "token-efficient-workflow-visual-review",
                    "title": "Token Efficient Workflow Visual Review",
                    "version": "1.0.0",
                }
            },
        )
        await self.websocket.send(
            json.dumps({"method": "initialized", "params": {}})
        )


def output_schema_for_task(task_type: str) -> dict[str, Any]:
    if task_type == "ocr_extract":
        return OCR_OUTPUT_SCHEMA
    return REVIEW_OUTPUT_SCHEMA


def parse_reviewer_result(
    text: str,
    task_type: str = "visual_acceptance",
) -> dict[str, Any]:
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
        return parse_failure_result(
            task_type,
            f"reviewer 未返回有效 JSON: {error}",
            text,
        )
    if not isinstance(result, dict):
        return parse_failure_result(
            task_type,
            "reviewer 输出根节点不是 JSON object",
            text,
        )
    if task_type == "ocr_extract":
        return sanitize_ocr_result(result)
    return sanitize_visual_result(result)


def parse_failure_result(
    task_type: str,
    summary: str,
    raw_text: str,
) -> dict[str, Any]:
    if task_type == "ocr_extract":
        return {
            "status": "unverified",
            "summary": summary,
            "text_blocks": [],
            "uncertainties": [
                {"image_id": "*", "detail": "reviewer 输出无法解析"}
            ],
            "raw_response": raw_text[:4000],
        }
    return {
        "status": "unverified",
        "summary": summary,
        "findings": [],
        "raw_response": raw_text[:4000],
    }


def sanitize_visual_result(result: dict[str, Any]) -> dict[str, Any]:
    status = result.get("status")
    if status not in {"pass", "fail", "unverified"}:
        status = "unverified"
    summary = result.get("summary")
    if not isinstance(summary, str):
        summary = ""
    raw_findings = result.get("findings")
    if not isinstance(raw_findings, list):
        return {
            "status": "unverified",
            "summary": summary[:800],
            "findings": [],
            "raw_response": json.dumps(
                result, ensure_ascii=False
            )[:4000],
        }

    findings: list[dict[str, Any]] = []
    for item in raw_findings[:20]:
        if not isinstance(item, dict):
            continue
        finding_id = item.get("id")
        finding_result = item.get("result")
        severity = item.get("severity")
        observed = item.get("observed")
        expected = item.get("expected")
        asset_ids = item.get("asset_ids")
        if (
            not isinstance(finding_id, str)
            or finding_result not in {"fail", "unverified"}
            or severity not in ALLOWED_SEVERITIES
            or not isinstance(observed, str)
            or not isinstance(expected, str)
            or not isinstance(asset_ids, list)
            or any(not isinstance(asset_id, str) for asset_id in asset_ids)
        ):
            continue
        findings.append(
            {
                "id": finding_id[:64],
                "result": finding_result,
                "severity": severity,
                "observed": observed[:500],
                "expected": expected[:500],
                "asset_ids": [
                    asset_id[:64] for asset_id in asset_ids[:8]
                ],
            }
        )
    if status == "fail" and not findings:
        status = "unverified"
        summary = summary or "reviewer 返回 fail，但没有可复核的 finding"
    return {
        "status": status,
        "summary": summary[:800],
        "findings": findings,
    }


def sanitize_ocr_result(result: dict[str, Any]) -> dict[str, Any]:
    status = result.get("status")
    if status not in {"complete", "unverified"}:
        status = "unverified"
    summary = result.get("summary")
    if not isinstance(summary, str):
        summary = ""

    raw_blocks = result.get("text_blocks")
    raw_uncertainties = result.get("uncertainties")
    if not isinstance(raw_blocks, list) or not isinstance(
        raw_uncertainties, list
    ):
        return {
            "status": "unverified",
            "summary": summary[:800],
            "text_blocks": [],
            "uncertainties": [
                {"image_id": "*", "detail": "reviewer 输出字段不完整"}
            ],
            "raw_response": json.dumps(
                result, ensure_ascii=False
            )[:4000],
        }

    text_blocks: list[dict[str, str]] = []
    for item in raw_blocks[:60]:
        if not isinstance(item, dict):
            continue
        image_id = item.get("image_id")
        location = item.get("location")
        text = item.get("text")
        if not all(
            isinstance(value, str)
            for value in (image_id, location, text)
        ):
            continue
        text_blocks.append(
            {
                "image_id": image_id[:64],
                "location": location[:120],
                "text": text[:500],
            }
        )

    uncertainties: list[dict[str, str]] = []
    for item in raw_uncertainties[:20]:
        if not isinstance(item, dict):
            continue
        image_id = item.get("image_id")
        detail = item.get("detail")
        if not isinstance(image_id, str) or not isinstance(detail, str):
            continue
        uncertainties.append(
            {
                "image_id": image_id[:64],
                "detail": detail[:500],
            }
        )
    return {
        "status": status,
        "summary": summary[:800],
        "text_blocks": text_blocks,
        "uncertainties": uncertainties,
    }


def consume_notification(
    message: dict[str, Any],
    thread_id: str,
    turn_id: str,
    messages: list[str],
) -> tuple[bool, dict[str, Any]]:
    method = str(message.get("method") or "")
    params = message.get("params") or {}
    if not isinstance(params, dict) or params.get("threadId") != thread_id:
        return False, {}

    if method == "item/completed" and params.get("turnId") == turn_id:
        item = params.get("item") or {}
        if isinstance(item, dict) and item.get("type") == "agentMessage":
            text = item.get("text")
            if isinstance(text, str) and text.strip():
                messages.append(text)
        return False, {}

    if method == "turn/completed":
        turn = params.get("turn") or {}
        if isinstance(turn, dict) and turn.get("id") == turn_id:
            return True, turn
    return False, {}


def workflow_home() -> Path:
    return Path(
        os.environ.get("TOKEN_WORKFLOW_HOME", DEFAULT_HOME)
    ).expanduser()


def visual_cache_key(
    manifest: dict[str, Any],
    assets: list[dict[str, Any]],
) -> str:
    cache_input = {
        "cache_version": CACHE_VERSION,
        "output_schema_version": OUTPUT_SCHEMA_VERSION,
        "prompt_version": PROMPT_VERSION,
        "task_type": manifest["task_type"],
        "goal": manifest["goal"],
        "device": manifest["device"],
        "known_strings": manifest["known_strings"],
        "checks": manifest["checks"],
        "images": [
            {
                "id": asset["id"],
                "role": asset["role"],
                "state": asset["state"],
                "description": asset["description"],
                "sha256": asset["sha256"],
                "bytes": asset["bytes"],
            }
            for asset in assets
        ],
    }
    canonical = json.dumps(
        cache_input,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def cache_path_for(root: Path, cache_key: str) -> Path:
    return root / "visual-review-cache" / f"{cache_key}.json"


def load_cache(
    path: Path,
    cache_key: str,
    task_type: str,
) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if (
        not isinstance(data, dict)
        or data.get("version") != CACHE_VERSION
        or data.get("cache_key") != cache_key
        or data.get("task_type") != task_type
        or data.get("output_schema_version") != OUTPUT_SCHEMA_VERSION
        or not isinstance(data.get("result"), dict)
    ):
        return None
    return data


def acquire_key_lock(root: Path, cache_key: str) -> Any:
    lock_path = root / "visual-review-locks" / f"{cache_key}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = lock_path.open("a+", encoding="utf-8")
    fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
    return lock_file


def release_lock(lock_file: Any | None) -> None:
    if lock_file is None:
        return
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        lock_file.close()


def max_visual_review_concurrency() -> int:
    raw = os.environ.get(
        "TOKEN_WORKFLOW_VISUAL_CONCURRENCY",
        str(DEFAULT_VISUAL_REVIEW_CONCURRENCY),
    )
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_VISUAL_REVIEW_CONCURRENCY
    return max(1, min(MAX_VISUAL_REVIEW_CONCURRENCY, value))


def acquire_visual_slot(
    root: Path,
    limit: int,
) -> tuple[Any | None, int | None]:
    slot_root = root / "visual-review-slots"
    slot_root.mkdir(parents=True, exist_ok=True)
    for index in range(limit):
        lock_path = slot_root / f"slot-{index}.lock"
        lock_file = lock_path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(
                lock_file.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )
        except BlockingIOError:
            lock_file.close()
            continue
        return lock_file, index
    return None, None


async def run_review(
    socket_path: Path,
    root: Path,
    manifest: dict[str, Any],
    assets: list[dict[str, Any]],
    timeout: float,
) -> tuple[str, str, str]:
    try:
        import websockets
    except ImportError as error:
        raise RuntimeError("需要 Python websockets 包才能连接 app-server") from error

    ensure_daemon(socket_path)
    review_cwd = root / "visual-review-cwd"
    review_cwd.mkdir(parents=True, exist_ok=True)
    prompt = build_prompt(manifest, assets)
    turn_input = build_turn_input(prompt, assets)
    output_schema = output_schema_for_task(manifest["task_type"])
    reviewer_kind = (
        "OCR reviewer"
        if manifest["task_type"] == "ocr_extract"
        else "视觉验收 reviewer"
    )

    async with websockets.unix_connect(
        str(socket_path), "ws://localhost/"
    ) as websocket:
        connection = ReviewConnection(websocket, timeout)
        await connection.initialize()
        started = await connection.request(
            "thread/start",
            {
                "cwd": str(review_cwd),
                "ephemeral": True,
                "sandbox": "read-only",
                "approvalPolicy": "never",
                "developerInstructions": (
                    "当前 thread 已经是由 visual_review_thread.py 创建的"
                    f"最终{reviewer_kind}。禁止再次调用该脚本、加载同类 skill、"
                    "创建新 thread、委派任务、修改文件或运行仓库命令。"
                    "只检查随消息附带的原始图片，并严格返回一次要求格式的 JSON。"
                ),
            },
        )
        thread = started.get("thread") or {}
        thread_id = str(thread.get("id") or "")
        if not thread_id:
            raise RuntimeError("thread/start 未返回视觉审查 thread id")

        notifications: list[dict[str, Any]] = []
        started_turn = await connection.request(
            "turn/start",
            {
                "threadId": thread_id,
                "input": turn_input,
                "outputSchema": output_schema,
            },
            notifications,
        )
        turn = started_turn.get("turn") or {}
        turn_id = str(turn.get("id") or "")
        if not turn_id:
            raise RuntimeError("turn/start 未返回视觉审查 turn id")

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

        if not messages:
            return thread_id, "", ""
        return thread_id, messages[-1], prompt


def task_result_fields(
    task_type: str,
    parsed: dict[str, Any],
) -> dict[str, Any]:
    if task_type == "ocr_extract":
        return {
            "text_blocks": parsed.get("text_blocks", []),
            "uncertainties": parsed.get("uncertainties", []),
        }
    return {"findings": parsed.get("findings", [])}


def success_exit_code(task_type: str, status: str) -> int:
    successful = (
        {"complete"}
        if task_type == "ocr_extract"
        else {"pass", "fail"}
    )
    return 0 if status in successful else 2


def blocked_result(
    review_id: str,
    task_type: str,
    cache_key: str,
    limit: int,
) -> dict[str, Any]:
    summary = (
        f"视觉 worker 并发槽已满（上限 {limit}），未启动新 thread"
    )
    result: dict[str, Any] = {
        "review_id": review_id,
        "task_type": task_type,
        "status": "blocked",
        "summary": summary,
        "cache_hit": False,
        "cache_key": cache_key,
        "max_concurrency": limit,
    }
    if task_type == "ocr_extract":
        result["text_blocks"] = []
        result["uncertainties"] = [
            {"image_id": "*", "detail": summary}
        ]
    else:
        result["findings"] = []
    return result


def cached_result_output(
    entry: dict[str, Any],
    cache_key: str,
    cache_path: Path,
) -> dict[str, Any]:
    task_type = str(entry["task_type"])
    raw_result = entry["result"]
    parsed = (
        sanitize_ocr_result(raw_result)
        if task_type == "ocr_extract"
        else sanitize_visual_result(raw_result)
    )
    output = {
        "review_id": f"cache-{cache_key[:16]}",
        "source_review_id": entry.get("source_review_id", ""),
        "task_type": task_type,
        "status": parsed["status"],
        "summary": parsed["summary"],
        **task_result_fields(task_type, parsed),
        "cache_hit": True,
        "cache_key": cache_key,
        "cache_path": str(cache_path),
        "result_path": entry.get("source_result_path") or str(cache_path),
    }
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--socket", type=Path, default=DEFAULT_APP_SERVER_SOCKET)
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    manifest_path = args.manifest.expanduser().resolve()
    try:
        manifest, assets = load_manifest(manifest_path)
    except ValueError as error:
        parser.error(str(error))

    root = workflow_home()
    cache_key = visual_cache_key(manifest, assets)
    cache_path = cache_path_for(root, cache_key)
    concurrency_limit = max_visual_review_concurrency()
    prompt = build_prompt(manifest, assets)
    turn_input = build_turn_input(prompt, assets)
    plan = {
        "manifest": str(manifest_path),
        "task_type": manifest["task_type"],
        "goal": manifest["goal"],
        "image_count": len(assets),
        "known_string_count": len(manifest["known_strings"]),
        "images": [
            {
                "id": asset["id"],
                "role": asset["role"],
                "path": asset["path"],
                "detail": "original",
                "sha256": asset["sha256"],
            }
            for asset in assets
        ],
        "ephemeral_thread": True,
        "inherit_history": False,
        "sandbox": "read-only",
        "cache_key": cache_key,
        "cache_path": str(cache_path),
        "max_concurrency": concurrency_limit,
    }
    if args.dry_run:
        print(
            json.dumps(
                {
                    "status": "dry_run",
                    **plan,
                    "cache_hit": load_cache(
                        cache_path,
                        cache_key,
                        manifest["task_type"],
                    )
                    is not None,
                    "turn_input_count": len(turn_input),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    cached = load_cache(
        cache_path,
        cache_key,
        manifest["task_type"],
    )
    if cached is not None:
        output = cached_result_output(cached, cache_key, cache_path)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return success_exit_code(manifest["task_type"], output["status"])

    review_id = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + uuid.uuid4().hex[:8]
    )
    key_lock = None
    slot_lock = None
    try:
        key_lock = acquire_key_lock(root, cache_key)
        cached = load_cache(
            cache_path,
            cache_key,
            manifest["task_type"],
        )
        if cached is not None:
            output = cached_result_output(cached, cache_key, cache_path)
            print(json.dumps(output, ensure_ascii=False, indent=2))
            return success_exit_code(manifest["task_type"], output["status"])

        slot_lock, _slot_index = acquire_visual_slot(
            root,
            concurrency_limit,
        )
        if slot_lock is None:
            print(
                json.dumps(
                    blocked_result(
                        review_id,
                        manifest["task_type"],
                        cache_key,
                        concurrency_limit,
                    ),
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 2

        try:
            thread_id, raw_response, prompt = asyncio.run(
                run_review(
                    args.socket.expanduser(),
                    root,
                    manifest,
                    assets,
                    args.timeout,
                )
            )
        except Exception as error:
            summary = f"视觉审查 thread 执行失败: {error}"
            result: dict[str, Any] = {
                "review_id": review_id,
                "task_type": manifest["task_type"],
                "status": "unverified",
                "summary": summary,
                "cache_hit": False,
                "cache_key": cache_key,
            }
            if manifest["task_type"] == "ocr_extract":
                result["text_blocks"] = []
                result["uncertainties"] = [
                    {"image_id": "*", "detail": summary}
                ]
            else:
                result["findings"] = []
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2

        parsed = parse_reviewer_result(
            raw_response,
            manifest["task_type"],
        )
        output = {
            "review_id": review_id,
            "task_type": manifest["task_type"],
            "reviewer_thread_id": thread_id,
            "ephemeral_thread": True,
            "status": parsed.get("status", "unverified"),
            "summary": parsed.get("summary", ""),
            **task_result_fields(manifest["task_type"], parsed),
            "cache_hit": False,
            "cache_key": cache_key,
            "cache_path": str(cache_path),
        }
        result_path = root / "visual-reviews" / f"{review_id}.json"
        atomic_write_json(
            result_path,
            {
                "version": 1,
                "review_id": review_id,
                "created_at": utc_now(),
                "task_type": manifest["task_type"],
                "manifest_path": str(manifest_path),
                "reviewer_thread_id": thread_id,
                "ephemeral_thread": True,
                "plan": plan,
                "prompt": prompt,
                "raw_response": raw_response,
                "result": parsed,
            },
        )
        output["result_path"] = str(result_path)

        # Malformed model output is retryable and must not poison the cache.
        if "raw_response" not in parsed:
            atomic_write_json(
                cache_path,
                {
                    "version": CACHE_VERSION,
                    "cache_key": cache_key,
                    "created_at": utc_now(),
                    "task_type": manifest["task_type"],
                    "output_schema_version": OUTPUT_SCHEMA_VERSION,
                    "prompt_version": PROMPT_VERSION,
                    "manifest_path": str(manifest_path),
                    "source_review_id": review_id,
                    "source_result_path": str(result_path),
                    "result": parsed,
                },
            )

        print(json.dumps(output, ensure_ascii=False, indent=2))
        return success_exit_code(
            manifest["task_type"],
            output["status"],
        )
    finally:
        release_lock(slot_lock)
        release_lock(key_lock)


if __name__ == "__main__":
    raise SystemExit(main())
