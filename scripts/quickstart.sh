#!/usr/bin/env bash
# Launch from a local checkout. The existing macOS and Windows launchers are also supported.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
if [[ "${MEDAEVORA_EVIDENCE_INSTALL_BROWSER:-${METASEARCH_INSTALL_BROWSER:-0}}" == 1 ]]; then
  .venv/bin/python -m playwright install chromium
fi
exec .venv/bin/python -m medaevora_evidence studio serve "$@"
