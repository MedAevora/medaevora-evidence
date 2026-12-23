@echo off
chcp 65001 >nul
setlocal EnableExtensions

cd /d "%~dp0"

if not defined MEDAEVORA_EVIDENCE_PORT set "MEDAEVORA_EVIDENCE_PORT=8765"
if not defined MEDAEVORA_EVIDENCE_HOST set "MEDAEVORA_EVIDENCE_HOST=127.0.0.1"

set "PORT=%MEDAEVORA_EVIDENCE_PORT%"
set "HOST=%MEDAEVORA_EVIDENCE_HOST%"
set "URL=http://%HOST%:%PORT%/studio"
set "HEALTH_URL=http://%HOST%:%PORT%/api/health"
set "STAMP_FILE=.venv\.medaevora-req.sha256"

echo ============================================================
echo   MedAevora Evidence  -  Local Workbench Launcher (Windows)
echo   Local medical evidence synthesis workbench - One-click start
echo ============================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 '%HEALTH_URL%'; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1" >nul 2>&1
if "%ERRORLEVEL%"=="0" (
  echo MedAevora Evidence is already running at: %URL%
  echo Opening your browser...
  start "" "%URL%"
  exit /b 0
)

set "PY_CMD="
for %%C in ("py -3.12" "py -3.11" "py -3.10" "py -3" "python") do (
  if not defined PY_CMD (
    %%~C -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=%%~C"
  )
)

if not defined PY_CMD (
  echo [ERROR] Python 3.10 or newer was not found.
  echo Please install Python 3.12 from https://www.python.org/downloads/
  echo Be sure to check "Add python.exe to PATH" during installation.
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating local environment (.venv)...
  %PY_CMD% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Failed to create .venv virtual environment.
    echo.
    pause
    exit /b 1
  )
)

set "REQ_HASH="
for /f "delims=" %%H in ('.venv\Scripts\python.exe -c "import hashlib, pathlib; print(hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest())"') do set "REQ_HASH=%%H"
set "SAVED_HASH="
if exist "%STAMP_FILE%" set /p SAVED_HASH=<"%STAMP_FILE%"

if not "%REQ_HASH%"=="%SAVED_HASH%" (
  echo [2/3] Installing Python dependencies ^(first run may take 1-3 minutes^)...
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [ERROR] Dependency installation failed. Check your network and retry.
    echo.
    pause
    exit /b 1
  )
  > "%STAMP_FILE%" echo(%REQ_HASH%
)

if "%MEDAEVORA_EVIDENCE_INSTALL_BROWSER%"=="1" (
  .venv\Scripts\python.exe -m playwright install chromium
  if errorlevel 1 (
    pause
    exit /b 1
  )
)

echo.
echo [3/3] Starting MedAevora Evidence at: %URL%
echo Keep this window open while using the app. Press Ctrl+C to stop.
echo.
.venv\Scripts\python.exe -m medaevora_evidence studio serve --host %HOST% --port %PORT% %*
if errorlevel 1 (
  echo.
  pause
  exit /b %ERRORLEVEL%
)
