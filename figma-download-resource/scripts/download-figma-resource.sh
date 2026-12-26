#!/usr/bin/env bash
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FIGMA_URL=""
OUT_DIR=""
RESOURCE_NAME=""
NODE_ID=""
KIWI_WAIT="35"
FORCE="0"
SCENE_FILE=""

usage() {
  cat <<'EOF'
Usage:
  download-figma-resource.sh <figma-url> --out <resource-dir> [options]

Options:
  --node <id>       Figma node id, for example 823-8718. Defaults to URL node-id.
  --name <name>     Output basename. Defaults to node-<node-id>.
  --wait <seconds>  figma-kiwi capture wait. Defaults to 35.
  --scene <path>    Use an existing full scenegraph.json instead of live figma-kiwi.
                    The scene must contain the requested node. Chrome UI export is
                    still used for the actual PNG download.
  --force           Replace files in an existing resource directory.
  -h, --help        Show this help.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --out)
      OUT_DIR="${2:-}"
      shift 2
      ;;
    --node)
      NODE_ID="${2:-}"
      shift 2
      ;;
    --name)
      RESOURCE_NAME="${2:-}"
      shift 2
      ;;
    --wait)
      KIWI_WAIT="${2:-}"
      shift 2
      ;;
    --scene)
      SCENE_FILE="${2:-}"
      shift 2
      ;;
    --force)
      FORCE="1"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      printf 'Unknown option: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
    *)
      if [[ -n "$FIGMA_URL" ]]; then
        printf 'Unexpected argument: %s\n' "$1" >&2
        exit 2
      fi
      FIGMA_URL="$1"
      shift
      ;;
  esac
done

if [[ -z "$FIGMA_URL" || -z "$OUT_DIR" ]]; then
  usage >&2
  exit 2
fi

if [[ -z "$NODE_ID" ]]; then
  NODE_ID="$(printf '%s' "$FIGMA_URL" | sed -nE 's/.*[?&]node-id=([^&#]+).*/\1/p')"
fi

if [[ -z "$NODE_ID" ]]; then
  printf 'Missing --node and no node-id found in URL.\n' >&2
  exit 2
fi

if [[ -n "$SCENE_FILE" && ! -f "$SCENE_FILE" ]]; then
  printf 'Scene file does not exist: %s\n' "$SCENE_FILE" >&2
  exit 2
fi

NODE_ID="${NODE_ID//:/-}"
if [[ -z "$RESOURCE_NAME" ]]; then
  RESOURCE_NAME="node-${NODE_ID}"
fi

node_bin="${FIGMA_NODE_BIN:-}"
if [[ -z "$node_bin" ]]; then
  for candidate in \
    "$HOME/.nvm/versions/node/v22.22.2/bin/node" \
    "$(command -v node 2>/dev/null || true)" \
    /opt/homebrew/bin/node \
    /usr/local/bin/node; do
    if [[ -n "$candidate" && -x "$candidate" ]] && "$candidate" -e '
      const [major, minor] = process.versions.node.split(".").map(Number);
      process.exit(major > 22 || (major === 22 && minor >= 15) ? 0 : 1);
    '; then
      node_bin="$candidate"
      break
    fi
  done
fi

if [[ -z "$node_bin" ]]; then
  printf 'Node.js v22.15+ is required for figma-kiwi.\n' >&2
  exit 3
fi

browser_use_bin="${BROWSER_USE_BIN:-}"
if [[ -z "$browser_use_bin" ]]; then
  for candidate in \
    "$(command -v browser-use 2>/dev/null || true)" \
    /opt/homebrew/bin/browser-use \
    /usr/local/bin/browser-use; do
    if [[ -n "$candidate" && -x "$candidate" ]]; then
      browser_use_bin="$candidate"
      break
    fi
  done
fi

if [[ -z "$browser_use_bin" ]]; then
  printf 'browser-use is required but was not found.\n' >&2
  exit 3
fi

if [[ -e "$OUT_DIR" && "$FORCE" != "1" ]]; then
  printf 'Output already exists: %s\n' "$OUT_DIR" >&2
  printf 'Choose a new directory or pass --force explicitly.\n' >&2
  exit 4
fi

work_dir="$(mktemp -d "${TMPDIR:-/tmp}/figma-download-resource.XXXXXX")"
consent_pid=""
consent_stdout="$work_dir/chrome-consent.stdout"
consent_stderr="$work_dir/chrome-consent.stderr"

cleanup() {
  if [[ -n "$consent_pid" ]] && kill -0 "$consent_pid" >/dev/null 2>&1; then
    kill -TERM "$consent_pid" >/dev/null 2>&1 || true
    wait "$consent_pid" >/dev/null 2>&1 || true
  fi
  rm -rf "$work_dir"
}
trap cleanup EXIT

kiwi_out="$work_dir/kiwi"
if [[ -n "$SCENE_FILE" ]]; then
  mkdir -p "$kiwi_out"
  cp "$SCENE_FILE" "$kiwi_out/scenegraph.json"
  printf '{"status":"PASS","source":"provided-scene"}\n' > "$kiwi_out/coverage.json"
else
  "$node_bin" "$HOME/.codex/skills/figma-kiwi/scripts/figma-kiwi.mjs" \
    "$FIGMA_URL" \
    --node "$NODE_ID" \
    --out "$kiwi_out" \
    --tree \
    --wait "$KIWI_WAIT"
fi

python3 "$SKILL_DIR/scripts/validate_kiwi_dump.py" \
  "$kiwi_out" \
  "$NODE_ID"

export FIGMA_URL
export FIGMA_NODE_ID="$NODE_ID"
export FIGMA_EXPORT_WORKDIR="$work_dir/downloads"
export FIGMA_EXPORT_RESULT="$work_dir/download-result.json"
export FIGMA_RUNTIME_SCRIPT="$SKILL_DIR/scripts/figma_export_runtime.py"

mkdir -p "$FIGMA_EXPORT_WORKDIR"

bash "$HOME/.codex/skills/figma-kiwi/scripts/allow-chrome-remote-debugging.sh" \
  --wait-ms 16000 \
  >"$consent_stdout" \
  2>"$consent_stderr" &
consent_pid="$!"

set +e
"$browser_use_bin" <<'PY'
import os

runtime_path = os.environ["FIGMA_RUNTIME_SCRIPT"]
with open(runtime_path, "r", encoding="utf-8") as runtime_file:
    code = compile(runtime_file.read(), runtime_path, "exec")
exec(code, globals())
PY
browser_use_status="$?"
set -e

for _ in {1..20}; do
  if ! kill -0 "$consent_pid" >/dev/null 2>&1; then
    break
  fi
  sleep 0.1
done

if kill -0 "$consent_pid" >/dev/null 2>&1; then
  kill -TERM "$consent_pid" >/dev/null 2>&1 || true
fi
wait "$consent_pid" >/dev/null 2>&1 || true
consent_pid=""

if grep -q 'CHROME_REMOTE_DEBUG_CONSENT=clicked' "$consent_stdout" 2>/dev/null; then
  printf 'Chrome remote-debugging consent clicked during resource export.\n'
elif grep -q 'CHROME_REMOTE_DEBUG_CONSENT=clicked_unconfirmed' "$consent_stdout" 2>/dev/null; then
  printf 'Chrome remote-debugging consent click was not confirmed.\n' >&2
elif grep -q 'CHROME_REMOTE_DEBUG_CONSENT=accessibility_denied' "$consent_stdout" 2>/dev/null; then
  printf 'Chrome remote-debugging consent automation needs macOS Accessibility permission.\n' >&2
fi

if [[ "$browser_use_status" != "0" ]]; then
  if [[ -s "$consent_stderr" ]]; then
    cat "$consent_stderr" >&2
  fi
  exit "$browser_use_status"
fi

python3 "$SKILL_DIR/scripts/finalize_download.py" \
  --scene "$kiwi_out/scenegraph.json" \
  --result "$FIGMA_EXPORT_RESULT" \
  --out "$OUT_DIR" \
  --name "$RESOURCE_NAME" \
  --node "$NODE_ID" \
  --url "$FIGMA_URL" \
  $([[ "$FORCE" == "1" ]] && printf '%s' '--force')

printf 'Downloaded Figma resources to %s\n' "$OUT_DIR"
