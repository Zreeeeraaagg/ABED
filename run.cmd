@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Follow README.md to install the Python environment.
  pause
  exit /b 1
)
echo Day 1 - Open http://127.0.0.1:8031 when startup completes. Press Ctrl+C to stop.
"%PY%" -m uvicorn server:app --host 127.0.0.1 --port 8031 --ws-max-size 32768
if errorlevel 1 pause
