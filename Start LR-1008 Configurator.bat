@echo off
title LR-1008 Configurator
cd /d "%~dp0"

rem Prefer the Python launcher "py", then "python" (skip the Microsoft Store stub).
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 7) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo  Python 3 was not found on this PC.
  echo  Install it from https://www.python.org/downloads/windows/
  echo  and tick "Add python.exe to PATH" in the installer. Then start this again.
  echo.
  pause
  exit /b 1
)

echo Starting the LR-1008 configurator. Keep this window open; close it to quit.
%PY% run.py %*
if errorlevel 1 pause
