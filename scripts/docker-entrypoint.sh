#!/usr/bin/env bash
set -euo pipefail

export DISPLAY="${DISPLAY:-:99}"
export HOME="${HOME:-/root}"

mkdir -p "${HOME}/.metasearch" "${HOME}/MetaSearchProjects"

# Clean stale Chromium singleton locks from copied host profiles across restarts
find "${HOME}/.metasearch/profiles" -maxdepth 3 -name "Singleton*" -delete 2>/dev/null || true

export MEDAEVORA_EVIDENCE_WORKSPACE="${MEDAEVORA_EVIDENCE_WORKSPACE:-${METASEARCH_WORKSPACE:-${HOME}/MetaSearchProjects}}"

rm -f /tmp/.X99-lock /tmp/.X11-unix/X99
Xvfb :99 -screen 0 1440x960x24 -ac +extension RANDR >/tmp/xvfb.log 2>&1 &
for _ in $(seq 1 30); do
  if [ -S /tmp/.X11-unix/X99 ]; then
    break
  fi
  sleep 0.2
done

fluxbox >/tmp/fluxbox.log 2>&1 &
x11vnc -display :99 -forever -shared -rfbport "${MEDAEVORA_EVIDENCE_VNC_PORT:-${METASEARCH_VNC_PORT:-5900}}" -listen 127.0.0.1 -nopw -quiet >/tmp/x11vnc.log 2>&1 &

exec python3 -m medaevora_evidence studio serve \
  --host "${MEDAEVORA_EVIDENCE_HOST:-${METASEARCH_HOST:-0.0.0.0}}" \
  --port "${MEDAEVORA_EVIDENCE_PORT:-${METASEARCH_PORT:-8765}}" \
  --no-browser
