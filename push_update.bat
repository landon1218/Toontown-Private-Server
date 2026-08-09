@echo off
rem ===================================================================
rem  Push a game update to everyone running the launcher.
rem
rem    push_update.bat 1.0.1 "Fixed the Magic Lamp"
rem    push_update.bat                     (asks for version + notes)
rem
rem  Runs the two steps that make up a release:
rem    1. publish  - re-stage the client, pack what changed, upload it,
rem                  sign a new manifest
rem    2. pointer  - push that manifest to the gist the launcher polls
rem
rem  Only changed files upload. A code-only change is a few MB and takes
rem  seconds, because the unchanged resources and runtime buckets are
rem  reused as-is.
rem
rem  Players get the update on their next launch. No new exe is needed.
rem ===================================================================
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Push Toontown Update

set "PYEXE=C:\Users\seagram\AppData\Local\Programs\Python\Python313\python.exe"
if not exist "%PYEXE%" set "PYEXE=python"

rem The address players connect to. Change it here if your server moves.
set "GAMESERVER=26.96.33.168:7198"

set "VERSION=%~1"
set "NOTES=%~2"

if "%VERSION%"=="" (
    echo.
    echo  Current published version:
    "%PYEXE%" -c "import json,os; p='dist/manifest.json'; print('   ' + (json.load(open(p))['version'] if os.path.exists(p) else 'nothing published yet'))"
    echo.
    set /p "VERSION=  New version number (e.g. 1.0.1): "
)
rem Trim stray spaces the prompt may hand back. Windows drops a trailing
rem space when creating a directory but keeps it in the path we open next,
rem which failed a publish after the uploads had already happened.
for /f "tokens=* delims= " %%v in ("!VERSION!") do set "VERSION=%%v"
if "!VERSION!"=="" (
    echo  No version given, nothing to do.
    goto :finish
)

if "!NOTES!"=="" (
    set /p "NOTES=  What changed (shown in the launcher): "
)
if "!NOTES!"=="" set "NOTES=Update !VERSION!"

echo.
echo  ==================================================================
echo   Publishing version !VERSION!
echo   Server:  %GAMESERVER%
echo   Notes:   !NOTES!
echo  ==================================================================
echo.

"%PYEXE%" -m tools.client_dist.publish_update publish --version "!VERSION!" --game-server "%GAMESERVER%" --changelog "!NOTES!"
if errorlevel 1 (
    echo.
    echo  PUBLISH FAILED - nothing was pushed to players.
    echo  The full log is in logs\client_dist\publish.log
    goto :finish
)

echo.
echo  Publish done. Pushing the manifest so players can see it...
echo.

"%PYEXE%" -m tools.client_dist.publish_update pointer --gist
if errorlevel 1 (
    echo.
    echo  The upload worked but the manifest did not reach the gist,
    echo  so players will still see the OLD version.
    echo  Fix whatever it reported, then run:
    echo      publish_update.bat pointer --gist
    goto :finish
)

echo.
echo  ==================================================================
echo   Version !VERSION! is live. Players get it on their next launch.
echo   ^(GitHub caches raw gists for a few minutes.^)
echo  ==================================================================

:finish
echo.
echo %CMDCMDLINE% | find /i "/c" >nul && pause
endlocal
exit /b 0
