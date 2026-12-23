#!/usr/bin/env bash
# macOS double-click launcher for MedAevora Evidence.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec bash "$SCRIPT_DIR/Start MedAevora Evidence.sh" "$@"
