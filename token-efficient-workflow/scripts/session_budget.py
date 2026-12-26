#!/usr/bin/env python3
"""Report whether a Codex thread should continue or prepare a handoff."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any


DEFAULT_CONTEXT_LIMIT = 150_000
DEFAULT_REQUEST_LIMIT = 50


def find_transcripts(thread_id: str) -> list[Path]:
    root = Path.home() / ".codex" / "sessions"
    if not root.exists():
        return []
    matches = [
        path
        for path in root.rglob("*.jsonl")
        if thread_id in path.name and path.is_file()
    ]
    return sorted(matches, key=lambda path: path.stat().st_mtime)


def analyze_transcript(path: Path, seen_responses: set[str]) -> dict[str, Any]:
    requests = 0
    last_input_tokens = 0
    total_tokens = 0
    last_timestamp = ""

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, start=1):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("type") != "token_usage_record":
                continue

            payload = row.get("payload") or {}
            response_id = str(
                payload.get("response_id") or f"{path.resolve()}:{line_number}"
            )
            if response_id in seen_responses:
                continue
            seen_responses.add(response_id)

            usage = payload.get("usage") or {}
            input_tokens = int(usage.get("input_tokens") or 0)
            requests += 1
            total_tokens += int(usage.get("total_tokens") or 0)
            timestamp = str(row.get("timestamp") or "")
            if timestamp >= last_timestamp:
                last_timestamp = timestamp
                last_input_tokens = input_tokens

    return {
        "requests": requests,
        "last_input_tokens": last_input_tokens,
        "total_tokens": total_tokens,
        "last_timestamp": last_timestamp,
        "transcript": str(path),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--thread-id",
        default=os.environ.get("CODEX_THREAD_ID")
        or os.environ.get("CODEX_SESSION_ID")
        or "",
    )
    parser.add_argument("--transcript", type=Path)
    parser.add_argument(
        "--context-limit", type=int, default=DEFAULT_CONTEXT_LIMIT
    )
    parser.add_argument(
        "--request-limit", type=int, default=DEFAULT_REQUEST_LIMIT
    )
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    if args.transcript:
        transcripts = [args.transcript.expanduser()]
    elif args.thread_id:
        transcripts = find_transcripts(args.thread_id)
    else:
        transcripts = []

    transcripts = [path for path in transcripts if path.is_file()]
    if not transcripts:
        parser.error("找不到当前 thread 的 transcript；请传入 --transcript")

    seen_responses: set[str] = set()
    totals = {
        "requests": 0,
        "last_input_tokens": 0,
        "total_tokens": 0,
        "last_timestamp": "",
    }
    transcript_paths: list[str] = []
    for path in transcripts:
        transcript_paths.append(str(path))
        result = analyze_transcript(path, seen_responses)
        totals["requests"] += result["requests"]
        totals["total_tokens"] += result["total_tokens"]
        if result["last_timestamp"] >= totals["last_timestamp"]:
            totals["last_timestamp"] = result["last_timestamp"]
            totals["last_input_tokens"] = result["last_input_tokens"]

    reached_context = totals["last_input_tokens"] >= args.context_limit
    reached_requests = totals["requests"] >= args.request_limit
    decision = (
        "offload_or_compact" if reached_context or reached_requests else "continue"
    )

    output = {
        "thread_id": args.thread_id,
        "decision": decision,
        "rotate_thread": False,
        "offload_ephemeral_worker": decision == "offload_or_compact",
        "persistent_rotation_required": False,
        "reasons": [
            reason
            for reason in (
                f"context>={args.context_limit}" if reached_context else "",
                f"requests>={args.request_limit}" if reached_requests else "",
            )
            if reason
        ],
        "thresholds": {
            "context_limit": args.context_limit,
            "request_limit": args.request_limit,
        },
        "metrics": totals,
        "transcripts": transcript_paths,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
