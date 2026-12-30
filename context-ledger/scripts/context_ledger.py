#!/usr/bin/env python3
"""Archive Codex transcripts and provide exact context retrieval."""

from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional
from urllib.parse import unquote, unquote_to_bytes, urlparse


SCHEMA_VERSION = 2
SUMMARY_DIR_NAME = ".codex"
SUMMARY_SUBDIR = "context-ledger"
IMAGES_DIR_NAME = "images"
IMAGES_INDEX_NAME = "images.jsonl"

IMAGE_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/bmp": "bmp",
    "image/tiff": "tiff",
    "image/svg+xml": "svg",
}


def positive_int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


def nonnegative_float_env(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.environ.get(name, str(default))))
    except ValueError:
        return default


DEFAULT_KEEP_SNAPSHOTS = positive_int_env("CONTEXT_LEDGER_KEEP_SNAPSHOTS", 2)
DEFAULT_ORPHAN_GRACE_HOURS = nonnegative_float_env(
    "CONTEXT_LEDGER_ORPHAN_GRACE_HOURS", 24.0
)
DEFAULT_TTFT_COMPACT_THRESHOLD_MS = positive_int_env(
    "CONTEXT_LEDGER_TTFT_COMPACT_THRESHOLD_MS", 8000
)
DEFAULT_TTFT_WAIT_SECONDS = nonnegative_float_env(
    "CONTEXT_LEDGER_TTFT_WAIT_SECONDS", 6.0
)
DEFAULT_APP_SERVER_SOCKET = Path(
    os.environ.get(
        "CONTEXT_LEDGER_APP_SERVER_SOCKET",
        "~/.codex/app-server-control/app-server-control.sock",
    )
).expanduser()
DEFAULT_DESKTOP_IPC_SOCKET = Path(
    os.environ.get(
        "CONTEXT_LEDGER_DESKTOP_IPC_SOCKET",
        "~/.codex/ipc/ipc.sock",
    )
).expanduser()
DEFAULT_THREAD_WRITER_LOCK_ROOT = Path(
    os.environ.get(
        "CONTEXT_LEDGER_THREAD_WRITER_LOCK_ROOT",
        str(
            Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser()
            / "thread-writer-locks"
        ),
    )
).expanduser()
PREVIEW_CHARS = 1200


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def json_dump(value: Any, *, pretty: bool = False) -> str:
    if pretty:
        return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def ensure_private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        path.chmod(0o700)


def atomic_write(path: Path, data: bytes) -> None:
    ensure_private_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        with contextlib.suppress(OSError):
            os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
        with contextlib.suppress(OSError):
            path.chmod(0o600)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write(path, text.encode("utf-8"))


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json_dump(value, pretty=True) + "\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_ends_with_newline(path: Path) -> bool:
    if path.stat().st_size == 0:
        return False
    with path.open("rb") as handle:
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) == b"\n"


def safe_component(value: str, fallback: str = "unknown") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")
    return cleaned[:120] or fallback


def parse_json_line(raw: bytes) -> Optional[dict[str, Any]]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def iter_raw_lines(path: Path) -> Iterator[tuple[int, int, bytes]]:
    offset = 0
    line_no = 0
    with path.open("rb") as handle:
        for raw in handle:
            line_no += 1
            yield line_no, offset, raw
            offset += len(raw)


def iter_input_image_nodes(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if value.get("type") == "input_image":
            yield value
        for child in value.values():
            yield from iter_input_image_nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_input_image_nodes(child)


def input_image_url(node: dict[str, Any]) -> str:
    value = node.get("image_url")
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        url = value.get("url")
        if isinstance(url, str):
            return url
    return ""


def decode_data_url(value: str) -> tuple[str, bytes, bool]:
    match = re.match(r"^data:([^,]*?),(.*)$", value, re.DOTALL | re.IGNORECASE)
    if not match:
        raise ValueError("invalid data URL")
    header, payload = match.groups()
    parts = [part.strip() for part in header.split(";")]
    mime_type = (parts[0] if parts and parts[0] else "text/plain").lower()
    is_base64 = any(part.lower() == "base64" for part in parts[1:])
    if is_base64:
        compact = re.sub(r"\s+", "", payload)
        compact += "=" * (-len(compact) % 4)
        try:
            data = base64.b64decode(compact, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"invalid base64 payload: {exc}") from exc
    else:
        data = unquote_to_bytes(payload)
    return mime_type, data, is_base64


def sniff_image_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    return ""


def jpeg_dimensions(data: bytes) -> tuple[Optional[int], Optional[int]]:
    offset = 2
    sof_markers = {
        0xC0,
        0xC1,
        0xC2,
        0xC3,
        0xC5,
        0xC6,
        0xC7,
        0xC9,
        0xCA,
        0xCB,
        0xCD,
        0xCE,
        0xCF,
    }
    while offset + 3 < len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset >= len(data):
            break
        marker = data[offset]
        offset += 1
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if offset + 2 > len(data):
            break
        segment_length = int.from_bytes(data[offset : offset + 2], "big")
        if segment_length < 2:
            break
        if marker in sof_markers and offset + 7 <= len(data):
            height = int.from_bytes(data[offset + 3 : offset + 5], "big")
            width = int.from_bytes(data[offset + 5 : offset + 7], "big")
            return width or None, height or None
        offset += segment_length
    return None, None


def image_dimensions(
    data: bytes, mime_type: str
) -> tuple[Optional[int], Optional[int]]:
    if mime_type == "image/png" and len(data) >= 24:
        return (
            int.from_bytes(data[16:20], "big") or None,
            int.from_bytes(data[20:24], "big") or None,
        )
    if mime_type == "image/gif" and len(data) >= 10:
        return (
            int.from_bytes(data[6:8], "little") or None,
            int.from_bytes(data[8:10], "little") or None,
        )
    if mime_type == "image/jpeg":
        return jpeg_dimensions(data)
    if mime_type == "image/webp" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X":
            width = int.from_bytes(data[24:27], "little") + 1
            height = int.from_bytes(data[27:30], "little") + 1
            return width, height
        if chunk == b"VP8L" and len(data) >= 25:
            bits = int.from_bytes(data[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if chunk == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
            return (
                int.from_bytes(data[26:28], "little") & 0x3FFF,
                int.from_bytes(data[28:30], "little") & 0x3FFF,
            )
    return None, None


def image_extension(mime_type: str) -> str:
    known = IMAGE_EXTENSIONS.get(mime_type)
    if known:
        return known
    subtype = mime_type.split("/", 1)[-1]
    cleaned = re.sub(r"[^a-z0-9]+", "", subtype.lower())
    return cleaned[:12] or "img"


def extract_text_fragments(value: Any) -> list[str]:
    fragments: list[str] = []

    def visit(item: Any) -> None:
        if item is None:
            return
        if isinstance(item, str):
            fragments.append(item)
            return
        if isinstance(item, list):
            for child in item:
                visit(child)
            return
        if isinstance(item, dict):
            for key in ("text", "output", "arguments", "command", "summary_text"):
                if key in item:
                    visit(item[key])
            if not fragments and "content" in item:
                visit(item["content"])

    visit(value)
    return fragments


def first_line_preview(text: str, limit: int = PREVIEW_CHARS) -> str:
    normalized = re.sub(r"\s+", " ", text).strip()
    return normalized[:limit]


def extract_line_meta(value: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not value:
        return {
            "type": "",
            "payload_type": "",
            "item_type": "",
            "role": "",
            "item_id": "",
            "call_id": "",
            "turn_id": "",
            "timestamp": "",
            "preview": "",
            "chars": 0,
        }

    payload = value.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    item = payload.get("item")
    if not isinstance(item, dict):
        item = {}

    outer_type = str(value.get("type") or "")
    payload_type = str(payload.get("type") or "")
    item_type = str(item.get("type") or "")
    role = str(payload.get("role") or item.get("role") or "")
    item_id = str(payload.get("id") or item.get("id") or "")
    call_id = str(payload.get("call_id") or item.get("call_id") or "")
    turn_id = str(payload.get("turn_id") or item.get("turn_id") or "")
    timestamp = str(value.get("timestamp") or "")

    text_candidates: list[str] = []
    for source in (payload, item, value):
        text_candidates.extend(extract_text_fragments(source))
    text = "\n".join(part for part in text_candidates if part)
    image_nodes = list(iter_input_image_nodes(value))
    if text:
        preview = first_line_preview(text)
    elif image_nodes:
        preview = f"[image input_image x{len(image_nodes)}]"
    else:
        preview = first_line_preview(json_dump(value, pretty=False))

    return {
        "type": outer_type,
        "payload_type": payload_type,
        "item_type": item_type,
        "role": role,
        "item_id": item_id,
        "call_id": call_id,
        "turn_id": turn_id,
        "timestamp": timestamp,
        "preview": preview,
        "chars": len(text),
    }


def detect_session_id(path: Path) -> str:
    for _, _, raw in iter_raw_lines(path):
        value = parse_json_line(raw)
        if not value:
            continue
        payload = value.get("payload")
        if not isinstance(payload, dict):
            continue
        if value.get("type") == "session_meta":
            for key in ("session_id", "id", "thread_id"):
                candidate = payload.get(key)
                if candidate:
                    return str(candidate)
        for key in ("thread_id", "session_id"):
            candidate = payload.get(key)
            if candidate:
                return str(candidate)
    match = re.search(
        r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
        path.name,
        re.IGNORECASE,
    )
    return match.group(1) if match else safe_component(path.stem)


def project_home(cwd: str | Path) -> Path:
    return Path(cwd).expanduser().resolve() / SUMMARY_DIR_NAME / SUMMARY_SUBDIR


def default_home() -> Path:
    override = os.environ.get("CONTEXT_LEDGER_HOME")
    if override:
        return Path(override).expanduser()
    return project_home(Path.cwd())


def home_dir(value: Optional[str]) -> Path:
    return Path(value).expanduser() if value else default_home()


def event_home(args: argparse.Namespace, event: dict[str, Any]) -> Path:
    value = getattr(args, "home", None)
    if value:
        return Path(value).expanduser()
    override = os.environ.get("CONTEXT_LEDGER_HOME")
    if override:
        return Path(override).expanduser()
    cwd = str(event.get("cwd") or "")
    return project_home(cwd) if cwd else default_home()


def session_dir(ledger_home: Path, session_id: str) -> Path:
    return ledger_home / safe_component(session_id)


def latest_pointer(ledger_home: Path, session_id: str) -> Path:
    return ledger_home / "latest" / f"{safe_component(session_id)}.json"


def load_pointer(ledger_home: Path, session_id: str) -> Optional[dict[str, Any]]:
    path = latest_pointer(ledger_home, session_id)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def orphan_state_path(ledger_home: Path, session_id: str) -> Path:
    return ledger_home / "orphan-state" / f"{safe_component(session_id)}.json"


def load_orphan_state(
    ledger_home: Path, session_id: str
) -> Optional[dict[str, Any]]:
    path = orphan_state_path(ledger_home, session_id)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    return value if isinstance(value, dict) else None


def find_snapshot(
    *,
    ledger_home: Path,
    session_id: Optional[str] = None,
    snapshot: Optional[str] = None,
) -> Optional[Path]:
    if snapshot:
        candidate = Path(snapshot).expanduser().resolve()
        return candidate if (candidate / "manifest.json").exists() else None
    if session_id:
        pointer = load_pointer(ledger_home, session_id)
        if pointer:
            candidate = Path(pointer.get("snapshot_dir", "")).expanduser()
            if (candidate / "manifest.json").exists():
                return candidate
        return None
    latest_dir = ledger_home / "latest"
    pointers = sorted(
        latest_dir.glob("*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    ) if latest_dir.exists() else []
    for pointer_path in pointers:
        try:
            pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
            candidate = Path(pointer.get("snapshot_dir", "")).expanduser()
        except (OSError, json.JSONDecodeError):
            continue
        if (candidate / "manifest.json").exists():
            return candidate
    return None


def copy_source_prefix(source: Path, destination: Path) -> tuple[int, str]:
    ensure_private_dir(destination.parent)
    source_size = source.stat().st_size
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", dir=str(destination.parent)
    )
    digest = hashlib.sha256()
    copied = 0
    try:
        with os.fdopen(fd, "wb") as out_handle, source.open("rb") as in_handle:
            while copied < source_size:
                chunk = in_handle.read(min(1024 * 1024, source_size - copied))
                if not chunk:
                    break
                out_handle.write(chunk)
                digest.update(chunk)
                copied += len(chunk)
        with contextlib.suppress(OSError):
            os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, destination)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)
    return copied, digest.hexdigest()


def build_index(archive_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    index: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    first_timestamp = ""
    last_timestamp = ""

    for line_no, offset, raw in iter_raw_lines(archive_path):
        parsed = parse_json_line(raw)
        meta = extract_line_meta(parsed)
        digest = sha256_bytes(raw)
        kind = ":".join(
            part for part in (meta["type"], meta["payload_type"], meta["item_type"]) if part
        ) or "unknown"
        counts[kind] += 1
        if meta["timestamp"]:
            first_timestamp = first_timestamp or meta["timestamp"]
            last_timestamp = meta["timestamp"]
        index.append(
            {
                "id": f"L{line_no:07d}",
                "line": line_no,
                "byte_offset": offset,
                "byte_length": len(raw),
                "sha256": digest,
                **meta,
                "kind": kind,
            }
        )

    summary = {
        "line_count": len(index),
        "kind_counts": dict(sorted(counts.items())),
        "first_timestamp": first_timestamp,
        "last_timestamp": last_timestamp,
    }
    return index, summary


def summarize_images(entries: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts = Counter(str(entry.get("status") or "unknown") for entry in entries)
    unique_files: dict[str, int] = {}
    mime_counts: Counter[str] = Counter()
    for entry in entries:
        if entry.get("status") != "extracted":
            continue
        relative_path = str(entry.get("path") or "")
        byte_count = int(entry.get("bytes") or 0)
        if relative_path:
            unique_files.setdefault(relative_path, byte_count)
        mime_type = str(entry.get("mime_type") or "")
        if mime_type:
            mime_counts[mime_type] += 1
    return {
        "count": len(entries),
        "status_counts": dict(sorted(status_counts.items())),
        "extracted_count": status_counts.get("extracted", 0),
        "external_count": status_counts.get("external", 0),
        "local_path_count": status_counts.get("local_path", 0),
        "unsupported_count": status_counts.get("unsupported", 0),
        "error_count": status_counts.get("error", 0),
        "unique_files": len(unique_files),
        "bytes": sum(unique_files.values()),
        "by_mime": dict(sorted(mime_counts.items())),
    }


def extract_images(
    archive_path: Path, output_root: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    written_paths: set[str] = set()
    for line_no, _, raw in iter_raw_lines(archive_path):
        parsed = parse_json_line(raw)
        if not parsed:
            continue
        image_nodes = list(iter_input_image_nodes(parsed))
        if not image_nodes:
            continue
        meta = extract_line_meta(parsed)
        kind = ":".join(
            part
            for part in (
                meta.get("type"),
                meta.get("payload_type"),
                meta.get("item_type"),
            )
            if part
        )
        for image_index, node in enumerate(image_nodes, 1):
            entry: dict[str, Any] = {
                "id": f"I{len(entries) + 1:06d}",
                "line": line_no,
                "image_index": image_index,
                "record_kind": kind,
                "role": meta.get("role") or "",
                "item_id": meta.get("item_id") or "",
                "call_id": meta.get("call_id") or "",
                "turn_id": meta.get("turn_id") or "",
                "timestamp": meta.get("timestamp") or "",
                "detail": str(node.get("detail") or ""),
            }
            source_url = input_image_url(node)
            if not source_url:
                entry.update(
                    {
                        "status": "unsupported",
                        "error": "input_image.image_url missing",
                    }
                )
                entries.append(entry)
                continue
            if source_url.lower().startswith("data:"):
                try:
                    declared_mime, data, _ = decode_data_url(source_url)
                except ValueError as exc:
                    entry.update({"status": "error", "error": str(exc)})
                    entries.append(entry)
                    continue
                mime_type = sniff_image_mime(data) or declared_mime
                if not mime_type.startswith("image/"):
                    entry.update(
                        {
                            "status": "unsupported",
                            "error": f"unsupported data URL MIME type: {mime_type}",
                            "bytes": len(data),
                        }
                    )
                    entries.append(entry)
                    continue
                digest = sha256_bytes(data)
                extension = image_extension(mime_type)
                relative_path = (
                    Path(IMAGES_DIR_NAME) / f"{digest}.{extension}"
                ).as_posix()
                destination = output_root / relative_path
                if relative_path not in written_paths:
                    atomic_write(destination, data)
                    written_paths.add(relative_path)
                width, height = image_dimensions(data, mime_type)
                entry.update(
                    {
                        "status": "extracted",
                        "mime_type": mime_type,
                        "bytes": len(data),
                        "sha256": digest,
                        "width": width,
                        "height": height,
                        "path": relative_path,
                    }
                )
                entries.append(entry)
                continue
            parsed_url = urlparse(source_url)
            if parsed_url.scheme in {"http", "https"}:
                entry.update({"status": "external", "source_url": source_url})
            elif parsed_url.scheme == "file":
                entry.update(
                    {
                        "status": "local_path",
                        "source_path": unquote(parsed_url.path),
                    }
                )
            else:
                entry.update(
                    {
                        "status": "unsupported",
                        "error": f"unsupported image URL scheme: {parsed_url.scheme or 'none'}",
                    }
                )
            entries.append(entry)
    return entries, summarize_images(entries)


def load_image_entries(snapshot_dir: Path) -> list[dict[str, Any]]:
    path = snapshot_dir / IMAGES_INDEX_NAME
    if not path.exists():
        return []
    entries: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                entries.append(json.loads(line))
    return entries


def refresh_snapshot_images(snapshot_dir: Path) -> dict[str, Any]:
    archive_path = snapshot_dir / "transcript.jsonl"
    temp_root = Path(
        tempfile.mkdtemp(prefix=".images-", dir=str(snapshot_dir))
    )
    old_images_dir = snapshot_dir / IMAGES_DIR_NAME
    trash_dir = snapshot_dir / f".images-trash-{time.time_ns()}"
    moved_old = False
    installed_new = False
    try:
        entries, image_summary = extract_images(archive_path, temp_root)
        images_index_text = "".join(
            json_dump(entry) + "\n" for entry in entries
        )
        atomic_write_text(temp_root / IMAGES_INDEX_NAME, images_index_text)
        if old_images_dir.exists():
            os.replace(old_images_dir, trash_dir)
            moved_old = True
        new_images_dir = temp_root / IMAGES_DIR_NAME
        if new_images_dir.exists():
            os.replace(new_images_dir, old_images_dir)
            installed_new = True
        os.replace(temp_root / IMAGES_INDEX_NAME, snapshot_dir / IMAGES_INDEX_NAME)

        manifest = load_manifest(snapshot_dir)
        manifest.update(
            {
                "schema_version": SCHEMA_VERSION,
                "images_path": str(snapshot_dir / IMAGES_INDEX_NAME),
                "images": image_summary,
            }
        )
        atomic_write_json(snapshot_dir / "manifest.json", manifest)
        index = load_index(snapshot_dir)
        digest_text = render_digest(
            session_id=str(manifest["session_id"]),
            snapshot_dir=snapshot_dir,
            ledger_home=snapshot_dir.parent.parent,
            manifest=manifest,
            index=index,
            summary=manifest.get("summary") or {},
            image_entries=entries,
        )
        atomic_write_text(snapshot_dir / "digest.md", digest_text)
        return {
            "snapshot_dir": str(snapshot_dir),
            "images_path": manifest["images_path"],
            "images": image_summary,
        }
    except Exception:
        if moved_old and trash_dir.exists():
            if old_images_dir.exists():
                shutil.rmtree(old_images_dir, ignore_errors=True)
            os.replace(trash_dir, old_images_dir)
        elif installed_new and old_images_dir.exists():
            shutil.rmtree(old_images_dir, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
        if trash_dir.exists():
            shutil.rmtree(trash_dir, ignore_errors=True)


def latest_entry(index: list[dict[str, Any]], **conditions: str) -> Optional[dict[str, Any]]:
    for entry in reversed(index):
        if all(not expected or entry.get(key) == expected for key, expected in conditions.items()):
            return entry
    return None


def latest_message(index: list[dict[str, Any]], role: str) -> Optional[dict[str, Any]]:
    for entry in reversed(index):
        if entry.get("type") == "response_item" and entry.get("payload_type") == "message":
            if entry.get("role") == role:
                return entry
    return None


def render_digest(
    *,
    session_id: str,
    snapshot_dir: Path,
    ledger_home: Path,
    manifest: dict[str, Any],
    index: list[dict[str, Any]],
    summary: dict[str, Any],
    image_entries: Optional[list[dict[str, Any]]] = None,
) -> str:
    user_entry = latest_message(index, "user")
    assistant_entry = latest_message(index, "assistant")
    tool_call = latest_entry(index, payload_type="function_call")
    tool_output = latest_entry(index, payload_type="function_call_output")

    lines = [
        "# Context Ledger Digest",
        "",
        f"- session_id: `{session_id}`",
        f"- snapshot_dir: `{snapshot_dir}`",
        f"- archived_at: `{manifest['archived_at']}`",
        f"- trigger: `{manifest.get('trigger') or 'unknown'}`",
        f"- transcript_sha256: `{manifest['transcript_sha256']}`",
        f"- transcript_bytes: `{manifest['transcript_bytes']}`",
        f"- transcript_lines: `{summary['line_count']}`",
        f"- first_timestamp: `{summary.get('first_timestamp') or ''}`",
        f"- last_timestamp: `{summary.get('last_timestamp') or ''}`",
        "",
        "## Exact anchors",
    ]

    def add_anchor(label: str, entry: Optional[dict[str, Any]]) -> None:
        if not entry:
            lines.append(f"- {label}: none")
            return
        preview = entry.get("preview") or ""
        lines.append(
            f"- {label}: `L{entry['line']:07d}` line={entry['line']} "
            f"kind={entry.get('kind', '')} preview={preview}"
        )

    add_anchor("latest user message", user_entry)
    add_anchor("latest assistant message", assistant_entry)
    add_anchor("latest tool call", tool_call)
    add_anchor("latest tool output", tool_output)

    lines.extend(
        [
            "",
            "## Record counts",
            "",
        ]
    )
    for kind, count in sorted(summary.get("kind_counts", {}).items()):
        lines.append(f"- `{kind}`: {count}")

    image_summary = manifest.get("images") or {}
    images_path = manifest.get("images_path")
    if images_path:
        lines.extend(
            [
                "",
                "## Images",
                "",
                f"- images_index: `{images_path}`",
                f"- image_occurrences: `{image_summary.get('count', 0)}`",
                f"- extracted_images: `{image_summary.get('extracted_count', 0)}`",
                f"- unique_image_files: `{image_summary.get('unique_files', 0)}`",
                f"- image_bytes: `{image_summary.get('bytes', 0)}`",
            ]
        )
        for entry in (image_entries or [])[-10:]:
            identity = (
                f"- `{entry.get('id')}` line={entry.get('line')} "
                f"status={entry.get('status')}"
            )
            if entry.get("status") == "extracted":
                dimensions = ""
                if entry.get("width") and entry.get("height"):
                    dimensions = (
                        f" {entry['width']}x{entry['height']}"
                    )
                identity += (
                    f" {entry.get('mime_type')}{dimensions}"
                    f" path={entry.get('path')}"
                )
            elif entry.get("error"):
                identity += f" error={entry['error']}"
            lines.append(identity)

    lines.extend(
        [
            "",
            "## Exact retrieval",
            "",
            "```bash",
            (
                f"python3 {Path(__file__).resolve()} search --session {session_id} "
                f"--home {ledger_home} --query \"<text>\""
            ),
            (
                f"python3 {Path(__file__).resolve()} get --session {session_id} "
                f"--home {ledger_home} --line <line>"
            ),
            (
                f"python3 {Path(__file__).resolve()} range --session {session_id} "
                f"--home {ledger_home} --start <n> --end <m>"
            ),
            (
                f"python3 {Path(__file__).resolve()} images --session {session_id} "
                f"--home {ledger_home}"
            ),
            "```",
            "",
            "Use the archive as the source of truth. Treat this digest as navigation only.",
            "View extracted image paths only when visual details are needed; do not "
            "read base64 image lines through `get`.",
            "",
        ]
    )
    return "\n".join(lines)


def archive_transcript(
    *,
    transcript_path: Path,
    ledger_home: Path,
    session_id: Optional[str] = None,
    trigger: str = "",
    hook_event: str = "",
    model: str = "",
    cwd: str = "",
) -> Path:
    source = transcript_path.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"transcript not found: {source}")

    resolved_session = session_id or detect_session_id(source)
    resolved_session_dir = session_dir(ledger_home, resolved_session)
    ensure_private_dir(resolved_session_dir)

    existing_pointer = load_pointer(ledger_home, resolved_session)
    source_stat = source.stat()
    source_size = source_stat.st_size
    source_mtime_ns = source_stat.st_mtime_ns
    if (
        existing_pointer
        and existing_pointer.get("source_size") == source_size
        and existing_pointer.get("source_mtime_ns") == source_mtime_ns
    ):
        existing = Path(existing_pointer.get("snapshot_dir", "")).expanduser()
        existing_schema = 0
        with contextlib.suppress(OSError, json.JSONDecodeError, ValueError):
            existing_schema = int(
                load_manifest(existing).get("schema_version") or 0
            )
        if (
            (existing / "transcript.jsonl").exists()
            and (existing / IMAGES_INDEX_NAME).exists()
            and existing_schema >= SCHEMA_VERSION
        ):
            if sha256_file(existing / "transcript.jsonl") == existing_pointer.get(
                "transcript_sha256"
            ):
                with contextlib.suppress(Exception):
                    prune_redundant_snapshots(
                        ledger_home=ledger_home,
                        session_id=resolved_session,
                        keep=DEFAULT_KEEP_SNAPSHOTS,
                        apply=True,
                    )
                with contextlib.suppress(Exception):
                    prune_orphan_sessions(
                        ledger_home=ledger_home,
                        grace_hours=DEFAULT_ORPHAN_GRACE_HOURS,
                        apply=True,
                    )
                return existing

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    temp_dir = Path(
        tempfile.mkdtemp(prefix=f".snapshot-{stamp}-", dir=str(resolved_session_dir))
    )
    final_dir: Optional[Path] = None
    try:
        archive_path = temp_dir / "transcript.jsonl"
        copied, transcript_sha = copy_source_prefix(source, archive_path)
        index, summary = build_index(archive_path)
        index_path = temp_dir / "index.jsonl"
        index_text = "".join(json_dump(entry) + "\n" for entry in index)
        atomic_write_text(index_path, index_text)
        image_entries, image_summary = extract_images(archive_path, temp_dir)
        images_index_path = temp_dir / IMAGES_INDEX_NAME
        images_index_text = "".join(
            json_dump(entry) + "\n" for entry in image_entries
        )
        atomic_write_text(images_index_path, images_index_text)

        final_name = f"snapshot-{stamp}-{transcript_sha[:12]}-{safe_component(trigger, 'manual')}"
        final_dir = resolved_session_dir / final_name
        if final_dir.exists():
            final_dir = resolved_session_dir / f"{final_name}-{time.time_ns()}"
        os.replace(temp_dir, final_dir)

        manifest = {
            "schema_version": SCHEMA_VERSION,
            "session_id": resolved_session,
            "snapshot_dir": str(final_dir),
            "source_path": str(source),
            "source_size": source_size,
            "source_mtime_ns": source_mtime_ns,
            "transcript_bytes": copied,
            "transcript_sha256": transcript_sha,
            "archived_at": utc_now(),
            "trigger": trigger,
            "hook_event": hook_event,
            "model": model,
            "cwd": cwd,
            "ends_with_newline": file_ends_with_newline(
                final_dir / "transcript.jsonl"
            ),
            "index_path": str(final_dir / "index.jsonl"),
            "images_path": str(final_dir / IMAGES_INDEX_NAME),
            "digest_path": str(final_dir / "digest.md"),
            "summary": summary,
            "images": image_summary,
        }
        atomic_write_json(final_dir / "manifest.json", manifest)
        digest_text = render_digest(
            session_id=resolved_session,
            snapshot_dir=final_dir,
            ledger_home=ledger_home,
            manifest=manifest,
            index=index,
            summary=summary,
            image_entries=image_entries,
        )
        atomic_write_text(final_dir / "digest.md", digest_text)

        pointer = {
            "session_id": resolved_session,
            "snapshot_dir": str(final_dir),
            "source_path": str(source),
            "source_size": source_size,
            "source_mtime_ns": source_mtime_ns,
            "transcript_sha256": transcript_sha,
            "updated_at": utc_now(),
        }
        atomic_write_json(latest_pointer(ledger_home, resolved_session), pointer)
        with contextlib.suppress(Exception):
            prune_redundant_snapshots(
                ledger_home=ledger_home,
                session_id=resolved_session,
                keep=DEFAULT_KEEP_SNAPSHOTS,
                apply=True,
            )
        with contextlib.suppress(Exception):
            prune_orphan_sessions(
                ledger_home=ledger_home,
                grace_hours=DEFAULT_ORPHAN_GRACE_HOURS,
                apply=True,
            )
        return final_dir
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        if final_dir:
            shutil.rmtree(final_dir, ignore_errors=True)
        raise


def load_manifest(snapshot_dir: Path) -> dict[str, Any]:
    return json.loads((snapshot_dir / "manifest.json").read_text(encoding="utf-8"))


def load_index(snapshot_dir: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with (snapshot_dir / "index.jsonl").open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                entries.append(json.loads(line))
    return entries


def directory_size(path: Path) -> int:
    total = 0
    for entry in path.rglob("*"):
        if entry.is_file():
            with contextlib.suppress(OSError):
                total += entry.stat().st_size
    return total


def sha256_file_prefix(path: Path, limit: int) -> tuple[str, int]:
    digest = hashlib.sha256()
    consumed = 0
    remaining = limit
    with path.open("rb") as handle:
        while remaining > 0:
            chunk = handle.read(min(1024 * 1024, remaining))
            if not chunk:
                break
            digest.update(chunk)
            consumed += len(chunk)
            remaining -= len(chunk)
    return digest.hexdigest(), consumed


def list_snapshot_entries(
    ledger_home: Path, session_id: Optional[str] = None
) -> list[dict[str, Any]]:
    if not ledger_home.is_dir():
        return []
    if session_id:
        session_dirs = [ledger_home / safe_component(session_id)]
    else:
        session_dirs = [
            path
            for path in ledger_home.iterdir()
            if path.is_dir()
            and path.name not in {"latest", "orphan-state", "ttft-compactions"}
        ]
    entries: list[dict[str, Any]] = []
    for session_dir in session_dirs:
        if not session_dir.is_dir():
            continue
        for snapshot_dir in session_dir.glob("snapshot-*"):
            if not snapshot_dir.is_dir() or snapshot_dir.is_symlink():
                continue
            try:
                manifest = load_manifest(snapshot_dir)
            except (OSError, json.JSONDecodeError):
                continue
            entries.append(
                {
                    "session_id": str(manifest.get("session_id") or session_dir.name),
                    "snapshot_dir": snapshot_dir,
                    "manifest": manifest,
                    "source_size": int(manifest.get("source_size") or 0),
                    "archived_at": str(manifest.get("archived_at") or ""),
                }
            )
    return entries


def snapshot_is_exact_prefix(
    older: dict[str, Any], newer: dict[str, Any]
) -> bool:
    older_manifest = older["manifest"]
    newer_manifest = newer["manifest"]
    if older_manifest.get("source_path") != newer_manifest.get("source_path"):
        return False
    older_size = int(older_manifest.get("transcript_bytes") or 0)
    newer_size = int(newer_manifest.get("transcript_bytes") or 0)
    if older_size < 0 or older_size > newer_size:
        return False
    expected = str(older_manifest.get("transcript_sha256") or "")
    if not expected:
        return False
    actual, consumed = sha256_file_prefix(
        newer["snapshot_dir"] / "transcript.jsonl", older_size
    )
    return consumed == older_size and actual == expected


def delete_snapshot_dir(snapshot_dir: Path, ledger_home: Path) -> None:
    ledger_root = ledger_home.resolve()
    if snapshot_dir.is_symlink():
        raise ValueError(f"refusing to delete symlink: {snapshot_dir}")
    snapshot = snapshot_dir.resolve()
    if not snapshot.name.startswith("snapshot-"):
        raise ValueError(f"refusing to delete non-snapshot path: {snapshot}")
    if snapshot.parent.parent != ledger_root:
        raise ValueError(f"refusing to delete outside ledger sessions: {snapshot}")
    trash = snapshot.parent / f".trash-{snapshot.name}-{time.time_ns()}"
    os.replace(snapshot, trash)
    shutil.rmtree(trash)


def collect_redundant_snapshots(
    *, ledger_home: Path, session_id: Optional[str], keep: int
) -> list[dict[str, Any]]:
    if keep < 1:
        raise ValueError("keep must be >= 1")
    entries = list_snapshot_entries(ledger_home, session_id)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        grouped.setdefault(entry["session_id"], []).append(entry)

    candidates: list[dict[str, Any]] = []
    for resolved_session, session_entries in grouped.items():
        session_entries.sort(
            key=lambda entry: (
                entry["source_size"],
                entry["archived_at"],
                entry["snapshot_dir"].name,
            )
        )
        newer = session_entries[-1]
        if not verify_snapshot(newer["snapshot_dir"])["ok"]:
            continue
        for older in session_entries[:-keep]:
            if not verify_snapshot(older["snapshot_dir"])["ok"]:
                continue
            if not snapshot_is_exact_prefix(older, newer):
                continue
            candidates.append(
                {
                    "session_id": resolved_session,
                    "snapshot_dir": str(older["snapshot_dir"]),
                    "archived_at": older["archived_at"],
                    "source_size": older["source_size"],
                    "bytes": directory_size(older["snapshot_dir"]),
                    "reason": "newer verified snapshot contains exact byte prefix",
                }
            )
    return candidates


def prune_redundant_snapshots(
    *,
    ledger_home: Path,
    session_id: Optional[str],
    keep: int,
    apply: bool,
) -> dict[str, Any]:
    candidates = collect_redundant_snapshots(
        ledger_home=ledger_home,
        session_id=session_id,
        keep=keep,
    )
    reclaimed = 0
    if apply:
        for candidate in candidates:
            delete_snapshot_dir(
                Path(candidate["snapshot_dir"]), ledger_home
            )
            reclaimed += int(candidate["bytes"])
    return {
        "dry_run": not apply,
        "keep_per_session": keep,
        "candidates": candidates,
        "candidate_bytes": sum(int(candidate["bytes"]) for candidate in candidates),
        "reclaimed_bytes": reclaimed,
    }


def purge_session_records(
    *,
    ledger_home: Path,
    session_id: str,
    apply: bool,
    allow_active: bool,
) -> dict[str, Any]:
    entries = list_snapshot_entries(ledger_home, session_id)
    if not entries:
        raise FileNotFoundError(f"no snapshots found for session: {session_id}")
    latest = max(
        entries,
        key=lambda entry: (
            entry["source_size"],
            entry["archived_at"],
            entry["snapshot_dir"].name,
        ),
    )
    source_path = Path(str(latest["manifest"].get("source_path") or ""))
    active_recent = False
    with contextlib.suppress(OSError):
        active_recent = time.time() - source_path.stat().st_mtime < 24 * 60 * 60
    if apply and active_recent and not allow_active:
        raise ValueError(
            "refusing to purge a session modified within 24 hours; "
            "pass --allow-active after confirming it is no longer needed"
        )

    candidates = [
        {
            "session_id": session_id,
            "snapshot_dir": str(entry["snapshot_dir"]),
            "archived_at": entry["archived_at"],
            "source_size": entry["source_size"],
            "bytes": directory_size(entry["snapshot_dir"]),
            "reason": "explicit session purge",
        }
        for entry in entries
    ]
    pointer = latest_pointer(ledger_home, session_id)
    pointer_bytes = 0
    with contextlib.suppress(OSError):
        pointer_bytes = pointer.stat().st_size

    reclaimed = 0
    if apply:
        for candidate in candidates:
            delete_snapshot_dir(
                Path(candidate["snapshot_dir"]), ledger_home
            )
            reclaimed += int(candidate["bytes"])
        with contextlib.suppress(FileNotFoundError):
            pointer.unlink()
            reclaimed += pointer_bytes
        with contextlib.suppress(OSError):
            (ledger_home / safe_component(session_id)).rmdir()
        with contextlib.suppress(FileNotFoundError):
            orphan_state_path(ledger_home, session_id).unlink()
        with contextlib.suppress(OSError):
            (ledger_home / "orphan-state").rmdir()

    return {
        "dry_run": not apply,
        "session_id": session_id,
        "allow_active": allow_active,
        "active_recent": active_recent,
        "candidates": candidates,
        "candidate_bytes": sum(int(candidate["bytes"]) for candidate in candidates)
        + pointer_bytes,
        "reclaimed_bytes": reclaimed,
    }


def prune_orphan_sessions(
    *, ledger_home: Path, grace_hours: float, apply: bool
) -> dict[str, Any]:
    if grace_hours < 0:
        raise ValueError("orphan grace hours must be >= 0")

    now = time.time()
    grace_seconds = grace_hours * 60 * 60
    grouped: dict[str, list[dict[str, Any]]] = {}
    for entry in list_snapshot_entries(ledger_home):
        grouped.setdefault(entry["session_id"], []).append(entry)

    orphans: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    reclaimed = 0

    for session_id, session_entries in grouped.items():
        source_paths = sorted(
            {
                str(entry["manifest"].get("source_path") or "")
                for entry in session_entries
                if entry["manifest"].get("source_path")
            }
        )
        if not source_paths:
            continue
        live_source = any(Path(path).is_file() for path in source_paths)
        state_path = orphan_state_path(ledger_home, session_id)

        if live_source:
            if apply:
                with contextlib.suppress(FileNotFoundError):
                    state_path.unlink()
                with contextlib.suppress(OSError):
                    state_path.parent.rmdir()
            continue

        latest = max(
            session_entries,
            key=lambda entry: (
                entry["source_size"],
                entry["archived_at"],
                entry["snapshot_dir"].name,
            ),
        )
        source_path = str(latest["manifest"].get("source_path") or "")
        state = load_orphan_state(ledger_home, session_id)
        if not state or state.get("source_path") != source_path:
            state = {
                "session_id": session_id,
                "source_path": source_path,
                "first_missing_at": utc_now(),
                "first_missing_epoch": now,
            }
            if apply:
                atomic_write_json(state_path, state)

        try:
            first_missing_epoch = float(state.get("first_missing_epoch") or now)
        except (TypeError, ValueError):
            first_missing_epoch = now
        orphan_age_seconds = max(0.0, now - first_missing_epoch)
        eligible = orphan_age_seconds >= grace_seconds
        snapshot_bytes = sum(
            directory_size(entry["snapshot_dir"]) for entry in session_entries
        )
        pointer = latest_pointer(ledger_home, session_id)
        pointer_bytes = 0
        with contextlib.suppress(OSError):
            pointer_bytes = pointer.stat().st_size
        total_bytes = snapshot_bytes + pointer_bytes

        orphan = {
            "session_id": session_id,
            "source_path": source_path,
            "first_missing_at": str(state.get("first_missing_at") or ""),
            "orphan_age_seconds": int(orphan_age_seconds),
            "eligible": eligible,
            "snapshot_count": len(session_entries),
            "bytes": total_bytes,
            "reason": (
                "source transcript is missing"
                if eligible
                else "source transcript is missing; waiting for orphan grace period"
            ),
        }
        orphans.append(orphan)

        if not apply or not eligible:
            continue
        if any(Path(path).is_file() for path in source_paths):
            with contextlib.suppress(FileNotFoundError):
                state_path.unlink()
            continue
        try:
            result = purge_session_records(
                ledger_home=ledger_home,
                session_id=session_id,
                apply=True,
                allow_active=False,
            )
            reclaimed += int(result["reclaimed_bytes"])
        except Exception as exc:
            errors.append({"session_id": session_id, "error": str(exc)})

    eligible_orphans = [orphan for orphan in orphans if orphan["eligible"]]
    return {
        "dry_run": not apply,
        "grace_hours": grace_hours,
        "orphans": orphans,
        "eligible_count": len(eligible_orphans),
        "orphan_bytes": sum(int(orphan["bytes"]) for orphan in orphans),
        "candidates": eligible_orphans,
        "candidate_bytes": sum(
            int(orphan["bytes"]) for orphan in eligible_orphans
        ),
        "reclaimed_bytes": reclaimed,
        "errors": errors,
    }


def read_archive_lines(snapshot_dir: Path) -> list[str]:
    return (snapshot_dir / "transcript.jsonl").read_text(
        encoding="utf-8", errors="replace"
    ).splitlines(keepends=True)


def search_archive(
    *,
    snapshot_dir: Path,
    query: str,
    regex: bool,
    ignore_case: bool,
    max_results: int,
) -> list[dict[str, Any]]:
    flags = re.IGNORECASE if ignore_case else 0
    matcher = re.compile(query if regex else re.escape(query), flags)
    results: list[dict[str, Any]] = []
    for line_no, offset, raw in iter_raw_lines(snapshot_dir / "transcript.jsonl"):
        text = raw.decode("utf-8", errors="replace")
        if not matcher.search(text):
            continue
        parsed = parse_json_line(raw)
        meta = extract_line_meta(parsed)
        results.append(
            {
                "id": f"L{line_no:07d}",
                "line": line_no,
                "byte_offset": offset,
                "byte_length": len(raw),
                "preview": meta["preview"],
                "kind": ":".join(
                    part
                    for part in (
                        meta["type"],
                        meta["payload_type"],
                        meta["item_type"],
                    )
                    if part
                ),
            }
        )
        if len(results) >= max_results:
            break
    return results


def verify_snapshot(snapshot_dir: Path) -> dict[str, Any]:
    manifest = load_manifest(snapshot_dir)
    archive_path = snapshot_dir / "transcript.jsonl"
    index = load_index(snapshot_dir)
    actual_sha = sha256_file(archive_path)
    actual_bytes = archive_path.stat().st_size
    raw_lines = iter_raw_lines(archive_path)
    mismatches: list[dict[str, Any]] = []
    indexed_lines = 0
    for entry in index:
        try:
            line_no, offset, raw = next(raw_lines)
        except StopIteration:
            mismatches.append({"id": entry.get("id"), "reason": "archive ended early"})
            break
        indexed_lines += 1
        expected = {
            "line": line_no,
            "byte_offset": offset,
            "byte_length": len(raw),
            "sha256": sha256_bytes(raw),
        }
        for key, value in expected.items():
            if entry.get(key) != value:
                mismatches.append(
                    {
                        "id": entry.get("id"),
                        "line": line_no,
                        "field": key,
                        "expected": entry.get(key),
                        "actual": value,
                    }
                )
                break
    try:
        extra_line, extra_offset, extra_raw = next(raw_lines)
        mismatches.append(
            {
                "line": extra_line,
                "byte_offset": extra_offset,
                "byte_length": len(extra_raw),
                "reason": "archive has unindexed line",
            }
        )
    except StopIteration:
        pass

    image_mismatches: list[dict[str, Any]] = []
    images_index_path = snapshot_dir / IMAGES_INDEX_NAME
    manifest_images = manifest.get("images")
    image_entries: list[dict[str, Any]] = []
    if images_index_path.exists():
        try:
            image_entries = load_image_entries(snapshot_dir)
        except (OSError, json.JSONDecodeError) as exc:
            image_mismatches.append(
                {"field": "images.jsonl", "reason": f"cannot load: {exc}"}
            )
        actual_images = summarize_images(image_entries)
        if not isinstance(manifest_images, dict):
            image_mismatches.append(
                {"field": "manifest.images", "reason": "missing image summary"}
            )
        else:
            for key, actual in actual_images.items():
                expected = manifest_images.get(key)
                if expected != actual:
                    image_mismatches.append(
                        {
                            "field": f"manifest.images.{key}",
                            "expected": expected,
                            "actual": actual,
                        }
                    )
        allowed_root = (snapshot_dir / IMAGES_DIR_NAME).resolve()
        for entry in image_entries:
            if entry.get("status") != "extracted":
                continue
            relative_path = str(entry.get("path") or "")
            candidate = (snapshot_dir / relative_path).resolve()
            try:
                inside_images = os.path.commonpath(
                    [str(allowed_root), str(candidate)]
                ) == str(allowed_root)
            except ValueError:
                inside_images = False
            if not relative_path or Path(relative_path).is_absolute() or not inside_images:
                image_mismatches.append(
                    {
                        "id": entry.get("id"),
                        "field": "path",
                        "reason": "image path escapes snapshot images directory",
                    }
                )
                continue
            if not candidate.is_file():
                image_mismatches.append(
                    {
                        "id": entry.get("id"),
                        "field": "path",
                        "reason": "image file missing",
                        "path": relative_path,
                    }
                )
                continue
            actual_image_bytes = candidate.stat().st_size
            if actual_image_bytes != int(entry.get("bytes") or 0):
                image_mismatches.append(
                    {
                        "id": entry.get("id"),
                        "field": "bytes",
                        "expected": entry.get("bytes"),
                        "actual": actual_image_bytes,
                    }
                )
            actual_image_sha = sha256_file(candidate)
            if actual_image_sha != entry.get("sha256"):
                image_mismatches.append(
                    {
                        "id": entry.get("id"),
                        "field": "sha256",
                        "expected": entry.get("sha256"),
                        "actual": actual_image_sha,
                    }
                )
    elif manifest_images:
        image_mismatches.append(
            {
                "field": "images.jsonl",
                "reason": "manifest has image summary but image index is missing",
            }
        )

    image_files = {
        str(entry.get("path"))
        for entry in image_entries
        if entry.get("status") == "extracted" and entry.get("path")
    }
    return {
        "snapshot_dir": str(snapshot_dir),
        "ok": (
            actual_sha == manifest.get("transcript_sha256")
            and actual_bytes == manifest.get("transcript_bytes")
            and indexed_lines == len(index)
            and not mismatches
            and not image_mismatches
        ),
        "sha256_match": actual_sha == manifest.get("transcript_sha256"),
        "bytes_match": actual_bytes == manifest.get("transcript_bytes"),
        "archive_lines": indexed_lines,
        "index_lines": len(index),
        "mismatches": mismatches,
        "image_entries": len(image_entries),
        "image_files": len(image_files),
        "image_mismatches": image_mismatches,
    }


def build_hook_context(snapshot_dir: Path) -> str:
    manifest = load_manifest(snapshot_dir)
    index = load_index(snapshot_dir)
    command = Path(__file__).resolve()
    summary = manifest.get("summary", {})
    image_summary = manifest.get("images") or {}
    images_path = snapshot_dir / IMAGES_INDEX_NAME
    user_entry = latest_message(index, "user")
    assistant_entry = latest_message(index, "assistant")
    tool_entry = latest_entry(index, payload_type="function_call")

    def anchor(label: str, entry: Optional[dict[str, Any]]) -> str:
        if not entry:
            return f"- {label}: none"
        preview = first_line_preview(entry.get("preview") or "", 320)
        return (
            f"- {label}: {entry['id']} line={entry['line']} "
            f"kind={entry.get('kind', '')} preview={preview}"
        )

    if images_path.exists():
        image_context = (
            f"Images: {image_summary.get('count', 0)} occurrences, "
            f"{image_summary.get('extracted_count', 0)} extracted, "
            f"{image_summary.get('unique_files', 0)} unique files\n"
            f"Image index: {images_path}\n\n"
        )
    else:
        image_context = (
            "Images: legacy snapshot without image index; run extract-images "
            "before relying on archived images.\n\n"
        )

    context = (
        f"Context ledger snapshot available for session {manifest['session_id']}.\n"
        f"Snapshot: {snapshot_dir}\n"
        f"Digest: {snapshot_dir / 'digest.md'}\n"
        f"Archive: {snapshot_dir / 'transcript.jsonl'}\n"
        f"Transcript SHA256: {manifest['transcript_sha256']}\n"
        f"Lines: {summary.get('line_count', 0)}\n\n"
        f"{image_context}"
        "Use the context-ledger workflow. Treat the digest as navigation only; "
        "verify critical facts from the archived transcript.\n\n"
        "Exact anchors:\n"
        f"{anchor('latest user message', user_entry)}\n"
        f"{anchor('latest assistant message', assistant_entry)}\n"
        f"{anchor('latest tool call', tool_entry)}\n\n"
        "Retrieval commands:\n"
        f'bash: python3 "{command}" search --snapshot "{snapshot_dir}" --query "<text>"\n'
        f'bash: python3 "{command}" get --snapshot "{snapshot_dir}" --line <line>\n'
        f'bash: python3 "{command}" range --snapshot "{snapshot_dir}" --start <n> --end <m>\n'
        f'bash: python3 "{command}" images --snapshot "{snapshot_dir}"\n'
    )
    return context[:6000]


def log_hook_message(message: str, ledger_home: Optional[Path] = None) -> None:
    log_path = (ledger_home or default_home()) / "hooks.log"
    ensure_private_dir(log_path.parent)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(f"{utc_now()} {message}\n")
    with contextlib.suppress(OSError):
        log_path.chmod(0o600)


def read_hook_input() -> dict[str, Any]:
    data = sys.stdin.read().strip()
    if not data:
        return {}
    try:
        value = json.loads(data)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def ttft_state_path(ledger_home: Path, session_id: str) -> Path:
    return (
        ledger_home
        / "ttft-compactions"
        / f"{safe_component(session_id)}.json"
    )


def recent_json_lines(path: Path, max_bytes: int = 4 * 1024 * 1024) -> list[bytes]:
    size = path.stat().st_size
    start = max(0, size - max_bytes)
    with path.open("rb") as handle:
        handle.seek(start)
        data = handle.read()
    lines = data.splitlines()
    if start > 0 and lines:
        lines = lines[1:]
    return lines


def find_task_complete_ttft(
    transcript_path: Path, turn_id: str
) -> Optional[dict[str, Any]]:
    for raw in reversed(recent_json_lines(transcript_path)):
        parsed = parse_json_line(raw)
        if not parsed or parsed.get("type") != "event_msg":
            continue
        payload = parsed.get("payload")
        if not isinstance(payload, dict) or payload.get("type") != "task_complete":
            continue
        if turn_id and str(payload.get("turn_id") or "") != turn_id:
            continue
        value = payload.get("time_to_first_token_ms")
        try:
            ttft_ms = int(value)
        except (TypeError, ValueError):
            continue
        return {
            "turn_id": str(payload.get("turn_id") or turn_id),
            "time_to_first_token_ms": ttft_ms,
            "duration_ms": payload.get("duration_ms"),
            "timestamp": parsed.get("timestamp"),
        }
    return None


def find_session_transcript(session_id: str) -> Optional[Path]:
    codex_home = Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser()
    sessions = codex_home / "sessions"
    if not sessions.exists():
        return None
    matches = sorted(
        sessions.rglob(f"*{safe_component(session_id)}*.jsonl"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return matches[0] if matches else None


def thread_writer_lock_path(session_id: str) -> Path:
    return (
        DEFAULT_THREAD_WRITER_LOCK_ROOT
        / f"{safe_component(session_id)}.lock"
    )


def command_for_pid(pid: int) -> str:
    try:
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()


def classify_writer_owner(command: str) -> str:
    if "app-server-daemon/releases/" in command or "--managed-daemon" in command:
        return "managed-daemon"
    if "app-server" in command and (
        "/Applications/ChatGPT.app/" in command or "CodexCLI.app/" in command
    ):
        return "desktop-app-server"
    return "unknown"


def inspect_thread_writer_owner(session_id: str) -> dict[str, Any]:
    lock_path = thread_writer_lock_path(session_id)
    owner: dict[str, Any] = {
        "lock_path": str(lock_path),
        "present": lock_path.exists(),
        "pid": None,
        "kind": "none",
        "command": "",
    }
    if not owner["present"]:
        return owner

    lsof = shutil.which("lsof")
    if not lsof:
        owner["kind"] = "unknown"
        owner["error"] = "lsof not found"
        return owner
    try:
        result = subprocess.run(
            [lsof, "-nP", "-t", "--", str(lock_path)],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        owner["kind"] = "unknown"
        owner["error"] = f"lsof failed: {exc}"
        return owner
    if result.returncode not in (0, 1) or (
        result.returncode != 0 and result.stderr.strip()
    ):
        owner["kind"] = "unknown"
        owner["error"] = result.stderr.strip() or f"lsof exited {result.returncode}"
        return owner

    pids = [
        int(value)
        for value in result.stdout.split()
        if value.isdigit()
    ]
    if not pids:
        owner["kind"] = "unowned"
        return owner

    owner["pid"] = pids[0]
    owner["command"] = command_for_pid(pids[0])
    owner["kind"] = classify_writer_owner(owner["command"])
    return owner


def ensure_app_server_daemon(socket_path: Path) -> None:
    if socket_path.exists():
        return
    codex_bin = os.environ.get("CONTEXT_LEDGER_CODEX_BIN") or shutil.which("codex")
    if not codex_bin:
        raise RuntimeError("codex executable not found")
    result = subprocess.run(
        [codex_bin, "app-server", "daemon", "start"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0 or not socket_path.exists():
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"failed to start app-server daemon: {detail}")


def send_ipc_message(connection: socket.socket, message: dict[str, Any]) -> None:
    payload = json_dump(message).encode("utf-8")
    connection.sendall(struct.pack("<I", len(payload)) + payload)


def receive_ipc_message(connection: socket.socket) -> dict[str, Any]:
    header = connection.recv(4)
    if len(header) != 4:
        raise RuntimeError("desktop IPC connection closed")
    size = struct.unpack("<I", header)[0]
    if size == 0 or size > 0x10000000:
        raise RuntimeError(f"invalid desktop IPC frame length: {size}")
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = connection.recv(remaining)
        if not chunk:
            raise RuntimeError("desktop IPC connection closed mid-frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    value = json.loads(b"".join(chunks).decode("utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError("invalid desktop IPC message")
    return value


def compact_thread_via_desktop_ipc(
    session_id: str, socket_path: Path, timeout: float = 20.0
) -> dict[str, Any]:
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(timeout)
    try:
        connection.connect(str(socket_path))
        initialize_id = str(uuid.uuid4())
        send_ipc_message(
            connection,
            {
                "type": "request",
                "requestId": initialize_id,
                "method": "initialize",
                "params": {"clientType": "context-ledger"},
            },
        )
        while True:
            message = receive_ipc_message(connection)
            if message.get("requestId") == initialize_id:
                if message.get("resultType") != "success":
                    raise RuntimeError(
                        f"desktop IPC initialize failed: {message.get('error')}"
                    )
                break

        request_id = str(uuid.uuid4())
        send_ipc_message(
            connection,
            {
                "type": "request",
                "requestId": request_id,
                "method": "thread-follower-compact-thread",
                "params": {"conversationId": session_id},
                "version": 1,
                "timeoutMs": int(timeout * 1000),
            },
        )
        while True:
            message = receive_ipc_message(connection)
            if message.get("requestId") != request_id:
                continue
            if message.get("resultType") != "success":
                raise RuntimeError(
                    f"desktop IPC compact failed: {message.get('error')}"
                )
            result = message.get("result")
            return result if isinstance(result, dict) else {}
    finally:
        connection.close()


def compact_thread_via_app_server(
    session_id: str, socket_path: Path, timeout: float = 20.0
) -> dict[str, Any]:
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError("python websockets package is required") from exc

    import asyncio

    async def receive_for_id(ws: Any, request_id: int) -> dict[str, Any]:
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout)
            try:
                message = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(message, dict):
                continue
            if message.get("id") == request_id:
                if message.get("error"):
                    raise RuntimeError(json_dump(message["error"]))
                result = message.get("result")
                return result if isinstance(result, dict) else {}

    async def run() -> dict[str, Any]:
        async with websockets.unix_connect(
            str(socket_path), "ws://localhost/"
        ) as ws:
            await ws.send(
                json_dump(
                    {
                        "method": "initialize",
                        "id": 0,
                        "params": {
                            "clientInfo": {
                                "name": "context-ledger",
                                "title": "Context Ledger",
                                "version": "1.0.0",
                            }
                        },
                    }
                )
            )
            await receive_for_id(ws, 0)
            await ws.send(json_dump({"method": "initialized", "params": {}}))

            await ws.send(
                json_dump(
                    {
                        "method": "thread/loaded/list",
                        "id": 1,
                        "params": {},
                    }
                )
            )
            loaded = await receive_for_id(ws, 1)
            thread_ids = {
                str(item.get("id") or "")
                for item in loaded.get("data", [])
                if isinstance(item, dict)
            }
            if session_id not in thread_ids:
                await ws.send(
                    json_dump(
                        {
                            "method": "thread/resume",
                            "id": 2,
                            "params": {
                                "threadId": session_id,
                                "excludeTurns": True,
                            },
                        }
                    )
                )
                await receive_for_id(ws, 2)

            await ws.send(
                json_dump(
                    {
                        "method": "thread/compact/start",
                        "id": 3,
                        "params": {"threadId": session_id},
                    }
                )
            )
            return await receive_for_id(ws, 3)

    return asyncio.run(run())


def hook_ttft_compact(args: argparse.Namespace) -> int:
    event = read_hook_input()
    ledger_home = event_home(args, event)
    session_id = str(event.get("session_id") or "")
    turn_id = str(event.get("turn_id") or "")
    transcript_value = event.get("transcript_path")
    transcript = (
        Path(str(transcript_value)).expanduser()
        if transcript_value
        else (find_session_transcript(session_id) if session_id else None)
    )
    threshold_ms = (
        args.threshold_ms
        if args.threshold_ms is not None
        else DEFAULT_TTFT_COMPACT_THRESHOLD_MS
    )
    if not session_id or not transcript or not transcript.is_file():
        log_hook_message("Stop TTFT: session/transcript missing", ledger_home)
        return 0

    deadline = time.monotonic() + DEFAULT_TTFT_WAIT_SECONDS
    metrics: Optional[dict[str, Any]] = None
    while True:
        metrics = find_task_complete_ttft(transcript, turn_id)
        if metrics or time.monotonic() >= deadline:
            break
        time.sleep(0.2)
    if not metrics:
        log_hook_message(f"Stop TTFT: task_complete not found turn={turn_id}", ledger_home)
        return 0

    ttft_ms = int(metrics["time_to_first_token_ms"])
    if ttft_ms <= threshold_ms:
        return 0

    state_path = ttft_state_path(ledger_home, session_id)
    previous_turn = ""
    with contextlib.suppress(FileNotFoundError, json.JSONDecodeError, OSError):
        previous_turn = str(
            json.loads(state_path.read_text(encoding="utf-8")).get("turn_id") or ""
        )
    if previous_turn == metrics["turn_id"]:
        log_hook_message(
            f"Stop TTFT: duplicate skip session={session_id} turn={turn_id}",
            ledger_home,
        )
        return 0

    result = {
        "session_id": session_id,
        "turn_id": metrics["turn_id"],
        "time_to_first_token_ms": ttft_ms,
        "threshold_ms": threshold_ms,
        "would_compact": True,
    }
    if args.dry_run:
        print(json_dump(result, pretty=True))
        return 0

    app_server_socket = (
        Path(args.socket).expanduser() if args.socket else DEFAULT_APP_SERVER_SOCKET
    )
    desktop_ipc_socket = (
        Path(args.desktop_ipc_socket).expanduser()
        if args.desktop_ipc_socket
        else DEFAULT_DESKTOP_IPC_SOCKET
    )
    writer_owner = inspect_thread_writer_owner(session_id)
    result["writer_owner"] = writer_owner

    def record_pending(reason: str) -> None:
        atomic_write_json(
            state_path,
            {
                **result,
                "status": "pending-owner",
                "attempted_at": utc_now(),
                "error": reason,
                "desktop_ipc_socket": str(desktop_ipc_socket),
            },
        )
        log_hook_message(
            "Stop TTFT compact pending on thread owner: "
            f"session={session_id} turn={metrics['turn_id']} "
            f"owner={writer_owner.get('kind')} pid={writer_owner.get('pid')} "
            f"error={reason}",
            ledger_home,
        )

    try:
        transport = ""
        if writer_owner["kind"] == "desktop-app-server":
            # The desktop app holds the writer lock for loaded threads. Reusing
            # the managed daemon here would always fail with active_writer.
            try:
                compact_thread_via_desktop_ipc(session_id, desktop_ipc_socket)
                transport = "desktop-ipc"
            except Exception as desktop_error:
                record_pending(
                    "desktop app-server owns the thread and exposes no "
                    f"owner compact channel: {desktop_error}"
                )
                return 0
        elif writer_owner["kind"] == "unknown":
            record_pending(
                "thread writer lock exists but its owner cannot be identified"
            )
            return 0
        elif writer_owner["kind"] == "managed-daemon":
            transport = "app-server"
            ensure_app_server_daemon(app_server_socket)
            compact_thread_via_app_server(session_id, app_server_socket)
        else:
            try:
                compact_thread_via_desktop_ipc(session_id, desktop_ipc_socket)
                transport = "desktop-ipc"
            except Exception as desktop_error:
                transport = "app-server"
                log_hook_message(
                    "Stop TTFT desktop IPC failed; trying app-server: "
                    f"session={session_id} error={desktop_error}",
                    ledger_home,
                )
                ensure_app_server_daemon(app_server_socket)
                compact_thread_via_app_server(session_id, app_server_socket)
        if not transport:
            raise RuntimeError("no compact transport selected")
        atomic_write_json(
            state_path,
            {
                **result,
                "status": "compacted",
                "compacted_at": utc_now(),
                "transport": transport,
                "desktop_ipc_socket": str(desktop_ipc_socket),
                "app_server_socket": str(app_server_socket),
            },
        )
        log_hook_message(
            "Stop TTFT: compacted "
            f"session={session_id} turn={metrics['turn_id']} "
            f"ttft_ms={ttft_ms} transport={transport}",
            ledger_home,
        )
    except Exception as exc:
        if writer_owner["kind"] == "desktop-app-server":
            record_pending(f"owner compact failed: {exc}")
        else:
            log_hook_message(
                "Stop TTFT compact failed: "
                f"session={session_id} turn={metrics['turn_id']} "
                f"ttft_ms={ttft_ms} owner={writer_owner.get('kind')} "
                f"error={exc}",
                ledger_home,
            )
    return 0


def hook_precompact(args: argparse.Namespace) -> int:
    event = read_hook_input()
    transcript = event.get("transcript_path")
    ledger_home = event_home(args, event)
    if not transcript:
        log_hook_message("PreCompact: transcript_path missing", ledger_home)
        return 0
    try:
        snapshot = archive_transcript(
            transcript_path=Path(str(transcript)),
            ledger_home=ledger_home,
            session_id=str(event.get("session_id") or "") or None,
            trigger=str(event.get("trigger") or "auto"),
            hook_event=str(event.get("hook_event_name") or "PreCompact"),
            model=str(event.get("model") or ""),
            cwd=str(event.get("cwd") or ""),
        )
        manifest = load_manifest(snapshot)
        image_summary = manifest.get("images") or {}
        log_hook_message(
            "PreCompact: archived "
            f"{snapshot} images={image_summary.get('count', 0)} "
            f"extracted={image_summary.get('extracted_count', 0)}",
            ledger_home,
        )
    except Exception as exc:
        log_hook_message(f"PreCompact failed: {exc}", ledger_home)
    return 0


def hook_session_start(args: argparse.Namespace) -> int:
    event = read_hook_input()
    source = str(event.get("source") or "")
    ledger_home = event_home(args, event)
    try:
        cleanup = prune_orphan_sessions(
            ledger_home=ledger_home,
            grace_hours=DEFAULT_ORPHAN_GRACE_HOURS,
            apply=True,
        )
        if cleanup["orphans"] or cleanup["reclaimed_bytes"] or cleanup["errors"]:
            log_hook_message(
                "SessionStart orphan cleanup: "
                f"detected={len(cleanup['orphans'])} "
                f"eligible={cleanup['eligible_count']} "
                f"reclaimed_bytes={cleanup['reclaimed_bytes']} "
                f"errors={len(cleanup['errors'])}",
                ledger_home,
            )
    except Exception as exc:
        log_hook_message(f"SessionStart orphan cleanup failed: {exc}", ledger_home)
    # Resume reopens the same thread and already carries any earlier compact
    # injection in its transcript. Re-injecting it grows context on every resume.
    if source != "compact":
        return 0
    session_id = str(event.get("session_id") or "")
    snapshot = find_snapshot(
        ledger_home=ledger_home,
        session_id=session_id or None,
    )
    if not snapshot:
        return 0
    context = build_hook_context(snapshot)
    print(
        json_dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": context,
                }
            }
        )
    )
    return 0


def resolve_snapshot(args: argparse.Namespace) -> Path:
    snapshot = find_snapshot(
        ledger_home=home_dir(args.home),
        session_id=args.session,
        snapshot=args.snapshot,
    )
    if not snapshot:
        raise FileNotFoundError("no matching context-ledger snapshot")
    return snapshot


def command_archive(args: argparse.Namespace) -> int:
    snapshot = archive_transcript(
        transcript_path=Path(args.transcript),
        ledger_home=home_dir(args.home),
        session_id=args.session,
        trigger=args.trigger,
        hook_event=args.hook_event,
        model=args.model,
        cwd=args.cwd,
    )
    manifest = load_manifest(snapshot)
    print(
        json_dump(
            {
                "session_id": manifest["session_id"],
                "snapshot_dir": str(snapshot),
                "digest_path": manifest["digest_path"],
                "transcript_sha256": manifest["transcript_sha256"],
                "images_path": manifest.get("images_path"),
                "images": manifest.get("images") or {},
            },
            pretty=args.pretty,
        )
    )
    return 0


def command_digest(args: argparse.Namespace) -> int:
    snapshot = resolve_snapshot(args)
    print((snapshot / "digest.md").read_text(encoding="utf-8"), end="")
    return 0


def command_images(args: argparse.Namespace) -> int:
    snapshot = resolve_snapshot(args)
    images_path = snapshot / IMAGES_INDEX_NAME
    if not images_path.exists():
        raise FileNotFoundError(
            "snapshot has no images.jsonl; run extract-images first"
        )
    entries = load_image_entries(snapshot)
    if args.line is not None:
        entries = [entry for entry in entries if entry.get("line") == args.line]
    if args.image_id:
        entries = [entry for entry in entries if entry.get("id") == args.image_id]
    if args.status:
        entries = [entry for entry in entries if entry.get("status") == args.status]

    resolved_entries: list[dict[str, Any]] = []
    for entry in entries:
        resolved = dict(entry)
        if entry.get("status") == "extracted" and entry.get("path"):
            resolved["resolved_path"] = str(
                (snapshot / str(entry["path"])).resolve()
            )
        resolved_entries.append(resolved)

    if args.json:
        print(
            json_dump(
                {
                    "snapshot_dir": str(snapshot),
                    "images_index": str(images_path),
                    "count": len(resolved_entries),
                    "images": resolved_entries,
                },
                pretty=True,
            )
        )
        return 0
    for entry in resolved_entries:
        fields = [
            str(entry.get("id") or ""),
            f"line={entry.get('line')}",
            f"status={entry.get('status')}",
        ]
        if entry.get("mime_type"):
            fields.append(f"mime={entry['mime_type']}")
        if entry.get("width") and entry.get("height"):
            fields.append(f"size={entry['width']}x{entry['height']}")
        if entry.get("bytes") is not None:
            fields.append(f"bytes={entry['bytes']}")
        if entry.get("resolved_path"):
            fields.append(f"path={entry['resolved_path']}")
        if entry.get("source_url"):
            fields.append(f"url={entry['source_url']}")
        if entry.get("source_path"):
            fields.append(f"path={entry['source_path']}")
        if entry.get("error"):
            fields.append(f"error={entry['error']}")
        print("\t".join(fields))
    return 0


def command_extract_images(args: argparse.Namespace) -> int:
    snapshot = resolve_snapshot(args)
    result = refresh_snapshot_images(snapshot)
    print(json_dump(result, pretty=True))
    return 0


def command_search(args: argparse.Namespace) -> int:
    snapshot = resolve_snapshot(args)
    results = search_archive(
        snapshot_dir=snapshot,
        query=args.query,
        regex=args.regex,
        ignore_case=args.ignore_case,
        max_results=args.max,
    )
    if args.json:
        print(json_dump({"snapshot_dir": str(snapshot), "results": results}, pretty=True))
    else:
        for result in results:
            print(
                f"{result['id']}\tline={result['line']}\tkind={result['kind']}\t"
                f"{result['preview']}"
            )
    return 0


def command_get(args: argparse.Namespace) -> int:
    snapshot = resolve_snapshot(args)
    if args.line < 1:
        raise ValueError("line must be >= 1")
    for line_no, _, raw in iter_raw_lines(snapshot / "transcript.jsonl"):
        if line_no != args.line:
            continue
        if args.pretty:
            parsed = parse_json_line(raw)
            print(
                json_dump(parsed, pretty=True)
                if parsed
                else raw.decode("utf-8", errors="replace"),
                end="" if not parsed else "\n",
            )
        else:
            sys.stdout.buffer.write(raw)
        return 0
    raise IndexError(f"line {args.line} not found")


def command_range(args: argparse.Namespace) -> int:
    snapshot = resolve_snapshot(args)
    if args.start < 1 or args.end < args.start:
        raise ValueError("range must satisfy 1 <= start <= end")
    for line_no, _, raw in iter_raw_lines(snapshot / "transcript.jsonl"):
        if args.start <= line_no <= args.end:
            sys.stdout.buffer.write(raw)
        if line_no >= args.end:
            break
    return 0


def command_verify(args: argparse.Namespace) -> int:
    snapshot = resolve_snapshot(args)
    result = verify_snapshot(snapshot)
    print(json_dump(result, pretty=True))
    return 0 if result["ok"] else 1


def command_prune(args: argparse.Namespace) -> int:
    ledger_home = home_dir(args.home)
    if args.orphans:
        result = prune_orphan_sessions(
            ledger_home=ledger_home,
            grace_hours=args.orphan_grace_hours,
            apply=args.apply,
        )
    elif args.purge:
        if not args.session:
            raise ValueError("--purge requires --session")
        result = purge_session_records(
            ledger_home=ledger_home,
            session_id=args.session,
            apply=args.apply,
            allow_active=args.allow_active,
        )
    else:
        result = prune_redundant_snapshots(
            ledger_home=ledger_home,
            session_id=args.session,
            keep=args.keep,
            apply=args.apply,
        )
    if args.json:
        print(json_dump(result, pretty=True))
        return 0
    printable_entries = result.get("orphans") if args.orphans else result["candidates"]
    for candidate in printable_entries:
        if args.orphans:
            identity = f"session={candidate['session_id']}"
            eligibility = (
                f"\tage_seconds={candidate['orphan_age_seconds']}"
                f"\teligible={str(candidate['eligible']).lower()}"
            )
        else:
            identity = candidate["snapshot_dir"]
            eligibility = ""
        print(
            f"{identity}\t"
            f"bytes={candidate['bytes']}\t{candidate['reason']}{eligibility}"
        )
    action = "reclaimed" if args.apply else "candidate"
    print(
        f"{action}_bytes={result.get('reclaimed_bytes', 0) if args.apply else result['candidate_bytes']}"
    )
    if args.orphans:
        print(
            f"orphan_bytes={result['orphan_bytes']} "
            f"eligible_count={result['eligible_count']} "
            f"grace_hours={result['grace_hours']:g}"
        )
        for error in result["errors"]:
            print(
                f"error session={error['session_id']}: {error['error']}",
                file=sys.stderr,
            )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Archive Codex transcripts and retrieve exact context."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_snapshot_options(command: argparse.ArgumentParser) -> None:
        command.add_argument("--session", help="Codex session id")
        command.add_argument("--snapshot", help="Snapshot directory")
        command.add_argument("--home", help="Context ledger home")

    archive = sub.add_parser("archive", help="Archive a transcript")
    archive.add_argument("--transcript", required=True)
    archive.add_argument("--session")
    archive.add_argument("--trigger", default="manual")
    archive.add_argument("--hook-event", default="")
    archive.add_argument("--model", default="")
    archive.add_argument("--cwd", default="")
    archive.add_argument("--home")
    archive.add_argument("--pretty", action="store_true")
    archive.set_defaults(func=command_archive)

    digest = sub.add_parser("digest", help="Print a snapshot digest")
    add_snapshot_options(digest)
    digest.set_defaults(func=command_digest)

    extract_images_command = sub.add_parser(
        "extract-images",
        help="Extract input_image data URLs from a snapshot into local files",
    )
    add_snapshot_options(extract_images_command)
    extract_images_command.set_defaults(func=command_extract_images)

    images = sub.add_parser(
        "images", help="List archived images and their local paths"
    )
    add_snapshot_options(images)
    images.add_argument("--line", type=int)
    images.add_argument("--id", dest="image_id")
    images.add_argument("--status")
    images.add_argument("--json", action="store_true")
    images.set_defaults(func=command_images)

    search = sub.add_parser("search", help="Search exact archived transcript lines")
    add_snapshot_options(search)
    search.add_argument("--query", required=True)
    search.add_argument("--regex", action="store_true")
    search.add_argument("--ignore-case", action="store_true")
    search.add_argument("--max", type=int, default=20)
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=command_search)

    get = sub.add_parser("get", help="Read one archive line")
    add_snapshot_options(get)
    get.add_argument("--line", type=int, required=True)
    get.add_argument("--pretty", action="store_true")
    get.set_defaults(func=command_get)

    range_command = sub.add_parser("range", help="Read an archive line range")
    add_snapshot_options(range_command)
    range_command.add_argument("--start", type=int, required=True)
    range_command.add_argument("--end", type=int, required=True)
    range_command.set_defaults(func=command_range)

    verify = sub.add_parser("verify", help="Verify archive/index consistency")
    add_snapshot_options(verify)
    verify.set_defaults(func=command_verify)

    prune = sub.add_parser(
        "prune", help="Remove redundant snapshots or purge one session's ledger"
    )
    prune.add_argument("--session", help="Limit cleanup to one Codex session")
    prune.add_argument("--home", help="Context ledger home")
    prune.add_argument(
        "--keep",
        type=int,
        default=DEFAULT_KEEP_SNAPSHOTS,
        help="Keep the newest N snapshots per session before redundant cleanup",
    )
    prune_action = prune.add_mutually_exclusive_group()
    prune_action.add_argument(
        "--purge",
        action="store_true",
        help="Delete every ledger snapshot and pointer for --session",
    )
    prune_action.add_argument(
        "--orphans",
        action="store_true",
        help="Find ledger sessions whose source transcript no longer exists",
    )
    prune.add_argument(
        "--orphan-grace-hours",
        type=float,
        default=DEFAULT_ORPHAN_GRACE_HOURS,
        help="Wait this long after first observing a missing source before deletion",
    )
    prune.add_argument(
        "--allow-active",
        action="store_true",
        help="Allow purge when the source transcript changed within 24 hours",
    )
    prune.add_argument(
        "--apply",
        action="store_true",
        help="Delete candidates; without this flag the command is a dry run",
    )
    prune.add_argument("--json", action="store_true")
    prune.set_defaults(func=command_prune)

    precompact = sub.add_parser("hook-precompact", help="PreCompact hook entrypoint")
    precompact.add_argument("--home")
    precompact.set_defaults(func=hook_precompact)

    ttft = sub.add_parser(
        "hook-ttft-compact",
        help="Stop hook entrypoint that compacts slow first-token turns",
    )
    ttft.add_argument("--home")
    ttft.add_argument("--socket")
    ttft.add_argument("--desktop-ipc-socket")
    ttft.add_argument("--threshold-ms", type=int)
    ttft.add_argument("--dry-run", action="store_true")
    ttft.set_defaults(func=hook_ttft_compact)

    session_start = sub.add_parser(
        "hook-session-start", help="SessionStart hook entrypoint"
    )
    session_start.add_argument("--home")
    session_start.set_defaults(func=hook_session_start)

    return parser


def main() -> int:
    os.umask(0o077)
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"context-ledger: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
