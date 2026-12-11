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

echo [2/3] Starting SOE backend...
py -3 soe_twitch_auto_ingest.py
set "EXITCODE=%ERRORLEVEL%"

echo.
echo SOE stopped with exit code %EXITCODE%.
pause
exit /b %EXITCODE%
