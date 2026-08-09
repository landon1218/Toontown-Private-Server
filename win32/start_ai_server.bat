@echo off
title Open Toontown - AI (District) Server

rem Work from the repo root no matter where this script is called from
rem (double-clicked in win32\ OR invoked by the AI manager's hidden runner).
cd /d "%~dp0.."

rem Read the contents of PPYTHON_PATH into %PPYTHON_PATH%:
set /P PPYTHON_PATH=<PPYTHON_PATH
if not defined PPYTHON_PATH (
    echo Could not read PPYTHON_PATH from "%CD%\PPYTHON_PATH".
    exit /b 1
)

rem Default district when run directly.  The AI manager launches one copy of
rem this script per district as:  start_ai_server.bat --run-district "<name>" "<baseChannel>"
set "DISTRICT_NAME=Blinky Bluffs"
set "BASE_CHANNEL=401000000"

if /I "%~1"=="--run-district" (
    if not "%~2"=="" set "DISTRICT_NAME=%~2"
    if not "%~3"=="" set "BASE_CHANNEL=%~3"
)
title Open Toontown - AI District: %DISTRICT_NAME%

:main
%PPYTHON_PATH% -m toontown.ai.AIStart --base-channel %BASE_CHANNEL% ^
               --max-channels 999999 --stateserver 4002 ^
               --messagedirector-ip 127.0.0.1:7199 ^
               --eventlogger-ip 127.0.0.1:7197 ^
               --district-name "%DISTRICT_NAME%"
rem Brief pause so a district that dies instantly cannot spin in a tight
rem loop.  (ping is used because timeout.exe refuses redirected stdin, which
rem is how the AI manager's hidden runner executes this script.)
ping -n 6 127.0.0.1 >nul
goto main
