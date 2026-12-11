@echo off
setlocal
cd /d "%~dp0"
title SOE Auto-Clip

echo.
echo  ==========================================
echo          SOE AUTO-CLIP
echo  ==========================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher "py" was not found. Install Python 3.11+ first.
  pause
  exit /b 1
)

echo [1/3] Checking for SOE updates...
py -3 soe_updater.py --check-install --app-dir "%~dp0"
if errorlevel 1 echo Update check skipped or failed; starting the currently installed version.

echo [2/3] Preparing SOE environment and dependencies...
py -3 soe_setup.py
if errorlevel 1 (
  echo SOE setup failed. Review the error above, fix it, then run START_SOE.bat again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo SOE virtual environment was not created.
  pause
  exit /b 1
)

echo [3/3] Starting SOE backend...
".venv\Scripts\python.exe" soe_twitch_auto_ingest.py
set "EXITCODE=%ERRORLEVEL%"

echo.
echo SOE stopped with exit code %EXITCODE%.
pause
exit /b %EXITCODE%
