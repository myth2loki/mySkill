#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import plistlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


EXIT_VALID = 0
EXIT_EXPIRED = 10
EXIT_DEVICE_NOT_PROVISIONED = 11
EXIT_INVALID = 12


def parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def classify_profile(
    payload: dict[str, Any],
    device_udid: str,
    now: datetime | None = None,
) -> tuple[int, dict[str, Any]]:
    now_utc = as_utc(now or datetime.now(timezone.utc))
    raw_expiration = payload.get("ExpirationDate")
    if not isinstance(raw_expiration, datetime):
        return EXIT_INVALID, {
            "status": "invalid",
            "reason": "profile_missing_expiration_date",
        }

    expires_at = as_utc(raw_expiration)
    provisioned_devices = {
        str(value)
        for value in payload.get("ProvisionedDevices", [])
        if isinstance(value, (str, int))
    }
    device_provisioned = device_udid in provisioned_devices
    seconds_remaining = int((expires_at - now_utc).total_seconds())

    if expires_at <= now_utc:
        status = "expired"
        code = EXIT_EXPIRED
    elif device_udid and not device_provisioned:
        status = "device_not_provisioned"
        code = EXIT_DEVICE_NOT_PROVISIONED
    else:
        status = "valid"
        code = EXIT_VALID

    team_ids = payload.get("TeamIdentifier", [])
    result = {
        "status": status,
        "expires_at": expires_at.isoformat().replace("+00:00", "Z"),
        "seconds_remaining": seconds_remaining,
        "profile_uuid": payload.get("UUID"),
        "team_identifier": team_ids[0] if isinstance(team_ids, list) and team_ids else None,
        "provisioned_device_count": len(provisioned_devices),
        "device_provisioned": device_provisioned,
    }
    return code, result


def load_profile(app_path: Path) -> tuple[int, dict[str, Any]]:
    profile_path = app_path / "embedded.mobileprovision"
    if not profile_path.is_file():
        return EXIT_INVALID, {
            "status": "invalid",
            "reason": f"missing_profile: {profile_path}",
        }

    try:
        proc = subprocess.run(
            ["security", "cms", "-D", "-i", str(profile_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except OSError as exc:
        return EXIT_INVALID, {
            "status": "invalid",
            "reason": f"security_command_failed: {exc}",
        }

    if proc.returncode != 0:
        error = proc.stderr.decode("utf-8", errors="replace").strip()
        return EXIT_INVALID, {
            "status": "invalid",
            "reason": f"security_cms_failed: {error or proc.returncode}",
        }

    try:
        payload = plistlib.loads(proc.stdout)
    except Exception as exc:
        return EXIT_INVALID, {
            "status": "invalid",
            "reason": f"profile_plist_invalid: {exc}",
        }

    if not isinstance(payload, dict):
        return EXIT_INVALID, {
            "status": "invalid",
            "reason": "profile_payload_not_dictionary",
        }
    return EXIT_VALID, payload


def inspect_profile(
    app_path: Path,
    device_udid: str,
    now: datetime | None = None,
) -> tuple[int, dict[str, Any]]:
    code, payload = load_profile(app_path)
    if code != EXIT_VALID:
        return code, payload
    return classify_profile(payload, device_udid, now=now)


def command_inspect(args: argparse.Namespace) -> int:
    now = parse_datetime(args.now) if args.now else None
    code, result = inspect_profile(Path(args.app), args.device, now=now)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inspect the provisioning profile embedded in a WDA runner app."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect")
    inspect_parser.add_argument("--app", required=True)
    inspect_parser.add_argument("--device", required=True)
    inspect_parser.add_argument("--now", help="UTC ISO timestamp used for deterministic checks")
    inspect_parser.set_defaults(handler=command_inspect)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    return int(args.handler(args))


if __name__ == "__main__":
    sys.exit(main())
