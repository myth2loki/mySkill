#!/usr/bin/env python3
"""Stop Hook dispatcher: rotate pending threads, else preserve TTFT compaction."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from thread_rotation import (
    DEFAULT_APP_SERVER_SOCKET,
    DEFAULT_HOME,
    append_log,
    paths_for,
    run_with_lock,
)


CONTEXT_LEDGER = (
    Path.home()
    / ".codex"
    / "skills"
    / "context-ledger"
    / "scripts"
    / "context_ledger.py"
)


def main() -> int:
    raw_event = sys.stdin.read()
    try:
        event = json.loads(raw_event)
    except json.JSONDecodeError:
        return 0
    session_id = str(
        event.get("session_id")
        or event.get("thread_id")
        or os.environ.get("CODEX_THREAD_ID")
        or ""
    )
    if not session_id:
        return subprocess.run(
            ["python3", str(CONTEXT_LEDGER), "hook-ttft-compact"],
            input=raw_event,
            text=True,
            check=False,
        ).returncode

    root = Path(os.environ.get("TOKEN_WORKFLOW_HOME", DEFAULT_HOME)).expanduser()
    try:
        pending_path = paths_for(root, session_id)["pending"]
    except ValueError as error:
        append_log(root, f"rotation ignored invalid session={session_id} error={error}")
        return subprocess.run(
            ["python3", str(CONTEXT_LEDGER), "hook-ttft-compact"],
            input=raw_event,
            text=True,
            check=False,
        ).returncode
    if not pending_path.is_file():
        return subprocess.run(
            ["python3", str(CONTEXT_LEDGER), "hook-ttft-compact"],
            input=raw_event,
            text=True,
            check=False,
        ).returncode

    try:
        exit_code, result = run_with_lock(
            root,
            session_id,
            DEFAULT_APP_SERVER_SOCKET,
        )
        append_log(
            root,
            f"rotation session={session_id} exit={exit_code} "
            f"status={result.get('status')} successor={result.get('successor_thread_id', '')}",
        )
    except Exception as error:
        append_log(root, f"rotation session={session_id} error={error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
