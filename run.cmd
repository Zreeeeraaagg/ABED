@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\ABED-Lab\py312-r64\Scripts\python.exe"
if not exist "%PY%" (
 echo Follow README.md to install the Python environment.
 pause
 exit /b 1
)
"%PY%" labstack.py 8033
if errorlevel 1 pause
