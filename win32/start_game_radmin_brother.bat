@echo off
setlocal

title Open Toontown - Radmin Brother Client

rem Always work from the repository root, even when this file is double-clicked.
set "SCRIPT_DIR=%~dp0"
set "ROOT_DIR=%SCRIPT_DIR%.."
cd /d "%ROOT_DIR%"

rem Read the Panda3D Python executable used by this Toontown installation.
if not exist "PPYTHON_PATH" (
    echo ERROR: Could not find "%CD%\PPYTHON_PATH".
    echo Keep this launcher inside the source's win32 folder.
    pause
    exit /b 1
)
set /P "PPYTHON_PATH="<PPYTHON_PATH
if not defined PPYTHON_PATH (
    echo ERROR: PPYTHON_PATH is empty.
    pause
    exit /b 1
)

rem Connect through the host computer's Radmin VPN address.
rem The Astron ClientAgent listens on TCP port 7198.
set "GAME_SERVER=26.96.33.168:7198"

rem No LOGIN_TOKEN: the login screen comes up and asks for a name and password.
rem The passwordless token login only works for an account pinned to the machine
rem it is used from, and this one runs on a different computer to the host, so
rem the account here needs a real password. Make one through the game's Create
rem Account screen with a key from manage_keys.bat, or on the host with:
rem     python tools/manage_accounts.py create brother --level NO_ACCESS
rem
rem Passing a name as the first argument still uses the token path, for a dev
rem account that has been pinned to THIS machine with:
rem     python tools/manage_accounts.py pin <name> --hwid <id from ShowMachineId>
if not "%~1"=="" set "LOGIN_TOKEN=%~1"

echo.
echo Open Toontown Radmin Client
echo   Server:  %GAME_SERVER%
if defined LOGIN_TOKEN echo   Account: %LOGIN_TOKEN%
echo.

"%PPYTHON_PATH%" -m toontown.launcher.QuickStartLauncher
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" echo Client exited with code %EXIT_CODE%.
pause
exit /b %EXIT_CODE%
