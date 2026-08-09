@echo off
title Open Toontown - Game Client
cd..

rem Read the contents of PPYTHON_PATH into %PPYTHON_PATH%:
set /P PPYTHON_PATH=<PPYTHON_PATH

rem Passwordless dev login. This works because the "dev" account is pinned to
rem this machine (tools/manage_accounts.py pin dev) and the server only accepts
rem a LOGIN_TOKEN for an account that is already pinned -- so the same trick on
rem a player's PC gets them nothing. It also no longer invents an account for an
rem unknown name, which is what used to make it a way in for anybody.
rem
rem Admin comes from the account, not from this file: "dev" is SYSTEM_ADMIN in
rem astron/databases/accounts.json, while accounts made through the game's
rem Create Account screen get default-access-level (NO_ACCESS).
rem
rem A logged-in connection cannot create an account, so pass "login" to skip the
rem token and get the normal login screen:   start_game.bat login
if /i "%~1"=="login" (
    echo Starting at the login screen ^(no auto-login^).
) else (
    set LOGIN_TOKEN=dev
)

%PPYTHON_PATH% -m toontown.launcher.QuickStartLauncher
pause
