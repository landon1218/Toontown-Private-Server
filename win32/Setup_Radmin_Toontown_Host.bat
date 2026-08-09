@echo off
setlocal

title Configure Open Toontown Radmin Host

rem Re-open this same helper as administrator so the firewall change succeeds.
net session >nul 2>&1
if not "%ERRORLEVEL%"=="0" (
    echo Requesting administrator permission...
    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
      "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup_Radmin_Toontown_Host.ps1"
set "EXIT_CODE=%ERRORLEVEL%"
echo.
pause
exit /b %EXIT_CODE%
