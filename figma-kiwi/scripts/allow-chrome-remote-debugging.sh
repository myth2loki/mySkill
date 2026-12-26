#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SWIFT_SOURCE="$SCRIPT_DIR/allow-chrome-remote-debugging.swift"

if [[ "$(uname -s)" != "Darwin" ]]; then
  printf 'Chrome consent automation is only supported on macOS.\n' >&2
  exit 3
fi

if ! command -v xcrun >/dev/null 2>&1; then
  printf 'xcrun is required to run the Chrome consent automation.\n' >&2
  exit 3
fi

exec xcrun swift "$SWIFT_SOURCE" "$@"
