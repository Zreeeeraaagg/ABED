@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\ABED-Lab\release\Scripts\python.exe"
if not exist "%PY%" (
 echo Follow README.md to install the Python environment.
 pause
 exit /b 1
)
"%PY%" -m ops.stack
if errorlevel 1 pause
