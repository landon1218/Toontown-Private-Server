@echo off
setlocal EnableExtensions

rem Legacy filename retained for old shortcuts.
rem This does NOT run the combined PowerShell server manager. It simply opens
rem Astron, UberDOG, and every configured district in separate visible windows.

cd /d "%~dp0"
set "SCRIPT_DIR=%~dp0"

start "Open Toontown - Astron Server" "%ComSpec%" /k call "%SCRIPT_DIR%start_astron_server.bat"
timeout /t 2 /nobreak >nul

start "Open Toontown - UberDOG Server" "%ComSpec%" /k call "%SCRIPT_DIR%start_uberdog_server.bat"
timeout /t 2 /nobreak >nul

call "%SCRIPT_DIR%start_all_ai_districts.bat"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo District launcher exited with code %EXIT_CODE%.
    pause
)

endlocal & exit /b %EXIT_CODE%
