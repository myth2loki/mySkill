#!/bin/zsh

set -euo pipefail

SOURCE_DIR=${0:A:h}
ROOT="$(mktemp -d "${TMPDIR:-/tmp}/ios-enter-test.XXXXXX")"
cleanup() {
  if [[ -r "$ROOT/syslog.log.pid" ]]; then
    kill "$(<"$ROOT/syslog.log.pid")" 2>/dev/null || true
  fi
  rm -rf "$ROOT"
}
trap cleanup EXIT

cp "$SOURCE_DIR/ios_enter.sh" "$ROOT/ios_enter.sh"

cat > "$ROOT/ios_wda.sh" <<'EOF'
#!/bin/zsh
set -euo pipefail
case "${1:-}" in
  status)
    print "wda-status" >> "$TEST_EVENTS"
    print '{"value":{"ready":true}}'
    ;;
  close)
    print "wda-close" >> "$TEST_EVENTS"
    ;;
  session)
    print "wda-session" >> "$TEST_EVENTS"
    print "FAKE-SESSION"
    ;;
  app)
    print "wda-app" >> "$TEST_EVENTS"
    print '{"value":{"bundleId":"com.example.app"}}'
    ;;
  *)
    print -u2 "unexpected ios_wda.sh call: $*"
    exit 1
    ;;
esac
EOF

cat > "$ROOT/ios_device.sh" <<'EOF'
#!/bin/zsh
set -euo pipefail
case "${1:-}" in
  launch)
    print "device-launch ${2:-}" >> "$TEST_EVENTS"
    ;;
  open)
    print "device-open ${2:-}" >> "$TEST_EVENTS"
    ;;
  wait-text)
    print "device-wait-text ${2:-}" >> "$TEST_EVENTS"
    ;;
  *)
    print -u2 "unexpected ios_device.sh call: $*"
    exit 1
    ;;
esac
EOF

cat > "$ROOT/tidevice" <<'EOF'
#!/bin/zsh
set -euo pipefail
print "syslog-start $*" >> "$TEST_EVENTS"
print "FAKE_SYSLOG_READY"
while true; do
  sleep 1
done
EOF

chmod +x "$ROOT/ios_enter.sh" "$ROOT/ios_wda.sh" "$ROOT/ios_device.sh" "$ROOT/tidevice"

export TEST_EVENTS="$ROOT/events.log"
export IOS_DEVICE_UDID="00008160-TEST"
export IOS_BUNDLE_ID="com.example.app"
export WDA_URL="http://127.0.0.1:8100"
export IOS_SYSLOG_TOOL="$ROOT/tidevice"
export IOS_SYSLOG_READY_TIMEOUT=2

enter="$ROOT/ios_enter.sh"
log="$ROOT/syslog.log"
url="qunariphone://react/open?pageName=Example"

"$enter" enter "$url" "$log" "目标文案" 3 "$ROOT/screen.png" > "$ROOT/first.out"

expected_events=$'wda-status\nwda-close\ndevice-launch com.example.app\nwda-session\nwda-app\nsyslog-start -u 00008160-TEST syslog\ndevice-open qunariphone://react/open?pageName=Example\ndevice-wait-text 目标文案'
actual_events="$(<"$ROOT/events.log")"
[[ "$actual_events" == "$expected_events" ]] || {
  print -u2 "unexpected event order"
  print -r -- "$actual_events"
  exit 1
}

first_output="$(<"$ROOT/first.out")"
[[ "$first_output" == *"[IOS_ENTERED]"* ]] || {
  print -u2 "missing IOS_ENTERED output"
  exit 1
}
[[ "$first_output" == *"[SYSLOG] pid="*" offset="* ]] || {
  print -u2 "missing syslog offset output"
  exit 1
}

"$enter" enter "$url" "$log" "目标文案" 3 "$ROOT/screen2.png" > "$ROOT/second.out"
syslog_starts="$(grep -c '^syslog-start ' "$ROOT/events.log")"
[[ "$syslog_starts" -eq 1 ]] || {
  print -u2 "expected syslog reuse, starts=$syslog_starts"
  exit 1
}

pid="$(<"$log.pid")"
"$enter" stop-syslog "$log" > "$ROOT/stop.out"
[[ ! -r "$log.pid" ]] || {
  print -u2 "pid file was not removed"
  exit 1
}
if kill -0 "$pid" 2>/dev/null; then
  print -u2 "syslog process still alive: $pid"
  exit 1
fi

: > "$ROOT/events.log"
if (
  unset WDA_URL
  export WDA_PREFLIGHT_STATE_FILE="$ROOT/missing-wda.env"
  "$enter" enter "$url" "$ROOT/bad-syslog.log"
) > "$ROOT/missing-wda.out" 2>&1; then
  print -u2 "expected missing pinned WDA state to fail"
  exit 1
fi
grep -q "WDA_URL_MISSING" "$ROOT/missing-wda.out" || {
  print -u2 "missing WDA_URL_MISSING diagnostic"
  exit 1
}
[[ ! -s "$ROOT/events.log" ]] || {
  print -u2 "device or WDA was touched before the WDA state gate"
  exit 1
}

print "[PASS] ios_enter fixed order, syslog offset, reuse, cleanup and WDA state gate"
