@echo off
chcp 65001 >nul
title MISBAR
cd /d "%~dp0"
set PYTHONUTF8=1
echo.
echo   ===== MISBAR =====
echo.
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo [!] Python not found. Install Python 3.11+ from https://www.python.org/downloads/
  echo     and tick "Add python.exe to PATH" during setup, then run this file again.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating virtual environment...
  %PY% -m venv .venv
  if errorlevel 1 ( echo [!] Could not create venv & pause & exit /b 1 )
)
echo [2/3] Installing requirements (first run only takes a minute)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 echo [!] Some packages failed. MISBAR will still run with the rule-based fallback.
echo [3/3] Starting MISBAR at http://127.0.0.1:8000
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
".venv\Scripts\python.exe" server.py
pause
