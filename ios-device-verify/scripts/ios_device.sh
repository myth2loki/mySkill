#!/bin/zsh

set -euo pipefail

SCRIPT_DIR=${0:A:h}
OCR_SOURCE="$SCRIPT_DIR/vision_ocr.swift"
OCR_BIN="${IOS_OCR_BIN:-${TMPDIR:-/tmp}/ios_device_verify_vision_ocr}"
OCR_MAX_WIDTH="${IOS_OCR_MAX_WIDTH:-750}"
OCR_LOCK_FILE="${TMPDIR:-/tmp}/ios_device_verify_vision_ocr.lock"

usage() {
  cat <<'EOF'
usage:
  ios_device.sh devices
  ios_device.sh lan-ip
  ios_device.sh apps
  ios_device.sh install APP_PATH
  ios_device.sh launch [BUNDLE_ID]
  ios_device.sh restart [BUNDLE_ID]
  ios_device.sh launch-env JSON [BUNDLE_ID]
  ios_device.sh open URL
  ios_device.sh capture OUTPUT
  ios_device.sh ocr IMAGE
  ios_device.sh wait-text EXPECTED [TIMEOUT_SECONDS] [SCREENSHOT]
  ios_device.sh open-wait URL EXPECTED [TIMEOUT_SECONDS] [SCREENSHOT]
  ios_device.sh restart-open-wait URL EXPECTED [TIMEOUT_SECONDS] [SCREENSHOT]
  ios_device.sh kill PID
  ios_device.sh crash-list [SEARCH]
  ios_device.sh crash-copy REMOTE_PATH LOCAL_FILE

environment:
  IOS_DEVICE_UDID   physical-device identifier; autodetected when possible
  IOS_BUNDLE_ID     default app bundle identifier
  IOS_OCR_MAX_WIDTH OCR resize width, default 750
  IOS_OCR_BIN       optional precompiled OCR binary path
EOF
}

resolve_udid() {
  local explicit="${IOS_DEVICE_UDID:-${SIDU_IOS_UDID:-}}"
  if [[ -n "$explicit" ]]; then
    print -r -- "$explicit"
    return
  fi

  local udid
  udid="$(
    xcrun devicectl list devices \
      --json-output - \
      --omit-deprecated-fields-in-json 2>/dev/null |
      python3 -c '
import json
import sys

try:
    data = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)

devices = data.get("result", {}).get("devices", [])
physical = []
for item in devices:
    props = item.get("properties", {})
    hardware = props.get("hardware", {})
    connection = props.get("connection", {})
    state = props.get("state", {})
    if hardware.get("reality") != "physical":
        continue
    identifier = hardware.get("udid") or item.get("identifier")
    if not identifier:
        continue
    score = 2 if connection.get("state") == "connected" else 1
    if state.get("bootState") == "booted":
        score += 1
    physical.append((score, identifier))

physical.sort(key=lambda item: item[0], reverse=True)
if physical:
    print(physical[0][1])
'
  )"

  if [[ -z "$udid" ]]; then
    print -u2 "No physical iOS device found. Set IOS_DEVICE_UDID."
    return 1
  fi
  print -r -- "$udid"
}

device_udid() {
  local udid
  udid="$(resolve_udid)"
  print -r -- "$udid"
}

resolve_bundle() {
  local bundle_id="${1:-${IOS_BUNDLE_ID:-${SIDU_IOS_BUNDLE_ID:-}}}"
  if [[ -z "$bundle_id" ]]; then
    print -u2 "Missing bundle ID. Set IOS_BUNDLE_ID or pass it explicitly."
    return 1
  fi
  print -r -- "$bundle_id"
}

ensure_ocr() {
  if [[ ! -x "$OCR_BIN" || "$OCR_SOURCE" -nt "$OCR_BIN" ]]; then
    swiftc -O "$OCR_SOURCE" -o "$OCR_BIN"
  fi
}

capture() {
  local output="$1"
  xcrun devicectl device capture screenshot \
    --device "$(device_udid)" \
    --destination "$output" >/dev/null
}

ocr_image() {
  local image="$1"
  while ! /usr/bin/shlock -f "$OCR_LOCK_FILE" -p $$; do
    sleep 0.1
  done

  ensure_ocr
  "$OCR_BIN" --max-width "$OCR_MAX_WIDTH" "$image"
  local code=$?
  rm -f "$OCR_LOCK_FILE"
  return $code
}

open_url() {
  xcrun devicectl device process openURL \
    --device "$(device_udid)" \
    "$1" >/dev/null
}

launch_app() {
  local bundle_id
  bundle_id="$(resolve_bundle "${1:-}")"
  xcrun devicectl device process launch \
    --device "$(device_udid)" \
    --terminate-existing \
    "$bundle_id" >/dev/null
}

launch_with_environment() {
  local environment_json="$1"
  local bundle_id
  bundle_id="$(resolve_bundle "${2:-}")"
  xcrun devicectl device process launch \
    --device "$(device_udid)" \
    --terminate-existing \
    -e "$environment_json" \
    "$bundle_id" >/dev/null
}

wait_for_text() {
  local expected="$1"
  local timeout="${2:-20}"
  local screenshot="${3:-/tmp/ios-device-verify-wait.png}"
  local started=$SECONDS
  local result=""

  while (( SECONDS - started <= timeout )); do
    capture "$screenshot"
    result="$(ocr_image "$screenshot")"
    if [[ "$result" == *"$expected"* ]]; then
      print "matched=$expected elapsed=$((SECONDS - started))s screenshot=$screenshot"
      return 0
    fi
    sleep 0.4
  done

  print -u2 "timed out after ${timeout}s waiting for: $expected"
  print -u2 "$result"
  return 1
}

first_lan_ip() {
  local interface address
  for interface in en0 en1 en2 en3 en4 en5 en6 en7 en8; do
    address="$(ipconfig getifaddr "$interface" 2>/dev/null || true)"
    if [[ -n "$address" ]]; then
      print "$interface $address"
      return 0
    fi
  done
  print -u2 "No active en* LAN address found."
  return 1
}

command="${1:-}"
case "$command" in
  devices)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    xcrun devicectl list devices -v
    ;;
  lan-ip)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    first_lan_ip
    ;;
  apps)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    xcrun devicectl device info apps --device "$(device_udid)"
    ;;
  install)
    [[ $# -eq 2 ]] || { usage; exit 2; }
    xcrun devicectl device install app \
      --device "$(device_udid)" \
      "$2"
    ;;
  launch|restart)
    [[ $# -le 2 ]] || { usage; exit 2; }
    launch_app "${2:-}"
    ;;
  launch-env)
    [[ $# -ge 2 && $# -le 3 ]] || { usage; exit 2; }
    launch_with_environment "$2" "${3:-}"
    ;;
  open)
    [[ $# -eq 2 ]] || { usage; exit 2; }
    open_url "$2"
    ;;
  capture)
    [[ $# -eq 2 ]] || { usage; exit 2; }
    capture "$2"
    print "$2"
    ;;
  ocr)
    [[ $# -eq 2 ]] || { usage; exit 2; }
    ocr_image "$2"
    ;;
  wait-text)
    [[ $# -ge 2 && $# -le 4 ]] || { usage; exit 2; }
    wait_for_text "$2" "${3:-20}" "${4:-/tmp/ios-device-verify-wait.png}"
    ;;
  open-wait)
    [[ $# -ge 3 && $# -le 5 ]] || { usage; exit 2; }
    open_url "$2"
    wait_for_text "$3" "${4:-20}" "${5:-/tmp/ios-device-verify-open-wait.png}"
    ;;
  restart-open-wait)
    [[ $# -ge 3 && $# -le 5 ]] || { usage; exit 2; }
    launch_app
    sleep 1
    open_url "$2"
    wait_for_text "$3" "${4:-20}" "${5:-/tmp/ios-device-verify-restart-wait.png}"
    ;;
  kill)
    [[ $# -eq 2 ]] || { usage; exit 2; }
    xcrun devicectl device process signal \
      --device "$(device_udid)" \
      --pid "$2" \
      --signal 9
    ;;
  crash-list)
    [[ $# -le 2 ]] || { usage; exit 2; }
    if [[ -n "${2:-}" ]]; then
      xcrun devicectl device info files \
        --device "$(device_udid)" \
        --domain-type systemCrashLogs \
        -s "$2"
    else
      xcrun devicectl device info files \
        --device "$(device_udid)" \
        --domain-type systemCrashLogs
    fi
    ;;
  crash-copy)
    [[ $# -eq 3 ]] || { usage; exit 2; }
    xcrun devicectl device copy from \
      --device "$(device_udid)" \
      --domain-type systemCrashLogs \
      --source "$2" \
      --destination "$3"
    ;;
  *)
    usage
    exit 2
    ;;
esac
