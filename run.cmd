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
set "PYTHONUTF8=1"
"%PY%" -B -m ops.campus --open %*
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" if /i not "%~1"=="--check" pause
exit /b %RESULT%
