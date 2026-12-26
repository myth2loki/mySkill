#!/bin/zsh

set -euo pipefail

SCRIPT_DIR="${0:A:h}"
SKILL_DIR="${SCRIPT_DIR:h}"
CONFIG_FILE="${WDA_KNOWN_GOOD_FILE:-$SKILL_DIR/references/wda-known-good-runner.env}"
STATE_FILE="${WDA_PREFLIGHT_STATE_FILE:-${TMPDIR:-/tmp}/ios-device-verify-wda-pinned.env}"
WDA_LOCAL_PORT="${WDA_LOCAL_PORT:-8100}"
WDA_EXECUTION_TIME_ALLOWANCE="${WDA_EXECUTION_TIME_ALLOWANCE:-1800}"
WDA_ALLOW_CORE_DEVICE_RESTART="${WDA_ALLOW_CORE_DEVICE_RESTART:-1}"
WDA_AUTO_RENEW="${WDA_AUTO_RENEW:-1}"

usage() {
  cat <<'EOF'
usage:
  wda_preflight.sh check
  wda_preflight.sh start
  wda_preflight.sh renew
  wda_preflight.sh stop

environment:
  IOS_DEVICE_UDID        optional target physical-device UDID
  WDA_KNOWN_GOOD_FILE   override the pinned runner config
  WDA_PREFLIGHT_STATE_FILE
                         override the active-runner state file
  WDA_LOCAL_PORT         local port relayed to device WDA port 8100
  WDA_EXECUTION_TIME_ALLOWANCE
                         xcodebuild runner allowance in seconds
  WDA_ALLOW_CORE_DEVICE_RESTART
                         allow one per-user CoreDeviceService recovery (1/0)
  WDA_AUTO_RENEW         allow one automatic WDA profile renewal on start (1/0)

check validates the pinned runner, codesign identity, physical device,
stable USB data link, CoreDevice DDI/tunnel, Xcode destination, embedded
provisioning profile, and stale WDA processes.

start performs check, starts only the pinned runner, rejects install/runner
failures, probes reachable endpoints, and succeeds only when /status is ready.
If the pinned profile is expired or excludes the target device, start performs
at most one isolated Automatic Signing renewal before launching the candidate.

renew explicitly rebuilds and signs a candidate in a staging directory, proves
it through the normal install/readiness gate, then atomically updates the pin.
EOF
}

local_wda_url() {
  print -r -- "http://127.0.0.1:${WDA_LOCAL_PORT}"
}

port_is_available() {
  python3 - "$WDA_LOCAL_PORT" <<'PY'
import socket
import sys

sock = socket.socket()
try:
    sock.bind(("127.0.0.1", int(sys.argv[1])))
except OSError:
    raise SystemExit(1)
finally:
    sock.close()
PY
}

fail_stage() {
  local stage="$1"
  shift
  print -u2 -- "WDA_BOOTSTRAP_FAILED"
  print -u2 -- "gate: preflight"
  print -u2 -- "device: ${DEVICE_UDID:-unknown}"
  print -u2 -- "device_state: connection=${DEVICE_CONNECTION:-unknown} ddi=${DEVICE_DDI:-unknown} tunnel=${DEVICE_TUNNEL_STATE:-unknown}"
  print -u2 -- "stage: $stage"
  print -u2 -- "command: $*"
  print -u2 -- "product verification: not run"
  exit 1
}

fail_profile() {
  local stage="$1"
  local failure_class="$2"
  local action="$3"
  print -u2 -- "WDA_BOOTSTRAP_FAILED"
  print -u2 -- "gate: profile"
  print -u2 -- "device: ${DEVICE_UDID:-unknown}"
  print -u2 -- "stage: $stage"
  print -u2 -- "failure_class: $failure_class"
  print -u2 -- "profile: ${WDA_PROFILE_JSON:-unknown}"
  print -u2 -- "action: $action"
  print -u2 -- "product verification: not run"
  exit 1
}

[[ "$WDA_LOCAL_PORT" =~ ^[0-9]+$ ]] &&
  (( WDA_LOCAL_PORT >= 1 && WDA_LOCAL_PORT <= 65535 )) ||
  fail_stage transport "WDA_LOCAL_PORT must be between 1 and 65535: $WDA_LOCAL_PORT"
[[ "$WDA_EXECUTION_TIME_ALLOWANCE" =~ ^[0-9]+$ ]] ||
  fail_stage runner "WDA_EXECUTION_TIME_ALLOWANCE must be numeric: $WDA_EXECUTION_TIME_ALLOWANCE"

require_command() {
  command -v "$1" >/dev/null 2>&1 || fail_stage detect "missing command: $1"
}

require_tools() {
  require_command xcrun
  require_command xcodebuild
  require_command codesign
  require_command shasum
  require_command screen
  require_command curl
  require_command python3
  require_command rg
  require_command ioreg
}

file_sha256() {
  shasum -a 256 "$1" | awk '{print $1}'
}

verify_pinned_runner() {
  [[ -r "$CONFIG_FILE" ]] ||
    fail_stage install "missing pinned runner config: $CONFIG_FILE"
  source "$CONFIG_FILE"

  [[ -f "$WDA_XCTESTRUN" ]] ||
    fail_stage install "missing xctestrun: $WDA_XCTESTRUN"
  [[ -d "$WDA_RUNNER_APP" ]] ||
    fail_stage install "missing runner app: $WDA_RUNNER_APP"
  [[ -x "$WDA_RUNNER_APP/WebDriverAgentRunner-Runner" ]] ||
    fail_stage install "missing runner executable"
  [[ -d "$WDA_PROJECT" ]] ||
    fail_stage install "missing WDA project: $WDA_PROJECT"

  local actual_xctestrun_sha actual_runner_sha
  actual_xctestrun_sha="$(file_sha256 "$WDA_XCTESTRUN")"
  actual_runner_sha="$(file_sha256 "$WDA_RUNNER_APP/WebDriverAgentRunner-Runner")"

  [[ "$actual_xctestrun_sha" == "$WDA_XCTESTRUN_SHA256" ]] ||
    fail_stage install "xctestrun hash mismatch: $actual_xctestrun_sha"
  [[ "$actual_runner_sha" == "$WDA_RUNNER_EXECUTABLE_SHA256" ]] ||
    fail_stage install "runner executable hash mismatch: $actual_runner_sha"

  codesign --verify --deep --strict "$WDA_RUNNER_APP" >/dev/null 2>&1 ||
    fail_stage sign "codesign verification failed: $WDA_RUNNER_APP"

  local team_id
  team_id="$(
    codesign -dv --verbose=4 "$WDA_RUNNER_APP" 2>&1 |
      awk -F= '/^TeamIdentifier=/{print $2; exit}'
  )"
  [[ "$team_id" == "$WDA_EXPECTED_TEAM_ID" ]] ||
    fail_stage sign "unexpected WDA team: ${team_id:-missing}"
}

inspect_pinned_profile() {
  local output code
  set +e
  output="$(
    python3 "$SCRIPT_DIR/wda_runner_profile.py" inspect \
      --app "$WDA_RUNNER_APP" \
      --device "$DEVICE_UDID"
  )"
  code=$?
  set -e
  WDA_PROFILE_JSON="$output"
  return "$code"
}

fail_profile_from_code() {
  local code="$1"
  local action="$2"
  case "$code" in
    10)
      fail_profile sign WDA_PROVISIONING_PROFILE_EXPIRED "$action"
      ;;
    11)
      fail_profile sign WDA_DEVICE_NOT_PROVISIONED "$action"
      ;;
    *)
      fail_profile sign WDA_PROVISIONING_PROFILE_INVALID "$action"
      ;;
  esac
}

verify_pinned_profile() {
  local code=0
  inspect_pinned_profile || code=$?
  (( code == 0 )) ||
    fail_profile_from_code \
      "$code" \
      "run scripts/wda_preflight.sh start to attempt one isolated Automatic Signing renewal, or set WDA_AUTO_RENEW=0 to refuse renewal"
}

devices_json() {
  xcrun devicectl list devices --timeout 10 --json-output - 2>/dev/null
}

select_device() {
  local json selected
  json="$(devices_json)"
  selected="$(
    print -r -- "$json" |
      IOS_DEVICE_UDID="${IOS_DEVICE_UDID:-}" \
      python3 "$SCRIPT_DIR/select_ios_device.py"
  )" || fail_stage detect "no requested usable physical iPhone"

  IFS=$'\t' read -r \
    DEVICE_UDID \
    DEVICE_IDENTIFIER \
    DEVICE_NAME \
    DEVICE_REALITY \
    DEVICE_CONNECTION \
    DEVICE_DDI \
    DEVICE_BOOT \
    DEVICE_TUNNEL_STATE \
    DEVICE_TUNNEL_IP \
    DEVICE_TRANSPORT <<< "$selected"
}

coredevice_ready() {
  [[ "$DEVICE_REALITY" == "physical" ]] &&
    [[ "$DEVICE_CONNECTION" == "connected" ]] &&
    [[ "$DEVICE_DDI" == "true" ]] &&
    [[ "$DEVICE_TUNNEL_STATE" == "connected" ]] &&
    [[ -n "$DEVICE_TUNNEL_IP" ]]
}

usb_probe_snapshot() {
  local ioreg_hits usb_udids tidevice_conn output

  ioreg_hits="$(
    ioreg -p IOUSB -l -w 0 2>/dev/null |
      rg -c 'SupportsIPhoneOS' ||
      true
  )"
  ioreg_hits="${ioreg_hits:-0}"

  usb_udids=""
  if [[ -x "${WDA_USB_PROBE_TOOL:-}" ]]; then
    output="$("$WDA_USB_PROBE_TOOL" usbmux list --usb --simple 2>/dev/null || true)"
    usb_udids="$(
      print -r -- "$output" |
        python3 -c '
import json
import sys

try:
    values = json.load(sys.stdin)
except Exception:
    values = []
print(",".join(value for value in values if isinstance(value, str)))
'
    )"
  fi

  tidevice_conn="unknown"
  if [[ -x "${WDA_TIDEVICE_PROBE_TOOL:-}" ]]; then
    tidevice_conn="$(
      "$WDA_TIDEVICE_PROBE_TOOL" -u "$DEVICE_UDID" list --json 2>/dev/null |
        python3 -c '
import json
import sys

try:
    rows = json.load(sys.stdin)
except Exception:
    rows = []
if rows:
    print(rows[0].get("conn_type", "unknown"))
else:
    print("none")
'
    )"
  fi

  USB_IOREG_HITS="$ioreg_hits"
  USB_UDIDS="$usb_udids"
  USB_TIDEVICE_CONN="$tidevice_conn"

  [[ "$ioreg_hits" -gt 0 ]] &&
    [[ ",${usb_udids}," == *",${DEVICE_UDID},"* ]] &&
    [[ "$tidevice_conn" == "usb" ]]
}

fail_usb_data_link() {
  print -u2 -- "WDA_BOOTSTRAP_FAILED"
  print -u2 -- "gate: preflight"
  print -u2 -- "device: ${DEVICE_UDID:-unknown}"
  print -u2 -- "device_state: connection=${DEVICE_CONNECTION:-unknown} ddi=${DEVICE_DDI:-unknown} tunnel=${DEVICE_TUNNEL_STATE:-unknown}"
  print -u2 -- "stage: usb"
  print -u2 -- "failure_class: USB_DATA_LINK_ABSENT_OR_UNSTABLE"
  print -u2 -- "likely_cause: data cable is the first suspect; Mac/phone USB port remains possible"
  print -u2 -- "ioreg_supports_iphoneos_hits: ${USB_IOREG_HITS:-0}"
  print -u2 -- "usbmux_usb_udids: ${USB_UDIDS:-none}"
  print -u2 -- "tidevice_conn_type: ${USB_TIDEVICE_CONN:-unknown}"
  print -u2 -- "charging_hint: if the iPhone shows it is charging, only the power path is proven; the USB data path is still absent"
  print -u2 -- "action: replace with a known-good charging-and-data cable, connect directly to a Mac USB port, unlock/trust the iPhone, then rerun preflight"
  print -u2 -- "note: keep the same Mac port and replace only the cable first; software cannot distinguish a bad cable from a bad Mac or phone port in one observation"
  print -u2 -- "product verification: not run"
  exit 1
}

ensure_usb_data_link() {
  [[ -x "${WDA_USB_PROBE_TOOL:-}" ]] ||
    fail_stage usb "missing USB probe tool: ${WDA_USB_PROBE_TOOL:-unset}"
  [[ -x "${WDA_TIDEVICE_PROBE_TOOL:-}" ]] ||
    fail_stage usb "missing tidevice probe tool: ${WDA_TIDEVICE_PROBE_TOOL:-unset}"

  local attempt stable=0
  for attempt in {1..$WDA_USB_PROBE_ATTEMPTS}; do
    if usb_probe_snapshot; then
      (( stable += 1 ))
      if (( stable >= WDA_USB_STABLE_SAMPLES )); then
        return 0
      fi
    else
      stable=0
    fi
    sleep "$WDA_USB_PROBE_INTERVAL"
  done

  fail_usb_data_link
}

ensure_coredevice_ready() {
  select_device
  coredevice_ready && return 0

  local show_log
  show_log="${TMPDIR:-/tmp}/ios-device-verify-destinations-$(date +%Y%m%d-%H%M%S).log"
  refresh_destinations() {
    xcodebuild \
      -project "$WDA_PROJECT" \
      -scheme WebDriverAgentRunner \
      -showdestinations >"$show_log" 2>&1 || true
  }

  refresh_destinations

  # Xcode 27 calls the CoreDevice tunnel lazily. `devicectl list` can keep
  # reporting a stale disconnected state until a device service is opened.
  xcrun devicectl device info details \
    --device "$DEVICE_UDID" \
    --timeout 10 \
    --json-output /dev/null >/dev/null 2>&1 || true

  local i service_pids
  for i in {1..30}; do
    select_device
    coredevice_ready && {
      refresh_destinations
      rg -q "id:${DEVICE_UDID}" "$show_log" ||
        fail_stage detect "xcodebuild destination missing for $DEVICE_UDID"
      return 0
    }
    sleep 1
  done

  # A stale per-user CoreDeviceService can survive while all USB probes pass.
  # Restart it once, then require the full DDI/tunnel contract again.
  service_pids="$(pgrep -u "$(id -u)" -x CoreDeviceService || true)"
  if [[ "$WDA_ALLOW_CORE_DEVICE_RESTART" == "1" && -n "$service_pids" ]]; then
    kill -TERM ${(f)service_pids} 2>/dev/null || true
    sleep 3
    for i in {1..30}; do
      select_device
      coredevice_ready && {
        refresh_destinations
        rg -q "id:${DEVICE_UDID}" "$show_log" ||
          fail_stage detect "xcodebuild destination missing for $DEVICE_UDID"
        return 0
      }
      sleep 1
    done
  fi

  fail_stage detect "CoreDevice DDI/tunnel did not become ready after one CoreDeviceService recovery; log=$show_log"
}

active_state_value() {
  local key="$1"
  [[ -r "$STATE_FILE" ]] || return 1
  source "$STATE_FILE"
  print -r -- "${(P)key:-}"
}

status_ready() {
  local url="${1%/}" response
  response="$(curl -g -sS --max-time 3 "$url/status" 2>/dev/null)" || return 1
  JSON="$response" python3 - <<'PY'
import json
import os

data = json.loads(os.environ["JSON"])
value = data.get("value") if isinstance(data, dict) else None
ready = data.get("ready")
if ready is None and isinstance(value, dict):
    ready = value.get("ready")
raise SystemExit(0 if ready is True else 1)
PY
}

wait_status_ready() {
  local url="${1%/}" timeout="${2:-$WDA_READY_TIMEOUT}" started=$SECONDS
  while (( SECONDS - started <= timeout )); do
    if status_ready "$url"; then
      print -r -- "$url"
      return 0
    fi
    sleep 1
  done
  return 1
}

check_existing_state() {
  local screen_name runner_sha screens wda_url
  screen_name="$(active_state_value RUNNER_SCREEN_NAME || true)"
  runner_sha="$(active_state_value RUNNER_EXECUTABLE_SHA256 || true)"
  wda_url="$(active_state_value WDA_URL || true)"

  [[ -n "$screen_name" && -n "$wda_url" ]] || return 1
  [[ "$runner_sha" == "$WDA_RUNNER_EXECUTABLE_SHA256" ]] || return 1
  screens="$(screen -ls 2>/dev/null || true)"
  print -r -- "$screens" | rg -q "[.]${screen_name}[[:space:]]" || return 1
  wait_status_ready "$wda_url" 3 >/dev/null
}

check_stale_processes() {
  if check_existing_state; then
    return 0
  fi

  if [[ -n "${DEVICE_TUNNEL_IP:-}" ]] &&
    status_ready "http://[${DEVICE_TUNNEL_IP}]:8100" >/dev/null 2>&1; then
    fail_stage runner "untracked WDA is already ready on the CoreDevice tunnel"
  fi
  if status_ready "$(local_wda_url)" >/dev/null 2>&1; then
    fail_stage runner "untracked WDA is already ready on local port $WDA_LOCAL_PORT"
  fi

  local stale
  stale="$(
    pgrep -af 'xcodebuild.*test-without-building.*WebDriverAgent|devicectl diagnose.*WebDriverAgent' |
      rg "id=${DEVICE_UDID}" ||
      true
  )"
  [[ -z "$stale" ]] ||
    fail_stage runner "stale WDA/Xcode process detected: $stale"

  port_is_available ||
    fail_stage transport "local port $WDA_LOCAL_PORT is already in use"
}

check_preflight() {
  require_tools
  verify_pinned_runner
  select_device
  ensure_usb_data_link
  ensure_coredevice_ready
  check_stale_processes
  verify_pinned_profile

  print -r -- "WDA_PREFLIGHT_OK"
  print -r -- "device: $DEVICE_NAME / $DEVICE_UDID"
  print -r -- "usb_link: stable / $DEVICE_UDID"
  print -r -- "device_state: $DEVICE_CONNECTION / ddi=$DEVICE_DDI / tunnel=$DEVICE_TUNNEL_STATE"
  print -r -- "tunnel_ip: ${DEVICE_TUNNEL_IP:-none}"
  print -r -- "runner: $WDA_KNOWN_RUNNER_NAME"
  print -r -- "profile: $WDA_PROFILE_JSON"
  print -r -- "xctestrun: $WDA_XCTESTRUN"
  print -r -- "xctestrun_sha256: $WDA_XCTESTRUN_SHA256"
  print -r -- "runner_executable_sha256: $WDA_RUNNER_EXECUTABLE_SHA256"
}

stop_runner_screen() {
  local screen_name="$1"
  [[ -n "$screen_name" ]] || return 0
  screen -S "$screen_name" -X quit >/dev/null 2>&1 || true
}

stop_relay_screen() {
  local screen_name="$1"
  local target_udid="${DEVICE_UDID:-${IOS_DEVICE_UDID:-}}" port="${WDA_LOCAL_PORT:-}" pids

  if [[ -n "$screen_name" ]]; then
    screen -S "$screen_name" -X quit >/dev/null 2>&1 || true
  fi

  [[ -n "$target_udid" && -n "$port" ]] || return 0
  pids="$(
    pgrep -f "tidevice.*${target_udid}.*relay.*${port}.*8100" ||
      true
  )"
  if [[ -n "$pids" ]]; then
    kill -TERM ${(f)pids} 2>/dev/null || true
    sleep 0.5
    pids="$(
      pgrep -f "tidevice.*${target_udid}.*relay.*${port}.*8100" ||
        true
    )"
    [[ -z "$pids" ]] || kill -KILL ${(f)pids} 2>/dev/null || true
  fi
}

stop_matching_xcodebuild() {
  local target_udid="${DEVICE_UDID:-${IOS_DEVICE_UDID:-}}" pids
  [[ -n "$target_udid" ]] || return 0
  pids="$(
    pgrep -f "xcodebuild test-without-building.*${WDA_XCTESTRUN}" |
      while IFS= read -r pid; do
        if ps -p "$pid" -o command= 2>/dev/null |
          rg -q "id=${target_udid}"; then
          print -r -- "$pid"
        fi
      done ||
      true
  )"
  [[ -z "$pids" ]] || kill ${(f)pids} 2>/dev/null || true
}

write_state() {
  local screen_name="$1"
  local log_file="$2"
  local wda_url="$3"
  local relay_screen_name="$4"
  local relay_log="$5"
  cat >"$STATE_FILE" <<EOF
RUNNER_SCREEN_NAME='$screen_name'
RUNNER_LOG='$log_file'
WDA_URL='$wda_url'
RUNNER_EXECUTABLE_SHA256='$WDA_RUNNER_EXECUTABLE_SHA256'
XCTESTRUN_SHA256='$WDA_XCTESTRUN_SHA256'
RUNNER_APP='$WDA_RUNNER_APP'
TEAM_ID='$WDA_EXPECTED_TEAM_ID'
IOS_DEVICE_UDID='$DEVICE_UDID'
WDA_LOCAL_PORT='$WDA_LOCAL_PORT'
RELAY_SCREEN_NAME='$relay_screen_name'
RELAY_LOG='$relay_log'
EOF
}

start_preflight() {
  require_tools
  verify_pinned_runner
  select_device
  ensure_usb_data_link
  ensure_coredevice_ready
  check_stale_processes

  if check_existing_state; then
    local current_url
    current_url="$(active_state_value WDA_URL)"
    print -r -- "WDA_ALREADY_READY"
    print -r -- "WDA_URL=$current_url"
    return 0
  fi

  local profile_code=0
  inspect_pinned_profile || profile_code=$?
  if (( profile_code == 10 || profile_code == 11 )); then
    if [[ "$WDA_AUTO_RENEW" == "1" ]]; then
      print -r -- "WDA_PROFILE_RENEWAL_REQUIRED"
      print -r -- "profile: $WDA_PROFILE_JSON"
      export IOS_DEVICE_UDID="$DEVICE_UDID"
      WDA_AUTO_RENEW=0 "$SCRIPT_DIR/wda_renew.sh" renew
      return $?
    fi
    fail_profile_from_code \
      "$profile_code" \
      "WDA_AUTO_RENEW=0; run scripts/wda_preflight.sh renew without that override to rebuild and validate a renewed runner"
  elif (( profile_code != 0 )); then
    fail_profile_from_code \
      "$profile_code" \
      "inspect $WDA_RUNNER_APP/embedded.mobileprovision and rebuild the pinned runner"
  fi

  local stamp screen_name log_file relay_screen_name relay_log i response server_url candidate
  stamp="$(date +%Y%m%d-%H%M%S)"
  screen_name="ios-wda-pinned-$stamp-$$"
  relay_screen_name="ios-wda-relay-$stamp-$$"
  log_file="${TMPDIR:-/tmp}/ios-wda-pinned-$stamp-$$.log"
  relay_log="${TMPDIR:-/tmp}/ios-wda-relay-$stamp-$$.log"

  if [[ -x "${WDA_TIDEVICE_PROBE_TOOL:-}" ]]; then
    screen -dmS "$relay_screen_name" bash -lc "
      '$WDA_TIDEVICE_PROBE_TOOL' -u '$DEVICE_UDID' relay '$WDA_LOCAL_PORT' 8100 \
        > '$relay_log' 2>&1
    "
  fi

  screen -dmS "$screen_name" bash -lc "
    xcodebuild test-without-building \
      -xctestrun '$WDA_XCTESTRUN' \
      -destination 'platform=iOS,id=$DEVICE_UDID,arch=$WDA_RUNNER_ARCH' \
      -derivedDataPath '$WDA_DERIVED_DATA' \
      -test-timeouts-enabled YES \
      -default-test-execution-time-allowance '$WDA_EXECUTION_TIME_ALLOWANCE' \
      > '$log_file' 2>&1
  "

  for i in {1..$WDA_START_TIMEOUT}; do
    if rg -q 'MIInstallerErrorDomain|无法安装.*WebDriverAgentRunner-Runner|0xe8008011|0xe8008012' "$log_file" 2>/dev/null; then
      stop_runner_screen "$screen_name"
      stop_relay_screen "$relay_screen_name"
      stop_matching_xcodebuild
      if [[ "$WDA_AUTO_RENEW" == "1" ]]; then
        export IOS_DEVICE_UDID="$DEVICE_UDID"
        WDA_AUTO_RENEW=0 "$SCRIPT_DIR/wda_renew.sh" renew
        return $?
      fi
      fail_stage install "device rejected pinned WDA install; log=$log_file"
    fi
    if rg -q 'Exiting due to IDE disconnection|TEST EXECUTE FAILED|Testing failed:' "$log_file" 2>/dev/null; then
      stop_runner_screen "$screen_name"
      stop_relay_screen "$relay_screen_name"
      stop_matching_xcodebuild
      fail_stage runner "pinned WDA runner disconnected; log=$log_file"
    fi

    candidate="http://[${DEVICE_TUNNEL_IP}]:8100"
    if wait_status_ready "$candidate" 1 >/dev/null; then
      write_state "$screen_name" "$log_file" "$candidate" "$relay_screen_name" "$relay_log"
      print -r -- "WDA_PREFLIGHT_OK"
      print -r -- "device: $DEVICE_NAME / $DEVICE_UDID"
      print -r -- "runner: $WDA_KNOWN_RUNNER_NAME"
      print -r -- "WDA_URL=$candidate"
      print -r -- "runner_log=$log_file"
      return 0
    fi

    candidate="$(local_wda_url)"
    if status_ready "$candidate" >/dev/null 2>&1; then
      write_state "$screen_name" "$log_file" "$candidate" "$relay_screen_name" "$relay_log"
      print -r -- "WDA_PREFLIGHT_OK"
      print -r -- "device: $DEVICE_NAME / $DEVICE_UDID"
      print -r -- "runner: $WDA_KNOWN_RUNNER_NAME"
      print -r -- "WDA_URL=$candidate"
      print -r -- "runner_log=$log_file"
      return 0
    fi

    if rg -q 'ServerURLHere' "$log_file" 2>/dev/null; then
      server_url="$(
        rg -o 'ServerURLHere->[^<]+' "$log_file" |
          tail -1 |
          sed 's/^ServerURLHere->//'
      )"
      if [[ -n "$server_url" ]] && wait_status_ready "$server_url" 1 >/dev/null; then
        write_state "$screen_name" "$log_file" "$server_url" "$relay_screen_name" "$relay_log"
        print -r -- "WDA_PREFLIGHT_OK"
        print -r -- "device: $DEVICE_NAME / $DEVICE_UDID"
        print -r -- "runner: $WDA_KNOWN_RUNNER_NAME"
        print -r -- "WDA_URL=$server_url"
        print -r -- "runner_log=$log_file"
        return 0
      fi
    fi
    sleep 1
  done

  stop_runner_screen "$screen_name"
  stop_relay_screen "$relay_screen_name"
  stop_matching_xcodebuild
  fail_stage ready "WDA did not become ready; log=$log_file"
}

renew_preflight() {
  require_tools
  verify_pinned_runner
  select_device
  ensure_usb_data_link
  ensure_coredevice_ready
  check_stale_processes
  export IOS_DEVICE_UDID="$DEVICE_UDID"
  WDA_AUTO_RENEW=0 "$SCRIPT_DIR/wda_renew.sh" renew
}

stop_preflight() {
  if [[ ! -r "$STATE_FILE" ]]; then
    print "no pinned WDA runner state"
    return 0
  fi

  [[ -r "$CONFIG_FILE" ]] ||
    fail_stage install "missing pinned runner config: $CONFIG_FILE"
  source "$CONFIG_FILE"
  source "$STATE_FILE"
  stop_runner_screen "${RUNNER_SCREEN_NAME:-}"
  stop_relay_screen "${RELAY_SCREEN_NAME:-}"
  stop_matching_xcodebuild
  rm -f "$STATE_FILE"
  print "stopped pinned WDA runner"
}

command="${1:-}"
case "$command" in
  -h|--help|help)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    usage
    ;;
  check)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    check_preflight
    ;;
  start)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    start_preflight
    ;;
  renew)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    renew_preflight
    ;;
  stop)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    stop_preflight
    ;;
  *)
    usage
    exit 2
    ;;
esac
