@echo off
setlocal
title Open Toontown - Game Client
set "SCRIPT_DIR=%~dp0"
set "ROOT_DIR=%SCRIPT_DIR%.."
cd /d "%ROOT_DIR%"

rem Read the contents of PPYTHON_PATH into %PPYTHON_PATH%:
set /P PPYTHON_PATH=<PPYTHON_PATH

rem Second dev client on its own account. Like start_game.bat this only works
rem because "player" is pinned to this machine (manage_accounts.py pin player).
rem It is SYSTEM_ADMIN like the rest; to see the game the way a real player
rem does, demote it:  python tools/manage_accounts.py level player NO_ACCESS
set LOGIN_TOKEN=player

"%PPYTHON_PATH%" -m toontown.launcher.QuickStartLauncher
pause
endlocal
