#!/usr/bin/env python3

"""Append a verified iOS lesson to the skill's chronological learning log."""

from __future__ import annotations

import argparse
import fcntl
import re
from datetime import datetime
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_LOG = SKILL_DIR / "references" / "learning-log.md"


def clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Append a verified, reusable iOS lesson to learning-log.md."
    )
    parser.add_argument("--title", required=True)
    parser.add_argument("--area", required=True)
    parser.add_argument("--symptom", required=True)
    parser.add_argument("--cause", required=True)
    parser.add_argument("--fix", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument(
        "--scope", choices=("general", "project"), default="general"
    )
    parser.add_argument("--tags", default="")
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG)
    return parser.parse_args()


def build_entry(args: argparse.Namespace) -> str:
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    title = clean(args.title)
    area = clean(args.area)
    tags = clean(args.tags) or "none"
    return (
        f"\n## {now} | {area} | {title}\n\n"
        f"- Symptom: {clean(args.symptom)}\n"
        f"- Cause: {clean(args.cause)}\n"
        f"- Fix: {clean(args.fix)}\n"
        f"- Evidence: {clean(args.evidence)}\n"
        f"- Scope: {args.scope}\n"
        f"- Tags: {tags}\n"
    )


def main() -> int:
    args = parse_args()
    args.log.parent.mkdir(parents=True, exist_ok=True)
    entry = build_entry(args)
    signature = (
        clean(args.title).casefold(),
        clean(args.cause).casefold(),
        clean(args.fix).casefold(),
    )

    with args.log.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        existing = handle.read()
        entries = re.split(r"(?m)^##\s+", existing)[1:]
        for existing_entry in entries:
            normalized_entry = clean(existing_entry).casefold()
            if all(value in normalized_entry for value in signature):
                print(f"skipped duplicate: {args.log}")
                return 0
        handle.seek(0, 2)
        handle.write(entry)
        handle.flush()
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    print(f"appended: {args.log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
