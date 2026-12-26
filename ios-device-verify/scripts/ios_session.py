#!/usr/bin/env python3
"""Reliable physical-iPhone verification session manager.

This controller keeps the existing WDA and devicectl scripts as low-level
adapters. It owns device locking, per-session state, bounded recovery, case
classification, and evidence layout.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
PREFLIGHT = SCRIPT_DIR / "wda_preflight.sh"
WDA = SCRIPT_DIR / "ios_wda.sh"
DEFAULT_STATE_ROOT = Path(tempfile.gettempdir()) / "ios-device-verify"
DEFAULT_TARGET_APP = "去哪儿旅行"
WDA_START_TIMEOUT_SECONDS = 600

EXIT_PASS = 0
EXIT_PRODUCT_FAIL = 1
EXIT_BLOCKED_INFRA = 2
EXIT_INCONCLUSIVE = 3

INFRA_PATTERNS = (
    "WDA_BOOTSTRAP_FAILED",
    "WDA was not ready",
    "Failed to connect",
    "Connection refused",
    "Could not connect to the server",
    "invalid session id",
    "Session does not exist",
    "session is not active",
    "CoreDevice",
    "DTX",
    "WebDriverAgent",
    "device.*not found",
)


class SessionFailure(RuntimeError):
    def __init__(self, stage: str, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.stage = stage
        self.code = code
        self.detail = detail


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def session_root(state_root: Path) -> Path:
    return state_root / "sessions"


def lock_root(state_root: Path) -> Path:
    return state_root / "locks"


def session_dir(state_root: Path, session_id: str) -> Path:
    return session_root(state_root) / session_id


def session_json_path(state_root: Path, session_id: str) -> Path:
    return session_dir(state_root, session_id) / "session.json"


def device_lock_path(state_root: Path, udid: str) -> Path:
    digest = hashlib.sha256(udid.encode("utf-8")).hexdigest()[:20]
    return lock_root(state_root) / f"device-{digest}.lock"


def append_event(session: dict[str, Any], event: str, **details: Any) -> None:
    path = Path(session["paths"]["session_dir"]) / "events.jsonl"
    row = {"time": now_iso(), "event": event, **details}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def save_session(session: dict[str, Any]) -> None:
    session["updated_at"] = now_iso()
    path = Path(session["paths"]["session_json"])
    atomic_write_json(path, session)
    atomic_write_json(path.with_name("result.json"), build_result(session))


def build_result(session: dict[str, Any]) -> dict[str, Any]:
    cases = session.get("cases", [])
    counts = Counter(case.get("status", "UNKNOWN") for case in cases)
    layers = session.get("layers", {})
    blocked_stage = next(
        (
            stage
            for stage in ("transport", "runner", "control", "runtime", "case")
            if layers.get(stage, {}).get("status") == "blocked"
        ),
        None,
    )
    return {
        "schema_version": 1,
        "session_id": session["session_id"],
        "session_dir": session["paths"]["session_dir"],
        "status": session["status"],
        "product_verification": (
            "not run"
            if not cases
            else "partial"
            if session["status"] == "BLOCKED_INFRA"
            else "run"
        ),
        "device_udid": session["device"]["udid"],
        "bundle_id": session["target"]["bundle_id"],
        "blocked_stage": blocked_stage,
        "blocked_code": session.get("blocked", {}).get("code"),
        "cases": dict(counts),
        "recoveries": session.get("recoveries", []),
        "updated_at": session["updated_at"],
    }


def load_session(state_root: Path, session_id: str) -> dict[str, Any]:
    path = session_json_path(state_root, session_id)
    if not path.is_file():
        raise SessionFailure("detect", "SESSION_NOT_FOUND", str(path))
    return read_json(path)


def resolve_session_id(args: argparse.Namespace) -> str:
    value = getattr(args, "session_id", None) or os.environ.get("IOS_SESSION_ID")
    if not value:
        raise SessionFailure("detect", "SESSION_ID_REQUIRED")
    return value


def sanitize_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")
    return cleaned[:80] or "case"


def acquire_device_lock(
    state_root: Path, udid: str, session_id: str
) -> tuple[Path, dict[str, Any]]:
    path = device_lock_path(state_root, udid)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "session_id": session_id,
        "device_udid": udid,
        "created_at": now_iso(),
    }
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        existing = read_json(path) if path.is_file() else {}
        other_id = existing.get("session_id")
        if other_id:
            other_path = session_json_path(state_root, other_id)
            if other_path.is_file():
                other = read_json(other_path)
                if (
                    other.get("status") in {"CLEANED", "BLOCKED_INFRA"}
                    and not other.get("cleanup_required", False)
                ):
                    path.unlink(missing_ok=True)
                    return acquire_device_lock(state_root, udid, session_id)
        raise SessionFailure(
            "transport",
            "DEVICE_LOCKED",
            f"device is owned by session {other_id or 'unknown'}: {path}",
        )
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path, payload


def release_device_lock(state_root: Path, session: dict[str, Any]) -> None:
    path = device_lock_path(state_root, session["device"]["udid"])
    if not path.is_file():
        return
    try:
        current = read_json(path)
    except Exception:
        current = {}
    if current.get("session_id") == session["session_id"]:
        path.unlink(missing_ok=True)


@contextmanager
def wda_control_lock(state_root: Path, timeout: int = 180):
    path = lock_root(state_root) / "wda-control.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+", encoding="utf-8")
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() >= deadline:
                    raise SessionFailure(
                        "runner",
                        "WDA_CONTROL_LOCK_TIMEOUT",
                        "another session is installing or stopping the shared WDA runner",
                    ) from exc
                time.sleep(0.5)
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def acquire_case_lock(session: dict[str, Any]) -> Path:
    path = Path(session["paths"]["session_dir"]) / "case.lock"
    if path.is_file():
        try:
            existing = read_json(path)
            pid = int(existing.get("pid", 0))
            os.kill(pid, 0)
        except (ValueError, OSError, json.JSONDecodeError):
            path.unlink(missing_ok=True)
        else:
            raise SessionFailure(
                "case", "CASE_LOCKED", f"case is already running with pid {pid}"
            )
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump({"pid": os.getpid(), "created_at": now_iso()}, handle)
    return path


def release_case_lock(path: Path | None) -> None:
    if path:
        path.unlink(missing_ok=True)


def parse_shell_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        try:
            parsed = shlex.split(value)
            values[key] = parsed[0] if parsed else ""
        except ValueError:
            values[key] = value.strip("'\"")
    return values


def base_env() -> dict[str, str]:
    return os.environ.copy()


def session_env(session: dict[str, Any], case_id: str | None = None) -> dict[str, str]:
    env = base_env()
    env["IOS_DEVICE_UDID"] = session["device"]["udid"]
    env["IOS_BUNDLE_ID"] = session["target"]["bundle_id"]
    env["IOS_SESSION_ID"] = session["session_id"]
    env["IOS_SESSION_DIR"] = session["paths"]["session_dir"]
    env["IOS_SESSION_JSON"] = session["paths"]["session_json"]
    env["IOS_VERIFY_STATE_ROOT"] = session["paths"]["state_root"]
    env["WDA_PREFLIGHT_STATE_FILE"] = session["paths"]["wda_state_file"]
    env["WDA_SESSION_FILE"] = session["paths"]["wda_session_file"]
    env["WDA_KNOWN_GOOD_FILE"] = session["paths"].get(
        "runner_config",
        str(SKILL_DIR / "references" / "wda-known-good-runner.env"),
    )
    env["WDA_LOCAL_PORT"] = str(session.get("wda", {}).get("local_port", ""))
    env["WDA_EXECUTION_TIME_ALLOWANCE"] = "1800"
    if case_id:
        env["IOS_CASE_ID"] = case_id
    values = parse_shell_env(Path(session["paths"]["wda_state_file"]))
    for key in ("WDA_URL", "WDA_LOCAL_PORT", "RUNNER_LOG", "RELAY_LOG"):
        if values.get(key):
            env[key] = values[key]
    if session.get("wda", {}).get("url"):
        env["WDA_URL"] = session["wda"]["url"]
    return env


def tail_text(path: Path, limit: int = 262_144) -> str:
    if not path.is_file():
        return ""
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - limit))
        return handle.read().decode("utf-8", errors="replace")


def wda_processes_alive(session: dict[str, Any]) -> list[str]:
    udid = re.escape(session["device"]["udid"])
    port = session.get("wda", {}).get("local_port")
    patterns = [
        f"xcodebuild.*test-without-building.*id={udid}",
    ]
    if port:
        patterns.append(f"tidevice.*{udid}.*relay.*{port}.*8100")
    alive = []
    for pattern in patterns:
        proc = subprocess.run(
            ["pgrep", "-f", pattern],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if proc.returncode == 0:
            alive.extend(line.strip() for line in proc.stdout.splitlines() if line.strip())
    return alive


def wait_for_wda_processes_to_exit(
    session: dict[str, Any], timeout: int = 5
) -> list[str]:
    deadline = time.monotonic() + timeout
    alive = wda_processes_alive(session)
    while alive and time.monotonic() < deadline:
        time.sleep(0.2)
        alive = wda_processes_alive(session)
    return alive


def run_capture(
    args: list[str],
    env: dict[str, str],
    timeout: int,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        env=env,
        cwd=str(cwd) if cwd else None,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
    )


def run_capture_split(
    args: list[str],
    env: dict[str, str],
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )


def run_to_files(
    args: list[str],
    env: dict[str, str],
    timeout: int,
    stdout_path: Path,
    stderr_path: Path,
) -> tuple[int, bool]:
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open(
        "w", encoding="utf-8"
    ) as stderr:
        proc = subprocess.Popen(
            args,
            env=env,
            text=True,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
        )
        try:
            return proc.wait(timeout=timeout), False
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    proc.kill()
            return 124, True


def parse_failure_stage(output: str, default: str = "transport") -> str:
    match = re.search(r"^stage:\s*([A-Za-z0-9_-]+)\s*$", output, re.MULTILINE)
    return match.group(1) if match else default


def failure_code_for_stage(stage: str) -> str:
    return {
        "detect": "DEVICE_DETECT_FAILED",
        "usb": "USB_DATA_LINK_ABSENT_OR_UNSTABLE",
        "install": "WDA_INSTALL_FAILED",
        "sign": "WDA_SIGN_FAILED",
        "runner": "WDA_RUNNER_FAILED",
        "transport": "WDA_TRANSPORT_FAILED",
        "ready": "WDA_NOT_READY",
        "control": "WDA_CONTROL_FAILED",
        "runtime": "RUNTIME_PROVENANCE_FAILED",
        "case": "CASE_INFRA_FAILED",
    }.get(stage, "INFRA_FAILED")


def choose_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def other_active_sessions(state_root: Path, current_id: str) -> bool:
    root = session_root(state_root)
    if not root.is_dir():
        return False
    for path in root.glob("*/session.json"):
        try:
            data = read_json(path)
        except Exception:
            continue
        if data.get("session_id") == current_id:
            continue
        if data.get("status") in {"CREATED", "READY", "RUNNING", "RECOVERING"} or (
            data.get("cleanup_required")
            and data.get("status") in {"BLOCKED_INFRA", "CLEANUP_INCOMPLETE"}
        ):
            return True
    return False


def preflight_env(
    session: dict[str, Any], local_port: int, allow_coredevice_restart: bool
) -> dict[str, str]:
    env = session_env(session)
    env["WDA_LOCAL_PORT"] = str(local_port)
    env["WDA_ALLOW_CORE_DEVICE_RESTART"] = "1" if allow_coredevice_restart else "0"
    return env


def start_wda(session: dict[str, Any]) -> None:
    state_root = Path(session["paths"]["state_root"])
    retryable = True
    last_output = ""
    last_stage = "transport"
    for attempt in range(2):
        port = choose_free_port()
        session["wda"] = {
            "local_port": port,
            "url": None,
            "session_id": None,
            "started_at": None,
        }
        save_session(session)
        env = preflight_env(
            session,
            port,
            allow_coredevice_restart=not other_active_sessions(
                state_root, session["session_id"]
            ),
        )
        append_event(session, "wda_start_attempt", attempt=attempt + 1, port=port)
        try:
            with wda_control_lock(state_root):
                proc = run_capture(
                    [str(PREFLIGHT), "start"],
                    env=env,
                    timeout=WDA_START_TIMEOUT_SECONDS,
                )
        except subprocess.TimeoutExpired as exc:
            last_output = f"wda_preflight start timed out: {exc}"
            last_stage = "ready"
            proc = None
        if proc and proc.returncode == 0:
            values = parse_shell_env(Path(session["paths"]["wda_state_file"]))
            url = values.get("WDA_URL")
            if not url:
                match = re.search(r"^WDA_URL=(.+)$", proc.stdout, re.MULTILINE)
                url = match.group(1).strip() if match else None
            if not url:
                last_output = proc.stdout
                last_stage = "ready"
            else:
                session["wda"].update(
                    {
                        "url": url,
                        "runner_log": values.get("RUNNER_LOG"),
                        "relay_log": values.get("RELAY_LOG"),
                        "runner_executable_sha256": values.get(
                            "RUNNER_EXECUTABLE_SHA256"
                        ),
                        "xctestrun_sha256": values.get("XCTESTRUN_SHA256"),
                        "runner_app": values.get("RUNNER_APP"),
                        "team_id": values.get("TEAM_ID"),
                        "started_at": now_iso(),
                    }
                )
                session["layers"]["transport"] = {
                    "status": "ready",
                    "evidence": "wda_preflight USB/CoreDevice gate passed",
                }
                session["layers"]["runner"] = {
                    "status": "ready",
                    "evidence": session["paths"]["wda_state_file"],
                }
                session["layers"]["control"] = {
                    "status": "pending",
                    "wda_url": url,
                }
                save_session(session)
                append_event(session, "wda_ready", attempt=attempt + 1, url=url)
                if attempt > 0:
                    for recovery in reversed(session.get("recoveries", [])):
                        if (
                            recovery.get("action") == "restart_pinned_wda"
                            and recovery.get("result") == "retrying"
                        ):
                            recovery["result"] = "recovered"
                            recovery["time"] = now_iso()
                            save_session(session)
                            break
                return
        else:
            last_output = proc.stdout if proc else last_output
            last_stage = parse_failure_stage(last_output, "transport")

        append_event(
            session,
            "wda_start_failed",
            attempt=attempt + 1,
            stage=last_stage,
            output=last_output[-4000:],
        )
        retryable = last_stage in {"transport", "runner", "ready"} and not any(
            marker in last_output
            for marker in ("untracked WDA", "stale WDA/Xcode process")
        )
        cleaned = stop_wda(session)
        if not cleaned:
            retryable = False
        if attempt == 0 and retryable:
            session.setdefault("recoveries", []).append(
                {
                    "stage": last_stage,
                    "action": "restart_pinned_wda",
                    "result": "retrying",
                    "time": now_iso(),
                }
            )
            save_session(session)
            time.sleep(1)
            continue
        break
    for recovery in reversed(session.get("recoveries", [])):
        if (
            recovery.get("action") == "restart_pinned_wda"
            and recovery.get("result") == "retrying"
        ):
            recovery["result"] = "failed"
            recovery["time"] = now_iso()
            save_session(session)
            break
    raise SessionFailure(
        last_stage,
        failure_code_for_stage(last_stage),
        last_output[-8000:],
    )


def stop_wda(session: dict[str, Any]) -> bool:
    env = session_env(session)
    try:
        with wda_control_lock(Path(session["paths"]["state_root"]), timeout=30):
            run_capture([str(PREFLIGHT), "stop"], env=env, timeout=30)
    except subprocess.TimeoutExpired:
        append_event(
            session,
            "wda_stop_deferred",
            code="WDA_STOP_TIMEOUT",
            detail="wda_preflight stop exceeded 30 seconds",
        )
        return False
    except SessionFailure as failure:
        append_event(
            session,
            "wda_stop_deferred",
            code=failure.code,
            detail=failure.detail,
        )
        return False
    alive = wait_for_wda_processes_to_exit(session)
    if alive:
        append_event(
            session,
            "wda_stop_deferred",
            code="WDA_PROCESSES_STILL_ALIVE",
            detail=f"pids={','.join(alive)}",
        )
        return False
    Path(session["paths"]["wda_state_file"]).unlink(missing_ok=True)
    session.setdefault("wda", {})["url"] = None
    session["wda"]["session_id"] = None
    return True


def close_wda_session(session: dict[str, Any]) -> None:
    env = session_env(session)
    if not env.get("WDA_URL"):
        return
    try:
        run_capture([str(WDA), "close"], env=env, timeout=20)
    except subprocess.TimeoutExpired:
        pass
    Path(session["paths"]["wda_session_file"]).unlink(missing_ok=True)


def collect_apps(value: Any) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    if isinstance(value, dict):
        bundle = (
            value.get("bundleIdentifier")
            or value.get("bundleId")
            or value.get("bundleID")
        )
        name = (
            value.get("displayName")
            or value.get("name")
            or value.get("applicationName")
        )
        if isinstance(bundle, str):
            found.append(
                {
                    "bundle_id": bundle,
                    "name": name if isinstance(name, str) else "",
                }
            )
            return found
        for child in value.values():
            found.extend(collect_apps(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(collect_apps(child))
    return found


def devicectl_apps(
    device: str,
    bundle_id: str | None = None,
    search: str | None = None,
) -> list[dict[str, str]]:
    args = [
        "xcrun",
        "devicectl",
        "device",
        "info",
        "apps",
        "--device",
        device,
        "--timeout",
        "20",
        "--json-output",
        "-",
    ]
    if bundle_id:
        args.extend(["--bundle-id", bundle_id])
    elif search:
        args.extend(["--search", search])
    try:
        proc = run_capture_split(args, env=base_env(), timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise SessionFailure("transport", "TARGET_APP_LOOKUP_TIMEOUT", str(exc)) from exc
    if proc.returncode != 0:
        raise SessionFailure(
            "transport",
            "DEVICECTL_APP_LOOKUP_FAILED",
            (proc.stdout + "\n" + proc.stderr)[-8000:],
        )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise SessionFailure(
            "transport",
            "DEVICECTL_APP_LOOKUP_INVALID_JSON",
            (proc.stdout + "\n" + proc.stderr)[-8000:],
        ) from exc
    return collect_apps(payload)


def resolve_target_bundle(
    device: str, bundle_id: str | None, target_app: str
) -> dict[str, str]:
    if bundle_id:
        matches = [
            app
            for app in devicectl_apps(device, bundle_id=bundle_id)
            if app["bundle_id"] == bundle_id
        ]
        if not matches:
            raise SessionFailure(
                "runtime",
                "TARGET_APP_NOT_FOUND",
                f"requested bundle is not installed: {bundle_id}",
            )
        return {
            "bundle_id": bundle_id,
            "name": matches[0].get("name", ""),
            "requested": bundle_id,
            "resolved_by": "explicit_bundle_id",
        }

    matches = [
        app
        for app in devicectl_apps(device, search=target_app)
        if app.get("name") == target_app
    ]
    unique = {app["bundle_id"]: app for app in matches}
    if len(unique) != 1:
        details = ", ".join(
            f"{app.get('name') or 'unknown'}={app['bundle_id']}"
            for app in unique.values()
        )
        raise SessionFailure(
            "runtime",
            "TARGET_APP_NOT_FOUND",
            f"requested={target_app}; found={details or 'none'}",
        )
    app = next(iter(unique.values()))
    return {
        "bundle_id": app["bundle_id"],
        "name": app.get("name", target_app),
        "requested": target_app,
        "resolved_by": "visible_app_name",
    }


def recursive_values(value: Any, keys: Iterable[str]) -> list[str]:
    key_set = set(keys)
    values: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key in key_set and isinstance(child, (str, int, float)):
                values.append(str(child))
            else:
                values.extend(recursive_values(child, keys))
    elif isinstance(value, list):
        for child in value:
            values.extend(recursive_values(child, keys))
    return values


def parse_json_output(output: str) -> Any | None:
    text = output.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        starts = [index for index in (text.find("{"), text.find("[")) if index >= 0]
        if not starts:
            return None
        try:
            return json.loads(text[min(starts) :])
        except json.JSONDecodeError:
            return None


def create_wda_session(session: dict[str, Any]) -> str:
    env = session_env(session)
    try:
        proc = run_capture([str(WDA), "session"], env=env, timeout=90)
    except subprocess.TimeoutExpired as exc:
        raise SessionFailure("control", "WDA_SESSION_TIMEOUT", str(exc)) from exc
    if proc.returncode != 0:
        raise SessionFailure("control", "WDA_SESSION_FAILED", proc.stdout[-8000:])
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    session_id = lines[-1] if lines else ""
    if not session_id:
        raise SessionFailure("control", "WDA_SESSION_ID_MISSING", proc.stdout[-8000:])
    session["wda"]["session_id"] = session_id
    session["layers"]["control"] = {
        "status": "ready",
        "wda_url": session["wda"]["url"],
        "session_id": session_id,
    }
    save_session(session)
    append_event(session, "wda_session_ready", wda_session_id=session_id)
    return session_id


def verify_foreground_app(
    session: dict[str, Any], attempts: int = 10
) -> None:
    env = session_env(session)
    expected = session["target"]["bundle_id"]
    last_failure: SessionFailure | None = None
    for attempt in range(attempts):
        proc = run_capture([str(WDA), "app"], env=env, timeout=30)
        if proc.returncode != 0:
            last_failure = SessionFailure(
                "runtime", "FOREGROUND_APP_QUERY_FAILED", proc.stdout[-8000:]
            )
        else:
            payload = parse_json_output(proc.stdout)
            bundles = recursive_values(
                payload, ("bundleId", "bundleID", "bundleIdentifier")
            )
            if expected in bundles:
                session["layers"]["runtime"] = {
                    "status": "ready",
                    "bundle_id": expected,
                    "provenance": session["layers"].get("runtime", {}).get(
                        "provenance", "app-identity-only"
                    ),
                }
                save_session(session)
                return
            last_failure = SessionFailure(
                "runtime",
                "FOREGROUND_APP_MISMATCH",
                f"expected={expected}; observed={bundles}; "
                f"output={proc.stdout[-4000:]}",
            )
        if attempt + 1 < attempts:
            time.sleep(1)
    assert last_failure is not None
    raise last_failure


def run_ui_canary(session: dict[str, Any]) -> None:
    env = session_env(session)
    window = run_capture([str(WDA), "window"], env=env, timeout=30)
    if window.returncode != 0:
        raise SessionFailure("control", "WDA_WINDOW_CANARY_FAILED", window.stdout[-8000:])
    source_path = Path(session["paths"]["session_dir"]) / "canary-source.json"
    source = run_capture(
        [str(WDA), "source", "json", str(source_path)], env=env, timeout=45
    )
    if source.returncode != 0 or not source_path.is_file():
        raise SessionFailure("control", "WDA_SOURCE_CANARY_FAILED", source.stdout[-8000:])
    if source_path.stat().st_size < 2:
        raise SessionFailure("control", "WDA_SOURCE_CANARY_EMPTY")
    append_event(
        session,
        "ui_canary_passed",
        source_bytes=source_path.stat().st_size,
    )


def run_shell_check(
    session: dict[str, Any], command: str, stage: str, code: str, timeout: int = 120
) -> None:
    env = session_env(session)
    try:
        proc = run_capture(["/bin/zsh", "-lc", command], env=env, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise SessionFailure(stage, code, str(exc)) from exc
    if proc.returncode != 0:
        raise SessionFailure(stage, code, proc.stdout[-8000:])


def prepare_runtime(session: dict[str, Any], args: argparse.Namespace) -> None:
    create_wda_session(session)
    try:
        verify_foreground_app(session)
    except SessionFailure:
        close_wda_session(session)
        launch = run_capture(
            [
                "xcrun",
                "devicectl",
                "device",
                "process",
                "launch",
                "--device",
                session["device"]["udid"],
                "--terminate-existing",
                session["target"]["bundle_id"],
            ],
            env=base_env(),
            timeout=30,
        )
        if launch.returncode != 0:
            raise SessionFailure(
                "runtime", "TARGET_APP_LAUNCH_FAILED", launch.stdout[-8000:]
            )
        create_wda_session(session)
        verify_foreground_app(session)

    run_ui_canary(session)
    if args.runtime_check_command:
        run_shell_check(
            session,
            args.runtime_check_command,
            "runtime",
            "RUNTIME_PROVENANCE_FAILED",
            timeout=180,
        )
        session["layers"]["runtime"]["provenance"] = "runtime-check-command"
        save_session(session)
    if args.canary_command:
        run_shell_check(
            session,
            args.canary_command,
            "control",
            "CUSTOM_CANARY_FAILED",
            timeout=180,
        )
    session["layers"]["runtime"]["status"] = "ready"
    session["layers"]["runtime"]["checked_at"] = now_iso()
    session["status"] = "READY"
    session["cleanup_required"] = False
    session["case"].update(
        {
            "cases_since_recycle": 0,
            "runner_started_at": session["wda"].get("started_at") or now_iso(),
        }
    )
    save_session(session)
    append_event(session, "session_ready")


def cleanup_wda(session: dict[str, Any]) -> bool:
    close_wda_session(session)
    return stop_wda(session)


def mark_blocked(
    session: dict[str, Any], failure: SessionFailure, *, release_lock: bool = True
) -> None:
    session["status"] = "BLOCKED_INFRA"
    session["cleanup_required"] = not release_lock
    session["blocked"] = {
        "stage": failure.stage,
        "code": failure.code,
        "detail": failure.detail[-8000:],
        "time": now_iso(),
    }
    layer = session["layers"].setdefault(failure.stage, {})
    layer.update({"status": "blocked", "code": failure.code})
    save_session(session)
    append_event(
        session,
        "session_blocked",
        stage=failure.stage,
        code=failure.code,
        detail=failure.detail[-4000:],
    )
    if release_lock:
        release_device_lock(Path(session["paths"]["state_root"]), session)


def create_session(
    state_root: Path, device: str, bundle_id: str | None, target_app: str
) -> dict[str, Any]:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    digest = hashlib.sha256(f"{device}|{bundle_id or target_app}".encode()).hexdigest()[
        :8
    ]
    session_id = f"{stamp}-{digest}"
    directory = session_dir(state_root, session_id)
    directory.mkdir(parents=True, exist_ok=False)
    lock_path, _ = acquire_device_lock(state_root, device, session_id)
    session = {
        "schema_version": 1,
        "session_id": session_id,
        "status": "CREATED",
        "cleanup_required": False,
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "device": {"udid": device},
        "target": {"bundle_id": bundle_id, "target_app": target_app},
        "paths": {
            "state_root": str(state_root),
            "session_dir": str(directory),
            "session_json": str(directory / "session.json"),
            "wda_state_file": str(directory / "wda.env"),
            "wda_session_file": str(directory / "wda.session"),
            "device_lock": str(lock_path),
            "runner_config": os.environ.get(
                "WDA_KNOWN_GOOD_FILE",
                str(SKILL_DIR / "references" / "wda-known-good-runner.env"),
            ),
        },
        "layers": {
            "transport": {"status": "pending"},
            "runner": {"status": "pending"},
            "control": {"status": "pending"},
            "runtime": {"status": "pending"},
        },
        "wda": {},
        "case": {
            "max_cases": 20,
            "max_minutes": 20,
            "cases_since_recycle": 0,
        },
        "recoveries": [],
        "cases": [],
        "blocked": {},
    }
    save_session(session)
    append_event(session, "session_created")
    return session


def command_prepare(args: argparse.Namespace) -> int:
    state_root = Path(args.state_root).expanduser()
    session: dict[str, Any] | None = None
    try:
        session = create_session(
            state_root, args.device, args.bundle_id, args.target_app
        )
        session["case"]["max_cases"] = args.max_cases
        session["case"]["max_minutes"] = args.max_minutes
        session["case"]["runtime_check_command"] = args.runtime_check_command
        session["case"]["canary_command"] = args.canary_command
        target = resolve_target_bundle(
            args.device, args.bundle_id, args.target_app
        )
        session["target"] = target
        save_session(session)
        append_event(session, "target_app_gate_passed", target=target)
        start_wda(session)
        prepare_runtime(session, args)
        print(json.dumps(build_result(session), ensure_ascii=False, indent=2))
        return EXIT_PASS
    except SessionFailure as failure:
        if session is None:
            print(
                json.dumps(
                    {
                        "status": "BLOCKED_INFRA",
                        "stage": failure.stage,
                        "code": failure.code,
                        "detail": failure.detail,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return EXIT_BLOCKED_INFRA
        cleaned = cleanup_wda(session)
        mark_blocked(session, failure, release_lock=cleaned)
        print(json.dumps(build_result(session), ensure_ascii=False, indent=2))
        return EXIT_BLOCKED_INFRA


def recover_session(
    session: dict[str, Any], reason: str, runtime_check_command: str | None = None
) -> None:
    blocked_stage = session.get("blocked", {}).get("stage", "session")
    runtime_check_command = runtime_check_command or session.get("case", {}).get(
        "runtime_check_command"
    )
    session["status"] = "RECOVERING"
    session["layers"]["control"] = {"status": "pending"}
    session["layers"]["runtime"] = {"status": "pending"}
    save_session(session)
    append_event(session, "recovery_started", reason=reason)
    try:
        if not cleanup_wda(session):
            raise SessionFailure(
                "runner",
                "WDA_CLEANUP_FAILED",
                "could not stop the previous WDA runner before recovery",
            )
        start_wda(session)
        create_wda_session(session)
        verify_foreground_app(session)
        run_ui_canary(session)
        if runtime_check_command:
            run_shell_check(
                session,
                runtime_check_command,
                "runtime",
                "RUNTIME_PROVENANCE_FAILED",
                timeout=180,
            )
            session["layers"]["runtime"]["provenance"] = "runtime-check-command"
        canary_command = session.get("case", {}).get("canary_command")
        if canary_command:
            run_shell_check(
                session,
                canary_command,
                "control",
                "CUSTOM_CANARY_FAILED",
                timeout=180,
            )
        session["status"] = "READY"
        session["cleanup_required"] = False
        session["blocked"] = {}
        session["case"]["cases_since_recycle"] = 0
        session["case"]["runner_started_at"] = session["wda"].get("started_at") or now_iso()
        session["recoveries"].append(
            {
                "stage": blocked_stage,
                "action": reason,
                "result": "recovered",
                "time": now_iso(),
            }
        )
        save_session(session)
        append_event(session, "recovery_succeeded", reason=reason)
    except SessionFailure as failure:
        session["recoveries"].append(
            {
                "stage": failure.stage,
                "action": reason,
                "result": "failed",
                "code": failure.code,
                "time": now_iso(),
            }
        )
        cleaned = cleanup_wda(session)
        mark_blocked(session, failure, release_lock=cleaned)
        raise


def command_recover(args: argparse.Namespace) -> int:
    state_root = Path(args.state_root).expanduser()
    try:
        session = load_session(state_root, resolve_session_id(args))
        recover_session(session, args.reason or "manual")
        print(json.dumps(build_result(session), ensure_ascii=False, indent=2))
        return EXIT_PASS
    except SessionFailure as failure:
        session_path = session_json_path(state_root, resolve_session_id(args))
        if session_path.is_file():
            print(
                json.dumps(
                    build_result(read_json(session_path)), ensure_ascii=False, indent=2
                )
            )
        else:
            print(json.dumps({"status": "BLOCKED_INFRA", "code": failure.code}))
        return EXIT_BLOCKED_INFRA


def looks_like_infra_failure(output: str) -> bool:
    return any(
        re.search(pattern, output, re.IGNORECASE) for pattern in INFRA_PATTERNS
    )


def wda_status_healthy(session: dict[str, Any]) -> bool:
    env = session_env(session)
    if not env.get("WDA_URL"):
        return False
    try:
        proc = run_capture([str(WDA), "status"], env=env, timeout=15)
    except subprocess.TimeoutExpired:
        return False
    if proc.returncode != 0:
        return False
    payload = parse_json_output(proc.stdout)
    values = recursive_values(payload, ("ready",))
    return "True" in values or "true" in values


def scheduled_recycle_needed(session: dict[str, Any]) -> str | None:
    case_state = session.get("case", {})
    if case_state.get("cases_since_recycle", 0) >= case_state.get("max_cases", 20):
        return "scheduled_case_count"
    started = parse_time(case_state.get("runner_started_at"))
    if started:
        elapsed = (datetime.now(timezone.utc) - started).total_seconds() / 60
        if elapsed >= case_state.get("max_minutes", 20):
            return "scheduled_elapsed_time"
    return None


def command_run(args: argparse.Namespace) -> int:
    state_root = Path(args.state_root).expanduser()
    session = load_session(state_root, resolve_session_id(args))
    case_lock: Path | None = None
    case_record: dict[str, Any] | None = None
    try:
        if session.get("status") != "READY":
            raise SessionFailure(
                "case",
                "SESSION_NOT_READY",
                f"session status is {session.get('status')}",
            )
        case_lock = acquire_case_lock(session)
        recycle_reason = scheduled_recycle_needed(session)
        if recycle_reason:
            recover_session(session, recycle_reason)
            if session.get("status") != "READY":
                return EXIT_BLOCKED_INFRA

        case_id = sanitize_name(args.case_id)
        directory = Path(session["paths"]["session_dir"])
        stdout_path = directory / f"{case_id}.stdout.log"
        stderr_path = directory / f"{case_id}.stderr.log"
        case_record = {
            "case_id": args.case_id,
            "status": "RUNNING",
            "started_at": now_iso(),
            "stdout_log": str(stdout_path),
            "stderr_log": str(stderr_path),
        }
        session["cases"].append(case_record)
        session["status"] = "RUNNING"
        save_session(session)
        append_event(session, "case_started", case_id=args.case_id)

        env = session_env(session, case_id=case_id)
        returncode, timed_out = run_to_files(
            args.command,
            env=env,
            timeout=args.timeout,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
        )
        combined = tail_text(stdout_path) + "\n" + tail_text(stderr_path)
        case_record["finished_at"] = now_iso()
        case_record["returncode"] = returncode
        case_record["timed_out"] = timed_out
        session["case"]["cases_since_recycle"] = (
            session["case"].get("cases_since_recycle", 0) + 1
        )

        infra = looks_like_infra_failure(combined)
        if timed_out:
            infra = not wda_status_healthy(session)

        if returncode == 0 and not timed_out:
            case_record["status"] = "PASS"
            session["status"] = "READY"
            save_session(session)
            append_event(session, "case_passed", case_id=args.case_id)
            return EXIT_PASS

        if infra:
            case_record["status"] = "INCONCLUSIVE"
            session["status"] = "RECOVERING"
            save_session(session)
            append_event(
                session,
                "case_infra_failure",
                case_id=args.case_id,
                output=combined[-4000:],
            )
            try:
                recover_session(
                    session,
                    "case_infra_failure",
                    runtime_check_command=args.runtime_check_command,
                )
                return EXIT_INCONCLUSIVE
            except SessionFailure:
                return EXIT_BLOCKED_INFRA

        case_record["status"] = "FAIL_PRODUCT"
        case_record["failure_code"] = (
            "CASE_TIMEOUT" if timed_out else "CASE_ASSERTION_FAILED"
        )
        session["status"] = "READY"
        save_session(session)
        append_event(
            session,
            "case_product_failure",
            case_id=args.case_id,
            returncode=returncode,
            timed_out=timed_out,
            output=combined[-4000:],
        )
        return EXIT_PRODUCT_FAIL
    except SessionFailure as failure:
        if failure.code in {"CASE_LOCKED", "SESSION_NOT_READY"}:
            print(
                json.dumps(
                    {
                        "status": "BLOCKED_INFRA",
                        "stage": failure.stage,
                        "code": failure.code,
                        "detail": failure.detail,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return EXIT_BLOCKED_INFRA
        if session.get("status") in {"CLEANED", "BLOCKED_INFRA"}:
            print(
                json.dumps(
                    {
                        "status": session.get("status"),
                        "stage": failure.stage,
                        "code": failure.code,
                        "detail": failure.detail,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return EXIT_BLOCKED_INFRA
        if case_record is not None and case_record.get("status") == "RUNNING":
            case_record["status"] = "INCONCLUSIVE"
        cleaned = cleanup_wda(session)
        mark_blocked(session, failure, release_lock=cleaned)
        print(
            json.dumps(
                {
                    "status": "BLOCKED_INFRA",
                    "stage": failure.stage,
                    "code": failure.code,
                    "detail": failure.detail,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return EXIT_BLOCKED_INFRA
    finally:
        release_case_lock(case_lock)


def command_cleanup(args: argparse.Namespace) -> int:
    state_root = Path(args.state_root).expanduser()
    session = load_session(state_root, resolve_session_id(args))
    cleaned = cleanup_wda(session)
    release_case_lock(Path(session["paths"]["session_dir"]) / "case.lock")
    if not cleaned:
        session["status"] = "CLEANUP_INCOMPLETE"
        session["cleanup_required"] = True
        session["cleanup_error"] = {
            "code": "WDA_STOP_DEFERRED",
            "time": now_iso(),
        }
        save_session(session)
        print(json.dumps(build_result(session), ensure_ascii=False, indent=2))
        return EXIT_BLOCKED_INFRA
    release_device_lock(state_root, session)
    session["status"] = "CLEANED"
    session["cleanup_required"] = False
    session["cleaned_at"] = now_iso()
    save_session(session)
    append_event(session, "session_cleaned")
    print(json.dumps(build_result(session), ensure_ascii=False, indent=2))
    return EXIT_PASS


def command_status(args: argparse.Namespace) -> int:
    state_root = Path(args.state_root).expanduser()
    session = load_session(state_root, resolve_session_id(args))
    print(json.dumps(session, ensure_ascii=False, indent=2))
    return EXIT_PASS


def command_summary(args: argparse.Namespace) -> int:
    state_root = Path(args.state_root).expanduser()
    rows = []
    for path in sorted(session_root(state_root).glob("*/session.json")):
        try:
            rows.append(read_json(path))
        except Exception:
            continue
    statuses = Counter(row.get("status", "UNKNOWN") for row in rows)
    case_statuses: Counter[str] = Counter()
    blocked_stages: Counter[str] = Counter()
    recovery_results: Counter[str] = Counter()
    for row in rows:
        for case in row.get("cases", []):
            case_statuses[case.get("status", "UNKNOWN")] += 1
        blocked = row.get("blocked") or {}
        if blocked.get("stage"):
            blocked_stages[blocked["stage"]] += 1
        for recovery in row.get("recoveries", []):
            recovery_results[recovery.get("result", "unknown")] += 1
    print(
        json.dumps(
            {
                "sessions": len(rows),
                "session_statuses": dict(statuses),
                "case_statuses": dict(case_statuses),
                "blocked_by_stage": dict(blocked_stages),
                "recovery_results": dict(recovery_results),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return EXIT_PASS


def command_list(args: argparse.Namespace) -> int:
    state_root = Path(args.state_root).expanduser()
    rows = []
    for path in session_root(state_root).glob("*/session.json"):
        try:
            session = read_json(path)
        except Exception:
            continue
        rows.append(
            {
                "session_id": session.get("session_id"),
                "status": session.get("status"),
                "device_udid": session.get("device", {}).get("udid"),
                "bundle_id": session.get("target", {}).get("bundle_id"),
                "updated_at": session.get("updated_at"),
                "session_dir": session.get("paths", {}).get("session_dir"),
            }
        )
    rows.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return EXIT_PASS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Reliable physical-iPhone verification session manager"
    )
    parser.add_argument(
        "--state-root",
        default=os.environ.get("IOS_VERIFY_STATE_ROOT", str(DEFAULT_STATE_ROOT)),
        help="Session and lock state directory",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    prepare = subparsers.add_parser("prepare", help="Create and ready a session")
    prepare.add_argument("--device", required=True, help="Physical iPhone UDID")
    prepare.add_argument("--bundle-id", help="Explicit target bundle ID")
    prepare.add_argument("--target-app", default=DEFAULT_TARGET_APP)
    prepare.add_argument("--max-cases", type=int, default=20)
    prepare.add_argument("--max-minutes", type=int, default=20)
    prepare.add_argument("--runtime-check-command")
    prepare.add_argument("--canary-command")
    prepare.set_defaults(handler=command_prepare)

    run = subparsers.add_parser("run", help="Run one case in a ready session")
    run.add_argument("--session-id")
    run.add_argument("--case-id", required=True)
    run.add_argument("--timeout", type=int, default=180)
    run.add_argument("--runtime-check-command")
    run.add_argument("command", nargs=argparse.REMAINDER)
    run.set_defaults(handler=command_run)

    recover = subparsers.add_parser("recover", help="Rebuild WDA and control state")
    recover.add_argument("--session-id")
    recover.add_argument("--reason", default="manual")
    recover.set_defaults(handler=command_recover)

    cleanup = subparsers.add_parser("cleanup", help="Close and release a session")
    cleanup.add_argument("--session-id")
    cleanup.set_defaults(handler=command_cleanup)

    status = subparsers.add_parser("status", help="Print one session as JSON")
    status.add_argument("--session-id")
    status.set_defaults(handler=command_status)

    summary = subparsers.add_parser("summary", help="Aggregate session outcomes")
    summary.set_defaults(handler=command_summary)

    list_sessions = subparsers.add_parser("list", help="List sessions")
    list_sessions.set_defaults(handler=command_list)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.subcommand == "run":
        if args.command and args.command[0] == "--":
            args.command = args.command[1:]
        if not args.command:
            parser.error("run requires a command after --")
    try:
        return int(args.handler(args))
    except SessionFailure as failure:
        print(
            json.dumps(
                {
                    "status": "BLOCKED_INFRA",
                    "stage": failure.stage,
                    "code": failure.code,
                    "detail": failure.detail,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return EXIT_BLOCKED_INFRA


if __name__ == "__main__":
    raise SystemExit(main())
