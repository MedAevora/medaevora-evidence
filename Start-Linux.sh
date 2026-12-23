#!/usr/bin/env bash
# MedAevora Evidence — One-click launcher for Linux (also invoked by Start-macOS.command).
# Run this file directly on Linux, or double-click "Start-macOS.command" on macOS.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

PORT="${MEDAEVORA_EVIDENCE_PORT:-8765}"
HOST="${MEDAEVORA_EVIDENCE_HOST:-127.0.0.1}"
URL="http://${HOST}:${PORT}/studio"
HEALTH_URL="http://${HOST}:${PORT}/api/health"
STAMP_FILE=".venv/.medaevora-req.sha256"

pause_on_error() {
  local code="${1:-1}"
  echo ""
  if [[ -t 0 ]]; then
    read -r -p "Press Enter to close / 按回车键关闭窗口..." _ || true
  fi
  exit "$code"
}

open_browser() {
  if command -v open >/dev/null 2>&1; then
    open "$1" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$1" >/dev/null 2>&1 || true
  else
    echo "Please open in your browser / 请在浏览器打开: $1"
  fi
}

echo "============================================================"
echo "  MedAevora Evidence  ·  Local Workbench Launcher"
echo "  本地医学循证与 Meta 分析工作台 · 一键启动服务"
echo "============================================================"
echo ""

# If the workbench is already running, simply open the browser.
if command -v curl >/dev/null 2>&1 && curl -fsS --max-time 2 "$HEALTH_URL" >/dev/null 2>&1; then
  echo "MedAevora Evidence is already running at: $URL"
  echo "服务已在运行，正在为你打开浏览器：$URL"
  open_browser "$URL"
  exit 0
fi

# Locate Python 3.10+ (prefer 3.12).
PY_BIN=""
for candidate in python3.12 python3.11 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
      PY_BIN="$(command -v "$candidate")"
      break
    fi
  fi
done

if [[ -z "$PY_BIN" ]]; then
  echo "[ERROR] Python 3.10 or newer was not found."
  echo "[错误] 未检测到 Python 3.10 及以上版本。"
  echo ""
  echo "Install options / 安装方式："
  echo "  - macOS:  brew install python@3.12   (or download from https://www.python.org/downloads/)"
  echo "  - Linux:  sudo apt install python3 python3-venv python3-pip"
  pause_on_error 1
fi

PY_VER="$("$PY_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')"
echo "Python: $PY_BIN ($PY_VER)"

# Create local virtual environment on first launch.
if [[ ! -x ".venv/bin/python" ]]; then
  echo ""
  echo "[1/3] Creating local environment (.venv) / 首次启动，正在创建本地环境 (.venv)..."
  if ! "$PY_BIN" -m venv .venv; then
    echo ""
    echo "[ERROR] Failed to create virtual environment."
    echo "[错误] 创建虚拟环境失败。Ubuntu/Debian 用户请先运行："
    echo "        sudo apt install python3-venv"
    pause_on_error 1
  fi
fi

# Install or refresh dependencies only when requirements.txt changes.
REQ_HASH="$(".venv/bin/python" -c 'import hashlib, pathlib; print(hashlib.sha256(pathlib.Path("requirements.txt").read_bytes()).hexdigest())')"
SAVED_HASH=""
if [[ -f "$STAMP_FILE" ]]; then
  SAVED_HASH="$(cat "$STAMP_FILE")"
fi

if [[ "$REQ_HASH" != "$SAVED_HASH" ]]; then
  echo ""
  echo "[2/3] Installing Python dependencies (first run may take 1-3 minutes)..."
  echo "[2/3] 正在安装依赖包（首次约需 1–3 分钟，请保持网络畅通）..."
  if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo ""
    echo "[ERROR] Dependency installation failed. Check your network and retry."
    echo "[错误] 依赖安装失败，请检查网络连接后重试。"
    pause_on_error 1
  fi
  printf '%s' "$REQ_HASH" > "$STAMP_FILE"
fi

if [[ "${MEDAEVORA_EVIDENCE_INSTALL_BROWSER:-${METASEARCH_INSTALL_BROWSER:-0}}" == "1" ]]; then
  echo "Installing Chromium for browser-assisted search..."
  .venv/bin/python -m playwright install chromium || pause_on_error 1
fi

echo ""
echo "[3/3] Starting MedAevora Evidence at: $URL"
echo "[3/3] 正在启动工作台，浏览器会自动打开：$URL"
echo "Keep this window open while using the app. Press Ctrl+C to stop."
echo "使用期间请勿关闭此窗口；按 Ctrl+C 可停止服务。"
echo ""

if ! .venv/bin/python -m medaevora_evidence studio serve --host "$HOST" --port "$PORT" "$@"; then
  pause_on_error $?
fi
