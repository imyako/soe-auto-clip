@echo off
setlocal
title SOE Auto-Clip Installer
set "INSTALLER=%TEMP%\SOE_INSTALL_%RANDOM%.ps1"
if exist "%~dp0soe_twitch_auto_ingest.py" (
  set "SOE_INSTALL_DIR=%~dp0"
) else (
  set "SOE_INSTALL_DIR=%LOCALAPPDATA%\Programs\SOE"
)

echo.
echo  ==========================================
echo          SOE AUTO-CLIP INSTALLER
echo  ==========================================
echo.
echo Downloading the official SOE installer...
echo The package checksum will be verified before installation.
echo.

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; try { Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/imyako/soe-auto-clip/main/INSTALL_SOE.ps1' -OutFile '%INSTALLER%'; & powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File '%INSTALLER%'; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; exit 0 } catch { Write-Host $_ -ForegroundColor Red; exit 1 }"
set "RC=%ERRORLEVEL%"
del "%INSTALLER%" >nul 2>nul

if not "%RC%"=="0" (
  echo.
  echo SOE installer stopped with an error. See the message above.
  pause
)
exit /b %RC%
