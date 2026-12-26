#!/bin/zsh

set -euo pipefail

SCRIPT_DIR="${0:A:h}"
SKILL_DIR="${SCRIPT_DIR:h}"
CONFIG_FILE="${WDA_KNOWN_GOOD_FILE:-$SKILL_DIR/references/wda-known-good-runner.env}"
STATE_FILE="${WDA_PREFLIGHT_STATE_FILE:-${TMPDIR:-/tmp}/ios-device-verify-wda-pinned.env}"

usage() {
  cat <<'EOF'
usage:
  wda_renew.sh renew

Rebuild the pinned WDA runner in an isolated staging directory with Automatic
Signing, install and prove it through wda_preflight.sh, then atomically promote
the verified runner into the pinned runner config.

Required:
  IOS_DEVICE_UDID  target physical-device UDID
EOF
}

fail_renewal() {
  local stage="$1"
  local code="$2"
  shift 2
  print -u2 -- "$code"
  print -u2 -- "device: ${DEVICE_UDID:-unknown}"
  print -u2 -- "stage: $stage"
  print -u2 -- "detail: $*"
  print -u2 -- "product verification: not run"
  exit 1
}

[[ "${1:-}" == "renew" && $# -eq 1 ]] || {
  usage >&2
  exit 2
}
[[ -r "$CONFIG_FILE" ]] ||
  fail_renewal sign WDA_RENEWAL_FAILED "missing pinned runner config: $CONFIG_FILE"

source "$CONFIG_FILE"

DEVICE_UDID="${IOS_DEVICE_UDID:-}"
[[ -n "$DEVICE_UDID" ]] ||
  fail_renewal sign WDA_RENEWAL_FAILED "IOS_DEVICE_UDID is required"

for command in xcodebuild codesign shasum rg python3; do
  command -v "$command" >/dev/null 2>&1 ||
    fail_renewal sign WDA_RENEWAL_FAILED "missing command: $command"
done

[[ -d "$WDA_PROJECT" ]] ||
  fail_renewal sign WDA_RENEWAL_FAILED "missing WDA project: $WDA_PROJECT"
[[ -n "${WDA_BUILD_PRODUCT_BUNDLE_IDENTIFIER:-}" ]] ||
  fail_renewal sign WDA_RENEWAL_FAILED \
    "missing WDA_BUILD_PRODUCT_BUNDLE_IDENTIFIER in $CONFIG_FILE"

renew_build_timeout="${WDA_RENEW_BUILD_TIMEOUT:-600}"
[[ "$renew_build_timeout" =~ ^[0-9]+$ ]] &&
  (( renew_build_timeout > 0 )) ||
  fail_renewal sign WDA_RENEWAL_FAILED \
    "WDA_RENEW_BUILD_TIMEOUT must be a positive integer"

stamp="$(date +%Y%m%d-%H%M%S)"
renew_root="${WDA_RENEW_ROOT:-${WDA_DERIVED_DATA:h}/renewed}"
stage_dir="$renew_root/$stamp-$$"
build_log="${TMPDIR:-/tmp}/ios-wda-renew-$stamp-$$.log"
candidate_config="$stage_dir/known-good-runner.env"

mkdir -p "$stage_dir"

print -r -- "WDA_RENEWAL_STARTED"
print -r -- "device: $DEVICE_UDID"
print -r -- "project: $WDA_PROJECT"
print -r -- "team: $WDA_EXPECTED_TEAM_ID"
print -r -- "bundle_setting: $WDA_BUILD_PRODUCT_BUNDLE_IDENTIFIER"
print -r -- "staging_derived_data: $stage_dir"
print -r -- "build_log: $build_log"
print -r -- "build_timeout_seconds: $renew_build_timeout"

build_rc=0
python3 - "$renew_build_timeout" "$build_log" \
  xcodebuild build-for-testing \
  -project "$WDA_PROJECT" \
  -scheme WebDriverAgentRunner \
  -configuration Debug \
  -destination "platform=iOS,id=$DEVICE_UDID,arch=$WDA_RUNNER_ARCH" \
  -destination-timeout 60 \
  -derivedDataPath "$stage_dir" \
  DEVELOPMENT_TEAM="$WDA_EXPECTED_TEAM_ID" \
  PRODUCT_BUNDLE_IDENTIFIER="$WDA_BUILD_PRODUCT_BUNDLE_IDENTIFIER" \
  CODE_SIGN_STYLE=Automatic \
  GCC_TREAT_WARNINGS_AS_ERRORS=NO \
  -allowProvisioningUpdates \
  -allowProvisioningDeviceRegistration \
  <<'PY' || build_rc=$?
import subprocess
import sys

timeout = int(sys.argv[1])
log_path = sys.argv[2]
command = sys.argv[3:]
with open(log_path, "wb") as log:
    try:
        completed = subprocess.run(
            command,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        log.write(
            f"xcodebuild timed out after {timeout} seconds\n".encode("utf-8")
        )
        raise SystemExit(124)
raise SystemExit(completed.returncode)
PY

if (( build_rc != 0 )); then
  if (( build_rc == 124 )); then
    fail_renewal sign WDA_RENEWAL_TIMED_OUT \
      "xcodebuild did not finish within ${renew_build_timeout}s; log=$build_log"
  fi
  if rg -qi \
    'No Accounts|not signed in|sign in|authenticate|authentication|two-factor|2FA|Developer Portal|account.*credential' \
    "$build_log"; then
    fail_renewal sign WDA_RENEWAL_NEEDS_USER_AUTHORIZATION \
      "xcodebuild could not renew signing automatically; open Xcode Settings > Accounts, reauthenticate the existing Apple ID, then rerun wda_preflight.sh renew; log=$build_log"
  fi
  fail_renewal sign WDA_RENEWAL_FAILED \
    "xcodebuild build-for-testing failed; log=$build_log"
fi

xctestruns=("$stage_dir/Build/Products"/WebDriverAgentRunner_iphoneos*-arm64.xctestrun(N))
(( ${#xctestruns[@]} == 1 )) ||
  fail_renewal install WDA_RENEWAL_FAILED \
    "expected one generated arm64 xctestrun, found ${#xctestruns[@]}; staging=$stage_dir"

xctestrun="$xctestruns[1]"
runner_app="$stage_dir/Build/Products/Debug-iphoneos/WebDriverAgentRunner-Runner.app"
runner_binary="$runner_app/WebDriverAgentRunner-Runner"

[[ -f "$xctestrun" ]] ||
  fail_renewal install WDA_RENEWAL_FAILED "generated xctestrun is missing: $xctestrun"
[[ -x "$runner_binary" ]] ||
  fail_renewal install WDA_RENEWAL_FAILED "generated runner executable is missing: $runner_binary"

profile_json="$(
  python3 "$SCRIPT_DIR/wda_runner_profile.py" inspect \
    --app "$runner_app" \
    --device "$DEVICE_UDID"
)" || profile_code=$?
profile_code="${profile_code:-0}"
if (( profile_code != 0 )); then
  if (( profile_code == 10 || profile_code == 11 )); then
    fail_renewal sign WDA_RENEWAL_FAILED \
      "generated profile is still unusable ($profile_json)"
  fi
  fail_renewal sign WDA_RENEWAL_FAILED \
    "generated profile could not be inspected ($profile_json)"
fi

codesign --verify --deep --strict "$runner_app" >/dev/null 2>&1 ||
  fail_renewal sign WDA_RENEWAL_FAILED "generated runner failed codesign verification"

team_id="$(
  codesign -dv --verbose=4 "$runner_app" 2>&1 |
    awk -F= '/^TeamIdentifier=/{print $2; exit}'
)"
[[ "$team_id" == "$WDA_EXPECTED_TEAM_ID" ]] ||
  fail_renewal sign WDA_RENEWAL_FAILED \
    "generated runner team mismatch: ${team_id:-missing}"

xctestrun_sha="$(shasum -a 256 "$xctestrun" | awk '{print $1}')"
runner_sha="$(shasum -a 256 "$runner_binary" | awk '{print $1}')"
profile_expires_at="$(
  print -r -- "$profile_json" |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["expires_at"])'
)"
new_runner_name="WebDriverAgent appium renewed $stamp"

{
  print -r -- "WDA_KNOWN_RUNNER_NAME=${(q)new_runner_name}"
  print -r -- "WDA_XCTESTRUN=${(q)xctestrun}"
  print -r -- "WDA_XCTESTRUN_SHA256=${(q)xctestrun_sha}"
  print -r -- "WDA_RUNNER_APP=${(q)runner_app}"
  print -r -- "WDA_RUNNER_EXECUTABLE_SHA256=${(q)runner_sha}"
  print -r -- "WDA_DERIVED_DATA=${(q)stage_dir}"
  print -r -- "WDA_PROJECT=${(q)WDA_PROJECT}"
  print -r -- "WDA_EXPECTED_TEAM_ID=${(q)WDA_EXPECTED_TEAM_ID}"
  print -r -- "WDA_RUNNER_ARCH=${(q)WDA_RUNNER_ARCH}"
  print -r -- "WDA_START_TIMEOUT=${(q)WDA_START_TIMEOUT}"
  print -r -- "WDA_READY_TIMEOUT=${(q)WDA_READY_TIMEOUT}"
  print -r -- "WDA_USB_PROBE_TOOL=${(q)WDA_USB_PROBE_TOOL}"
  print -r -- "WDA_TIDEVICE_PROBE_TOOL=${(q)WDA_TIDEVICE_PROBE_TOOL}"
  print -r -- "WDA_USB_PROBE_ATTEMPTS=${(q)WDA_USB_PROBE_ATTEMPTS}"
  print -r -- "WDA_USB_STABLE_SAMPLES=${(q)WDA_USB_STABLE_SAMPLES}"
  print -r -- "WDA_USB_PROBE_INTERVAL=${(q)WDA_USB_PROBE_INTERVAL}"
  print -r -- "WDA_BUILD_PRODUCT_BUNDLE_IDENTIFIER=${(q)WDA_BUILD_PRODUCT_BUNDLE_IDENTIFIER}"
  print -r -- "WDA_RENEW_BUILD_TIMEOUT=${(q)renew_build_timeout}"
  print -r -- "WDA_PROVISIONING_EXPIRES_AT=${(q)profile_expires_at}"
} >"$candidate_config"

# The new runner is locally verified. Stop only the previously tracked runner
# before proving the candidate through the normal WDA readiness gate.
WDA_KNOWN_GOOD_FILE="$CONFIG_FILE" \
WDA_PREFLIGHT_STATE_FILE="$STATE_FILE" \
"$SCRIPT_DIR/wda_preflight.sh" stop >/dev/null 2>&1 || true

if ! WDA_KNOWN_GOOD_FILE="$candidate_config" \
  WDA_PREFLIGHT_STATE_FILE="$STATE_FILE" \
  WDA_AUTO_RENEW=0 \
  IOS_DEVICE_UDID="$DEVICE_UDID" \
  "$SCRIPT_DIR/wda_preflight.sh" start; then
  fail_renewal install WDA_RENEWAL_NOT_ACTIVATED \
    "renewed runner passed local signing checks but did not pass the install/readiness gate; previous pin was preserved; staging=$stage_dir"
fi

promote_tmp="${CONFIG_FILE}.tmp.$$"
if ! cp "$candidate_config" "$promote_tmp" ||
  ! mv "$promote_tmp" "$CONFIG_FILE"; then
  rm -f "$promote_tmp"
  fail_renewal install WDA_RENEWAL_NOT_ACTIVATED \
    "candidate reached ready=true but the pinned config could not be promoted atomically; config=$CONFIG_FILE"
fi

print -r -- "WDA_RENEWAL_ACTIVATED"
print -r -- "device: $DEVICE_UDID"
print -r -- "xctestrun: $xctestrun"
print -r -- "xctestrun_sha256: $xctestrun_sha"
print -r -- "runner_executable_sha256: $runner_sha"
print -r -- "profile_expires_at: $profile_expires_at"
print -r -- "config: $CONFIG_FILE"
print -r -- "staging_derived_data: $stage_dir"
