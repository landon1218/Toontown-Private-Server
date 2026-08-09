@echo off
setlocal EnableExtensions

rem One-click OpenToontown launcher.
rem Astron, UberDOG, every configured AI district, the bot log, and the
rem game client each open in their own visible command window.

cd /d "%~dp0"
set "SCRIPT_DIR=%~dp0"

start "Open Toontown - Astron Server" "%ComSpec%" /k call "%SCRIPT_DIR%start_astron_server.bat"
timeout /t 2 /nobreak >nul

start "Open Toontown - UberDOG Server" "%ComSpec%" /k call "%SCRIPT_DIR%start_uberdog_server.bat"
timeout /t 2 /nobreak >nul

call "%SCRIPT_DIR%start_all_ai_districts.bat"
if errorlevel 1 (
    echo.
    echo One or more district windows could not be launched.
    echo Review the message above before starting the client.
    echo.
    pause
    exit /b 1
)

rem Give the district processes a moment to connect before the client starts.
timeout /t 3 /nobreak >nul

start "Open Toontown - Toon Bots Log" "%ComSpec%" /k call "%SCRIPT_DIR%start_bot_log.bat"
timeout /t 1 /nobreak >nul

start "Open Toontown - Game Client" "%ComSpec%" /k call "%SCRIPT_DIR%start_game.bat"

endlocal
