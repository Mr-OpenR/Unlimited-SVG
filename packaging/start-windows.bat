@echo off
rem Double-click to set up (first run only) and start Unlimited-SVG on Windows.
setlocal
cd /d "%~dp0"
set "PY="
py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
if not defined PY py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python was not found. Install Python 3.12 from https://www.python.org/downloads/
  echo During setup, tick "Add python.exe to PATH", then double-click this file again.
  pause
  exit /b 1
)
%PY% "app\bootstrap.py"
if errorlevel 1 (
  echo.
  echo Unlimited-SVG stopped with an error. See the messages above.
  pause
)
