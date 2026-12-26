#!/usr/bin/env python3

import json
import os
import sys


def load_devices() -> list[dict]:
    data = json.load(sys.stdin)
    return data.get("result", {}).get("devices", [])


def normalize_device(device: dict) -> dict:
    props = device.get("properties", {})
    hardware = props.get("hardware", {})
    connection = props.get("connection", {})
    state = props.get("state", {})
    legacy_connection = device.get("connectionProperties", {})
    legacy_state = device.get("deviceProperties", {})

    developer_status = (
        legacy_state.get("developerModeStatus")
        or state.get("developerModeStatus")
    )
    ddi = legacy_state.get("ddiServicesAvailable")

    return {
        "udid": hardware.get("udid") or "",
        "identifier": device.get("identifier") or "",
        "name": legacy_state.get("name") or state.get("name") or "",
        "reality": hardware.get("reality") or "",
        "connection": (
            legacy_connection.get("state")
            or connection.get("state")
            or ""
        ),
        "ddi": ddi,
        "boot": (
            legacy_state.get("bootState")
            or state.get("bootState")
            or ""
        ),
        "tunnel_state": (
            legacy_connection.get("tunnelState")
            or connection.get("tunnelState")
            or ""
        ),
        "tunnel_ip": (
            legacy_connection.get("tunnelIPAddress")
            or connection.get("tunnelIPAddress")
            or connection.get("tunnelIPAddressString")
            or ""
        ),
        "transport": (
            legacy_connection.get("transportType")
            or connection.get("transportType")
            or ""
        ),
        "developer_enabled": bool(developer_status),
    }


def main() -> int:
    requested = os.environ.get("IOS_DEVICE_UDID", "").strip().lower()
    rows: list[tuple[tuple[int, int, int, int], dict]] = []

    for device in load_devices():
        row = normalize_device(device)
        if requested and requested not in {
            row["udid"].lower(),
            row["identifier"].lower(),
        }:
            continue
        if row["reality"] != "physical" or not row["developer_enabled"]:
            continue

        score = (
            1 if row["connection"] == "connected" else 0,
            1 if row["ddi"] is True else 0,
            1 if row["tunnel_state"] == "connected" else 0,
            1 if row["boot"] == "booted" else 0,
        )
        rows.append((score, row))

    if not rows:
        return 3

    rows.sort(key=lambda item: item[0], reverse=True)
    row = rows[0][1]
    row["ddi"] = (
        "true" if row["ddi"] is True
        else "false" if row["ddi"] is False
        else "unknown"
    )
    fields = (
        "udid",
        "identifier",
        "name",
        "reality",
        "connection",
        "ddi",
        "boot",
        "tunnel_state",
        "tunnel_ip",
        "transport",
    )
    print("\t".join(str(row[field]) for field in fields))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
