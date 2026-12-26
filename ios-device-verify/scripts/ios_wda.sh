#!/bin/zsh

set -euo pipefail

WDA_URL="${WDA_URL:-http://127.0.0.1:8100}"
WDA_URL="${WDA_URL%/}"
WDA_HTTP_TIMEOUT="${WDA_HTTP_TIMEOUT:-15}"
IOS_BUNDLE_ID="${IOS_BUNDLE_ID:-${SIDU_IOS_BUNDLE_ID:-}}"

usage() {
  cat <<'EOF'
usage:
  ios_wda.sh status
  ios_wda.sh wait-ready [TIMEOUT_SECONDS]
  ios_wda.sh session
  ios_wda.sh close
  ios_wda.sh app
  ios_wda.sh window
  ios_wda.sh source [json|xml] [OUTPUT]
  ios_wda.sh tap X Y
  ios_wda.sh tap-hold X Y [DURATION_SECONDS]
  ios_wda.sh swipe X1 Y1 X2 Y2 [DURATION_SECONDS]
  ios_wda.sh type TEXT
  ios_wda.sh press home|volumeUp|volumeDown
  ios_wda.sh request METHOD PATH [JSON_BODY]

environment:
  WDA_URL             WDA base URL, default http://127.0.0.1:8100
  WDA_HTTP_TIMEOUT    curl timeout in seconds, default 15
  IOS_BUNDLE_ID       target app bundle ID, required to create a session
  WDA_SESSION_ID      optional existing session ID
  WDA_SESSION_FILE    optional session cache path

coordinates are integer UIKit points, not screenshot pixels or normalized values.
EOF
}

die() {
  print -u2 -- "$*"
  exit 1
}

require_tools() {
  command -v curl >/dev/null 2>&1 || die "curl is required"
  command -v python3 >/dev/null 2>&1 || die "python3 is required"
  command -v shasum >/dev/null 2>&1 || die "shasum is required"
}

validate_url() {
  [[ "$WDA_URL" == http://* || "$WDA_URL" == https://* ]] ||
    die "WDA_URL must start with http:// or https://"
}

curl_request() {
  local method="$1"
  local endpoint="$2"
  local body="${3:-}"
  local response
  local -a args

  args=(
    curl
    -g
    -sS
    --fail-with-body
    --max-time "$WDA_HTTP_TIMEOUT"
    -X "$method"
    "$WDA_URL$endpoint"
    -H "Accept: application/json"
  )
  if [[ -n "$body" ]]; then
    args+=(
      -H "Content-Type: application/json"
      --data-binary "$body"
    )
  fi

  if response="$("${args[@]}")"; then
    print -r -- "$response"
    return 0
  fi

  print -u2 -- "$response"
  return 1
}

session_file_for() {
  local bundle="${1:-default}"
  local key state_fingerprint=""
  if [[ -n "${WDA_PREFLIGHT_STATE_FILE:-}" &&
        -r "${WDA_PREFLIGHT_STATE_FILE:-}" ]]; then
    state_fingerprint="$(
      shasum -a 256 "$WDA_PREFLIGHT_STATE_FILE" | cut -c1-16
    )"
  fi
  key="$(
    print -rn -- \
      "$WDA_URL|$bundle|${IOS_SESSION_ID:-}|${WDA_PREFLIGHT_STATE_FILE:-}|$state_fingerprint" |
      shasum -a 256 |
      cut -c1-16
  )"
  print -r -- "${WDA_SESSION_FILE:-${TMPDIR:-/tmp}/ios-device-verify-wda-$key.session}"
}

current_session() {
  local file
  file="$(session_file_for "${IOS_BUNDLE_ID:-default}")"

  if [[ -n "${WDA_SESSION_ID:-}" ]]; then
    print -r -- "$WDA_SESSION_ID"
  elif [[ -s "$file" ]]; then
    cat "$file"
  fi
}

session_id_from_response() {
  local response="$1"
  JSON="$response" python3 - <<'PY'
import json
import os

data = json.loads(os.environ["JSON"])
value = data.get("value")
session_id = data.get("sessionId")
if not session_id and isinstance(value, dict):
    session_id = value.get("sessionId")
if not session_id and isinstance(value, dict):
    capabilities = value.get("capabilities")
    if isinstance(capabilities, dict):
        session_id = capabilities.get("sessionId")
if not session_id:
    raise SystemExit(1)
print(session_id)
PY
}

create_session() {
  local bundle="${1:-$IOS_BUNDLE_ID}"
  local payload response session_id file

  [[ -n "$bundle" ]] || die "Set IOS_BUNDLE_ID or pass BUNDLE_ID to create a WDA session"
  payload="$(
    python3 - "$bundle" <<'PY'
import json
import sys

capabilities = {
    "alwaysMatch": {
        "bundleId": sys.argv[1],
        "arguments": [],
        "environment": {},
        "shouldWaitForQuiescence": False,
    },
    "useNativeCachingStrategy": True,
}
print(json.dumps({
    "capabilities": capabilities,
    "desiredCapabilities": capabilities["alwaysMatch"],
}, ensure_ascii=False, separators=(",", ":")))
PY
  )"
  response="$(curl_request POST /session "$payload")"
  session_id="$(session_id_from_response "$response")" ||
    die "WDA did not return a session ID: $response"

  file="$(session_file_for "$bundle")"
  print -rn -- "$session_id" > "$file"
  print -r -- "$session_id"
}

ensure_session() {
  local session_id
  session_id="$(current_session)"
  if [[ -n "$session_id" ]]; then
    print -r -- "$session_id"
    return 0
  fi
  create_session "${1:-}"
}

session_request() {
  local method="$1"
  local endpoint="$2"
  local body="${3:-}"
  local session_id response file

  session_id="$(ensure_session)"
  file="$(session_file_for "${IOS_BUNDLE_ID:-default}")"

  if response="$(curl_request "$method" "/session/$session_id$endpoint" "$body" 2>&1)"; then
    print -r -- "$response"
    return 0
  fi

  if [[ "$response" == *"invalid session id"* ||
        "$response" == *"Session does not exist"* ||
        "$response" == *"session is not active"* ]]; then
    rm -f "$file"
    session_id="$(create_session)"
    print -rn -- "$session_id" > "$file"
    if response="$(curl_request "$method" "/session/$session_id$endpoint" "$body" 2>&1)"; then
      print -r -- "$response"
      return 0
    fi
  fi

  print -u2 -- "$response"
  return 1
}

is_number() {
  [[ "$1" =~ ^-?[0-9]+([.][0-9]+)?$ ]]
}

is_coordinate() {
  [[ "$1" =~ ^[0-9]+$ ]]
}

wait_ready() {
  local timeout="${1:-120}"
  local started=$SECONDS
  local response ready

  while (( SECONDS - started <= timeout )); do
    if response="$(curl -g -sS --max-time 2 "$WDA_URL/status" 2>/dev/null)"; then
      ready="$(
        JSON="$response" python3 - <<'PY'
import json
import os

data = json.loads(os.environ["JSON"])
value = data.get("value") if isinstance(data, dict) else None
ready = data.get("ready")
if ready is None and isinstance(value, dict):
    ready = value.get("ready")
print("true" if ready is True else "false")
PY
      )"
      if [[ "$ready" == "true" ]]; then
        print -r -- "$response"
        print "ready elapsed=$((SECONDS - started))s url=$WDA_URL"
        return 0
      fi
    fi
    sleep 0.5
  done

  die "WDA was not ready within ${timeout}s at $WDA_URL"
}

command="${1:-}"
case "$command" in
  -h|--help|help)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    usage
    ;;
  status)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    require_tools
    validate_url
    curl_request GET /status
    ;;
  wait-ready)
    [[ $# -le 2 ]] || { usage; exit 2; }
    require_tools
    validate_url
    wait_ready "${2:-120}"
    ;;
  session)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    require_tools
    validate_url
    create_session
    ;;
  close)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    require_tools
    validate_url
    session_id="$(current_session)"
    if [[ -z "$session_id" ]]; then
      print "no active WDA session"
      exit 0
    fi
    curl_request DELETE "/session/$session_id" >/dev/null || true
    rm -f "$(session_file_for "${IOS_BUNDLE_ID:-default}")"
    print "closed session $session_id"
    ;;
  app)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    require_tools
    validate_url
    session_request GET /wda/activeAppInfo
    ;;
  window)
    [[ $# -eq 1 ]] || { usage; exit 2; }
    require_tools
    validate_url
    session_request GET /window/size
    ;;
  source)
    [[ $# -le 3 ]] || { usage; exit 2; }
    require_tools
    validate_url
    format="${2:-json}"
    [[ "$format" == "json" || "$format" == "xml" ]] ||
      die "source format must be json or xml"
    response="$(session_request GET "/source?format=$format")"
    if [[ -n "${3:-}" ]]; then
      print -rn -- "$response" > "$3"
      print -r -- "$3"
    else
      print -r -- "$response"
    fi
    ;;
  tap)
    [[ $# -eq 3 ]] || { usage; exit 2; }
    require_tools
    validate_url
    is_coordinate "$2" && is_coordinate "$3" ||
      die "tap coordinates must be integer UIKit points"
    session_request POST /wda/tap "{\"x\":$2,\"y\":$3}"
    ;;
  tap-hold)
    [[ $# -ge 3 && $# -le 4 ]] || { usage; exit 2; }
    require_tools
    validate_url
    is_coordinate "$2" && is_coordinate "$3" ||
      die "tap-hold coordinates must be integer UIKit points"
    duration="${4:-1.0}"
    is_number "$duration" || die "tap-hold duration must be numeric"
    session_request POST /wda/touchAndHold \
      "{\"x\":$2,\"y\":$3,\"duration\":$duration}"
    ;;
  swipe)
    [[ $# -ge 5 && $# -le 6 ]] || { usage; exit 2; }
    require_tools
    validate_url
    is_coordinate "$2" && is_coordinate "$3" &&
      is_coordinate "$4" && is_coordinate "$5" ||
      die "swipe coordinates must be integer UIKit points"
    duration="${6:-0.3}"
    is_number "$duration" || die "swipe duration must be numeric"
    session_request POST /wda/dragfromtoforduration \
      "{\"fromX\":$2,\"fromY\":$3,\"toX\":$4,\"toY\":$5,\"duration\":$duration}"
    ;;
  type)
    [[ $# -eq 2 ]] || { usage; exit 2; }
    require_tools
    validate_url
    payload="$(
      python3 - "$2" <<'PY'
import json
import sys

print(json.dumps({"value": list(sys.argv[1])}, ensure_ascii=False, separators=(",", ":")))
PY
    )"
    session_request POST /wda/keys "$payload"
    ;;
  press)
    [[ $# -eq 2 ]] || { usage; exit 2; }
    require_tools
    validate_url
    [[ "$2" == "home" || "$2" == "volumeUp" || "$2" == "volumeDown" ]] ||
      die "press name must be home, volumeUp, or volumeDown"
    session_request POST /wda/pressButton "{\"name\":\"$2\"}"
    ;;
  request)
    [[ $# -ge 3 && $# -le 4 ]] || { usage; exit 2; }
    require_tools
    validate_url
    method="${2:u}"
    if [[ "${3:-}" == /* ]]; then
      endpoint="$3"
    else
      endpoint="/$3"
    fi
    curl_request "$method" "$endpoint" "${4:-}"
    ;;
  *)
    usage
    exit 2
    ;;
esac
