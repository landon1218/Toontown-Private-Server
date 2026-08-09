@echo off
rem Wrapper for tools/client_dist/publish_update.py.
rem
rem Two things this removes the chance of getting wrong:
rem   1. The working directory. publish_update resolves dist/, the staged
rem      client, and the access key list relative to the repo root, so it must
rem      run from there. This cd's for you no matter where you call it from.
rem   2. Which Python. Three interpreters are on PATH on this machine (3.13,
rem      3.12, and Panda's 3.9). The publisher wants the system 3.13; Panda's
rem      3.9 is only for running the game itself.
rem
rem Everything after the .bat name is passed straight through, so:
rem   publish_update.bat keys
rem   publish_update.bat verify
rem   publish_update.bat publish --version 1.0.1 --game-server 1.2.3.4:7198
setlocal
cd /d "%~dp0"

set "PYEXE=C:\Users\seagram\AppData\Local\Programs\Python\Python313\python.exe"
if not exist "%PYEXE%" set "PYEXE=python"

"%PYEXE%" -m tools.client_dist.publish_update %*
set "EXITCODE=%ERRORLEVEL%"

if not "%EXITCODE%"=="0" (
    echo.
    echo [ Command failed with exit code %EXITCODE% ]
)
rem Pause only when double-clicked, so it stays scriptable from a terminal.
echo %CMDCMDLINE% | find /i "/c" >nul && pause
exit /b %EXITCODE%
