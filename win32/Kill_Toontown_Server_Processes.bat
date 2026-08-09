@echo off
setlocal EnableExtensions
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Kill_Toontown_Server_Processes.ps1" -RepoRoot "%~dp0.."
echo.
echo Done. Press any key to close.
pause >nul
endlocal
