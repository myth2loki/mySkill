#!/bin/zsh

set -euo pipefail

SCRIPT_DIR=${0:A:h}

usage() {
  cat <<'EOF'
usage:
  ios_enter.sh enter URL SYSLOG_FILE [EXPECTED_TEXT [TIMEOUT_SECONDS [SCREENSHOT]]]
  ios_enter.sh stop-syslog SYSLOG_FILE

Fixed physical-device order:
  verify WDA ready -> close stale session -> launch target App
  -> create WDA session -> verify foreground bundle
  -> start/reuse unbuffered syslog -> openURL -> optional OCR wait

environment:
  IOS_DEVICE_UDID       physical-device identifier
  IOS_BUNDLE_ID         explicit target app bundle identifier
  WDA_URL               optional; otherwise loaded from pinned WDA state
  WDA_PREFLIGHT_STATE_FILE
                        optional pinned state file
  IOS_SYSLOG_TOOL       optional tidevice executable override
  IOS_SYSLOG_READY_TIMEOUT
                        seconds to wait for syslog output, default 8
EOF
}

die() {
  print -u2 -- "$*"
  exit 1
}

require_value() {
  local name="$1"
  [[ -n "${(P)name:-}" ]] || die "$name is required"
}

load_wda_state() {
  if [[ -z "${WDA_URL:-}" ]]; then
    local state_file="${WDA_PREFLIGHT_STATE_FILE:-${TMPDIR:-/tmp}/ios-device-verify-wda-pinned.env}"
    [[ -r "$state_file" ]] ||
      die "WDA_URL_MISSING: set WDA_URL or run wda_preflight.sh start ($state_file)"
    source "$state_file"
    export WDA_PREFLIGHT_STATE_FILE="$state_file"
  fi
  [[ -n "${WDA_URL:-}" ]] || die "WDA_URL_MISSING: pinned WDA state has no WDA_URL"
  export WDA_URL
}

assert_wda_ready() {
  local response
  response="$("$SCRIPT_DIR/ios_wda.sh" status)" ||
    die "WDA_NOT_READY: unable to query $WDA_URL/status"
  if ! STATUS_JSON="$response" python3 - <<'PY'
import json
import os

try:
    payload = json.loads(os.environ["STATUS_JSON"])
except Exception:
    raise SystemExit(1)
value = payload.get("value", payload)
raise SystemExit(0 if isinstance(value, dict) and value.get("ready") is True else 1)
PY
  then
    die "WDA_NOT_READY: $response"
  fi
}

assert_foreground_app() {
  local response actual
  response="$("$SCRIPT_DIR/ios_wda.sh" app)" ||
    die "FOREGROUND_APP_UNAVAILABLE: WDA activeAppInfo failed"
  actual="$(
    ACTIVE_JSON="$response" python3 - <<'PY'
import json
import os

payload = json.loads(os.environ["ACTIVE_JSON"])
value = payload.get("value", payload)
if isinstance(value, dict):
    for key in ("bundleId", "bundleIdentifier", "CFBundleIdentifier"):
        if value.get(key):
            print(value[key])
            raise SystemExit(0)
raise SystemExit(1)
PY
  )" || die "FOREGROUND_APP_AMBIGUOUS: $response"
  [[ "$actual" == "$IOS_BUNDLE_ID" ]] ||
    die "FOREGROUND_APP_MISMATCH: expected=$IOS_BUNDLE_ID actual=$actual"
  print -r -- "$actual"
}

resolve_syslog_tool() {
  if [[ -n "${IOS_SYSLOG_TOOL:-}" ]]; then
    [[ -x "$IOS_SYSLOG_TOOL" ]] || die "IOS_SYSLOG_TOOL is not executable: $IOS_SYSLOG_TOOL"
    print -r -- "$IOS_SYSLOG_TOOL"
    return
  fi

  local default_tool="$HOME/tools/tidevice311-venv/bin/tidevice"
  if [[ -x "$default_tool" ]]; then
    print -r -- "$default_tool"
    return
  fi

  local path_tool
  path_tool="$(command -v tidevice 2>/dev/null || true)"
  [[ -n "$path_tool" ]] || die "tidevice is required; set IOS_SYSLOG_TOOL"
  print -r -- "$path_tool"
}

file_size() {
  stat -f '%z' "$1" 2>/dev/null || wc -c < "$1"
}

syslog_pid_is_active() {
  local pid_file="$1"
  local expected_udid="$2"
  local pid cmdline
  [[ -r "$pid_file" ]] || return 1
  pid="$(<"$pid_file")"
  [[ "$pid" == <-> ]] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  cmdline="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  [[ "$cmdline" == *syslog* && "$cmdline" == *"$expected_udid"* ]]
}

ensure_syslog() {
  local log_file="$1"
  local udid="$2"
  local pid_file="${log_file}.pid"
  local tool timeout started_size current_size pid

  mkdir -p "${log_file:h}"
  touch "$log_file"

  if syslog_pid_is_active "$pid_file" "$udid"; then
    print -r -- "$(<"$pid_file")"
    return
  fi
  rm -f "$pid_file"

  tool="$(resolve_syslog_tool)"
  timeout="${IOS_SYSLOG_READY_TIMEOUT:-8}"
  started_size="$(file_size "$log_file")"

  PYTHONUNBUFFERED=1 nohup "$tool" -u "$udid" syslog >> "$log_file" 2>&1 &
  pid=$!
  print -rn -- "$pid" > "$pid_file"

  local started=$SECONDS
  while (( SECONDS - started < timeout )); do
    if ! kill -0 "$pid" 2>/dev/null; then
      rm -f "$pid_file"
      die "SYSLOG_START_FAILED: process exited before attaching; inspect $log_file"
    fi
    current_size="$(file_size "$log_file")"
    if (( current_size > started_size )); then
      print -r -- "$pid"
      return
    fi
    sleep 0.1
  done

  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
  rm -f "$pid_file"
  die "SYSLOG_NOT_ATTACHED: no output within ${timeout}s; inspect $log_file"
}

stop_syslog() {
  local log_file="$1"
  local pid_file="${log_file}.pid"
  local pid cmdline

  if [[ ! -r "$pid_file" ]]; then
    print "[SYSLOG_ALREADY_STOPPED] $log_file"
    return
  fi

  pid="$(<"$pid_file")"
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$pid_file"
    print "[SYSLOG_ALREADY_STOPPED] $log_file"
    return
  fi

  cmdline="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  [[ "$cmdline" == *syslog* && "$cmdline" == *"$IOS_DEVICE_UDID"* ]] ||
    die "REFUSE_UNRELATED_PID: pid=$pid command=$cmdline"

  kill "$pid" 2>/dev/null || true
  local attempts=0
  while kill -0 "$pid" 2>/dev/null && (( attempts < 50 )); do
    sleep 0.1
    attempts=$((attempts + 1))
  done
  if kill -0 "$pid" 2>/dev/null; then
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$pid_file"
  print "[SYSLOG_STOPPED] pid=$pid log=$log_file"
}

enter_page() {
  local url="$1"
  local log_file="$2"
  local expected="${3:-}"
  local timeout="${4:-20}"
  local screenshot="${5:-/tmp/ios-device-verify-enter.png}"
  local session_id syslog_pid foreground offset

  require_value IOS_DEVICE_UDID
  require_value IOS_BUNDLE_ID
  load_wda_state

  assert_wda_ready
  "$SCRIPT_DIR/ios_wda.sh" close >/dev/null
  "$SCRIPT_DIR/ios_device.sh" launch "$IOS_BUNDLE_ID"
  session_id="$("$SCRIPT_DIR/ios_wda.sh" session)"
  export WDA_SESSION_ID="$session_id"
  foreground="$(assert_foreground_app)"
  syslog_pid="$(ensure_syslog "$log_file" "$IOS_DEVICE_UDID")"
  offset="$(file_size "$log_file")"

  "$SCRIPT_DIR/ios_device.sh" open "$url"
  if [[ -n "$expected" ]]; then
    "$SCRIPT_DIR/ios_device.sh" wait-text "$expected" "$timeout" "$screenshot"
  fi

  print "[IOS_ENTERED] device=$IOS_DEVICE_UDID bundle=$IOS_BUNDLE_ID session=$session_id foreground=$foreground"
  print "[SYSLOG] pid=$syslog_pid log=$log_file offset=$offset"
  print "[URL] $url"
}

command="${1:-}"
case "$command" in
  enter)
    [[ $# -ge 3 && $# -le 6 ]] || { usage; exit 2; }
    enter_page "$2" "$3" "${4:-}" "${5:-20}" "${6:-/tmp/ios-device-verify-enter.png}"
    ;;
  stop-syslog)
    [[ $# -eq 2 ]] || { usage; exit 2; }
    require_value IOS_DEVICE_UDID
    stop_syslog "$2"
    ;;
  -h|--help|help)
    usage
    ;;
  *)
    usage
    exit 2
    ;;
esac
