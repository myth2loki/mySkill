#!/usr/bin/env bash
# 只读核对鸿蒙真机是否具备加载目标本地 QRN/Metro bundle 的条件，并证明 bundle 内容。
# 不启动、不重启、不杀掉任何 QRN/Metro server；不修改设备配置。
#
# 退出码：
#   0  PASS    设备在线 + Metro 可用 + 设备可达 + bundle 下载成功 + marker 命中
#   2  BLOCKED 环境不满足（设备离线 / Metro 未监听 / 设备不可达 / bundle 下载失败）
#   3  FAIL    环境满足但 bundle 中没有目标 marker（跑的不是当前代码）
#   4  USAGE   参数错误
set -uo pipefail

HDC_BIN="${HDC_BIN:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc}"
SERIAL=""
HOST=""
PORT="8111"
MARKER=""
OUT_DIR=""
STRICT=0
BUNDLE_QUERY="platform=harmony&dev=true&minify=false"
HILOG_PATTERN='#RNOH_JS|JSPackagerClient|QRNInstanceManager|\[QP\]|RNOHError|JSApplicationError'

usage() {
  cat <<'EOF'
usage: verify_harmony_qrn_source.sh --serial <hdc serial> --host <metro host> --marker <source-only marker> [options]

  --port <port>        Metro 端口，默认 8111
  --out <dir>          证据输出目录，默认 /tmp/harmony-qrn-source-<serial>
  --strict             额外要求设备侧已存在到 Metro 的 ESTABLISHED 连接且 hilog 命中，否则判 FAIL
  --bundle-query <q>   bundle 查询串，默认 "platform=harmony&dev=true&minify=false"
  --hilog-pattern <p>  hilog 过滤正则
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --serial) SERIAL="${2:-}"; shift 2 ;;
    --host) HOST="${2:-}"; shift 2 ;;
    --port) PORT="${2:-}"; shift 2 ;;
    --marker) MARKER="${2:-}"; shift 2 ;;
    --out) OUT_DIR="${2:-}"; shift 2 ;;
    --bundle-query) BUNDLE_QUERY="${2:-}"; shift 2 ;;
    --hilog-pattern) HILOG_PATTERN="${2:-}"; shift 2 ;;
    --strict) STRICT=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[USAGE] unknown arg: $1" >&2; usage >&2; exit 4 ;;
  esac
done

if [ -z "$SERIAL" ] || [ -z "$HOST" ] || [ -z "$MARKER" ]; then
  echo "[USAGE] --serial / --host / --marker 必填" >&2
  usage >&2
  exit 4
fi

[ -n "$OUT_DIR" ] || OUT_DIR="/tmp/harmony-qrn-source-$SERIAL"
mkdir -p "$OUT_DIR"

BLOCKED=0
FAILED=0

note() { printf '%s\n' "$*"; }
ok() { printf '[PASS] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*"; }
bad() { printf '[FAIL] %s\n' "$*"; FAILED=1; }
block() { printf '[BLOCKED] %s\n' "$*"; BLOCKED=1; }

note "== hos-device-verify: QRN/Metro 来源核对 =="
note "serial=$SERIAL host=$HOST port=$PORT marker=$MARKER out=$OUT_DIR"

if [ ! -x "$HDC_BIN" ]; then
  block "hdc 不存在或不可执行: ${HDC_BIN} (可用 HDC_BIN 覆盖)"
fi

# 1. 设备在线
if [ -x "$HDC_BIN" ]; then
  TARGETS="$("$HDC_BIN" list targets 2>&1 || true)"
  if printf '%s' "$TARGETS" | rg -q -F "$SERIAL"; then
    ok "设备在线: $SERIAL"
  else
    block "设备不在 hdc list targets 中: $SERIAL"
  fi
  MODEL="$("$HDC_BIN" -t "$SERIAL" shell param get const.product.model 2>/dev/null | tr -d '\r' || true)"
  OSVER="$("$HDC_BIN" -t "$SERIAL" shell param get const.ohos.fullname 2>/dev/null | tr -d '\r' || true)"
  note "[INFO] model=$MODEL os=$OSVER"
  DEVICE_IP="$("$HDC_BIN" -t "$SERIAL" shell ifconfig 2>/dev/null | rg -A2 'wlan0' | rg -o 'inet addr:[0-9.]+' | head -1 | sed 's/inet addr://' || true)"
  note "[INFO] device_ip=${DEVICE_IP:-unknown}"
fi

# 2. Metro 监听与 /status（只读，不启动）
LISTEN="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null | head -5 || true)"
if [ -n "$LISTEN" ]; then
  ok "端口 $PORT 已有监听进程（复用既有 server，不新建）"
  printf '%s\n' "$LISTEN" | sed 's/^/[INFO] /'
  METRO_PID="$(printf '%s' "$LISTEN" | awk 'NR==2 {print $2}' || true)"
  if [ -n "${METRO_PID:-}" ]; then
    METRO_CWD="$(lsof -a -p "$METRO_PID" -d cwd -Fn 2>/dev/null | rg '^n/' | head -1 | sed 's/^n//' || true)"
    note "[INFO] metro_pid=$METRO_PID metro_cwd=${METRO_CWD:-unknown}"
  fi
else
  block "端口 $PORT 没有监听进程；禁止自行启动 server，请让用户启动既有 QRN/Metro"
fi

STATUS="$(curl -fsS --max-time 5 "http://$HOST:$PORT/status" 2>/dev/null || true)"
if printf '%s' "$STATUS" | rg -q 'packager-status:running'; then
  ok "Metro /status = packager-status:running (http://$HOST:$PORT)"
else
  block "Metro /status 不可用: http://$HOST:$PORT/status -> '${STATUS:-<empty>}'"
fi

# 3. 设备侧可达性（本机 toybox 无 curl/wget/nc，只能 ICMP）
if [ -x "$HDC_BIN" ] && [ "$BLOCKED" -eq 0 ]; then
  PING_OUT="$("$HDC_BIN" -t "$SERIAL" shell "ping -c 2 -W 2 $HOST" 2>&1 || true)"
  if printf '%s' "$PING_OUT" | rg -q ' 0% packet loss'; then
    ok "设备 -> $HOST ICMP 可达（注意：ICMP 不证明端口可达）"
  else
    block "设备无法 ping 通 ${HOST}: BLOCKED: Harmony device cannot reach Metro origin"
    printf '%s\n' "$PING_OUT" | tail -3 | sed 's/^/[INFO] /'
  fi
  PROBE_TOOLS="$("$HDC_BIN" -t "$SERIAL" shell 'for c in curl wget nc; do command -v $c || true; done' 2>/dev/null | tr -d '\r' || true)"
  if [ -z "$PROBE_TOOLS" ]; then
    note "[INFO] 设备侧无 curl/wget/nc，端口可达性只能在页面启动后用 netstat/lsof 证明"
  else
    note "[INFO] 设备侧可用探测工具: $(printf '%s' "$PROBE_TOOLS" | tr '\n' ' ')"
  fi
fi

# 4. bundle 下载 + SHA-256 + marker
BUNDLE_URL="http://$HOST:$PORT/index.bundle?$BUNDLE_QUERY"
BUNDLE_FILE="$OUT_DIR/bundle.js"
HTTP_CODE="$(curl -sS --max-time 180 -o "$BUNDLE_FILE" -w '%{http_code}' "$BUNDLE_URL" 2>/dev/null || true)"
[ -n "$HTTP_CODE" ] || HTTP_CODE="000"
if [ "$HTTP_CODE" = "200" ] && [ -s "$BUNDLE_FILE" ]; then
  SHA="$(shasum -a 256 "$BUNDLE_FILE" | awk '{print $1}')"
  SIZE="$(wc -c < "$BUNDLE_FILE" | tr -d ' ')"
  ok "bundle 下载成功 http=$HTTP_CODE size=$SIZE sha256=$SHA"
  note "[INFO] bundle_url=$BUNDLE_URL"
  MARKER_HITS="$(rg -c -F -- "$MARKER" "$BUNDLE_FILE" 2>/dev/null || echo 0)"
  MARKER_HITS="$(printf '%s' "$MARKER_HITS" | head -1)"
  if [ "${MARKER_HITS:-0}" -gt 0 ] 2>/dev/null; then
    ok "bundle 命中源码 marker '$MARKER' x$MARKER_HITS"
  else
    bad "bundle 未命中源码 marker '$MARKER'：当前 Metro 产物不是目标代码"
  fi
else
  block "bundle 下载失败 http=$HTTP_CODE url=$BUNDLE_URL"
fi

# 5. 设备侧连接与 hilog 证据（页面已打开时才有）
if [ -x "$HDC_BIN" ] && [ "$BLOCKED" -eq 0 ]; then
  NETSTAT="$("$HDC_BIN" -t "$SERIAL" shell 'netstat -tn' 2>/dev/null | tr -d '\r' || true)"
  CONN_HITS="$(printf '%s\n' "$NETSTAT" | rg -c "$HOST:$PORT" || echo 0)"
  CONN_HITS="$(printf '%s' "$CONN_HITS" | head -1)"
  if [ "${CONN_HITS:-0}" -gt 0 ] 2>/dev/null; then
    ok "设备侧 netstat 存在到 $HOST:$PORT 的连接 x$CONN_HITS"
    printf '%s\n' "$NETSTAT" | rg "$HOST:$PORT" | sed 's/^/[INFO] /'
  else
    warn "设备侧 netstat 未见 $HOST:$PORT 连接（页面可能尚未打开或已断开）"
    [ "$STRICT" -eq 1 ] && bad "--strict：缺少设备侧 ESTABLISHED 连接证据"
  fi
  MAC_CONN="$(lsof -nP -iTCP:"$PORT" 2>/dev/null | rg -F "${DEVICE_IP:-__none__}" || true)"
  if [ -n "$MAC_CONN" ] && [ -n "${DEVICE_IP:-}" ]; then
    ok "Mac 侧 lsof 存在来自设备 IP $DEVICE_IP 的连接"
    printf '%s\n' "$MAC_CONN" | sed 's/^/[INFO] /'
  else
    warn "Mac 侧 lsof 未见来自设备 IP 的连接"
    [ "$STRICT" -eq 1 ] && bad "--strict：缺少 Mac 侧设备连接证据"
  fi
  HILOG="$("$HDC_BIN" -t "$SERIAL" shell hilog -x 2>/dev/null | rg "$HILOG_PATTERN" || true)"
  HILOG_HITS="$(printf '%s\n' "$HILOG" | rg -c '.' || echo 0)"
  HILOG_HITS="$(printf '%s' "$HILOG_HITS" | head -1)"
  if [ "${HILOG_HITS:-0}" -gt 0 ] 2>/dev/null; then
    ok "hilog 命中 QRN/RNOH 关键字 x$HILOG_HITS"
    printf '%s\n' "$HILOG" | tail -20 | sed 's/^/[INFO] /'
  else
    warn "hilog 未命中 QRN/RNOH 关键字 (${HILOG_PATTERN})"
    [ "$STRICT" -eq 1 ] && bad "--strict：缺少 hilog 执行证据"
  fi
  printf '%s\n' "$HILOG" > "$OUT_DIR/hilog-qrn.txt" 2>/dev/null || true
fi

note "== 结论 =="
if [ "$BLOCKED" -eq 1 ]; then
  note "BLOCKED：环境不满足，禁止自行启动 server 或改端口，回报缺什么"
  exit 2
fi
if [ "$FAILED" -eq 1 ]; then
  note "FAIL：环境满足但来源证据不成立，不得据此截图冒充本地代码"
  exit 3
fi
note "PASS：设备/Metro/可达性/bundle marker 均成立；页面级证据仍需 marker 可见或 hilog 命中"
note "证据目录: $OUT_DIR"
exit 0
