@echo off
rem ===================================================================
rem  Access key manager - generate, list and revoke player keys.
rem
rem    manage_keys.bat            (menu)
rem    manage_keys.bat new 10     (mint 10 keys)
rem    manage_keys.bat list
rem    manage_keys.bat revoke TT-XXXXX-XXXXX-XXXXX
rem
rem  A key is an invitation. The player types it into "Access Key" on the
rem  game's Create Account screen, once; after that they log in with the
rem  username and password they chose and never need it again. One key
rem  makes one account.
rem
rem  Changes are LIVE IMMEDIATELY - the UberDOG re-reads the key file
rem  whenever it changes. Revoking a key locks out the account made with
rem  it. "Push" (option 4) is only needed if you published a release with
rem  --access-gate, which also locks the download itself.
rem ===================================================================
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Toontown Access Keys

set "PYEXE=C:\Users\seagram\AppData\Local\Programs\Python\Python313\python.exe"
if not exist "%PYEXE%" set "PYEXE=python"
set "TOOL=%PYEXE% -m tools.client_dist.publish_update"

if /i "%~1"=="new"    goto :cli_new
if /i "%~1"=="list"   goto :cli_list
if /i "%~1"=="revoke" goto :cli_revoke
if /i "%~1"=="push"   goto :cli_push
if not "%~1"=="" (
    echo  Unknown option "%~1".
    echo  Use:  manage_keys.bat [new ^<count^> ^| list ^| revoke ^<key^> ^| push]
    goto :finish
)

:menu
cls
echo.
echo  =================================================================
echo    TOONTOWN ACCESS KEYS
echo  =================================================================
echo.
%TOOL% keys
echo.
echo  -----------------------------------------------------------------
echo    1^) Generate new keys
echo    2^) Revoke a key
echo    3^) Show revoked keys too
echo    4^) Push to the manifest (only for --access-gate releases)
echo    5^) Exit
echo  -----------------------------------------------------------------
echo.
set "CHOICE="
set /p "CHOICE=  Choose 1-5: "

if "!CHOICE!"=="1" goto :gen
if "!CHOICE!"=="2" goto :revoke
if "!CHOICE!"=="3" goto :showall
if "!CHOICE!"=="4" goto :push
if "!CHOICE!"=="5" goto :finish
goto :menu

:gen
echo.
set "COUNT="
set /p "COUNT=  How many keys? (Enter for 1): "
if "!COUNT!"=="" set "COUNT=1"
echo.
%TOOL% keygen --count !COUNT!
if errorlevel 1 goto :pause_menu
echo.
echo  Copy the keys above ^-^- hand one to each player. They work now.
goto :pause_menu

:revoke
echo.
echo  Paste the key to revoke. Check the CLAIMED BY column first so you
echo  cut off the right person - revoking locks that account out.
echo.
set "KEY="
set /p "KEY=  Key: "
if "!KEY!"=="" goto :menu
echo.
%TOOL% revoke "!KEY!"
if errorlevel 1 (
    echo.
    echo  Nothing matched that key. Check it against the list.
    goto :pause_menu
)
goto :pause_menu

:showall
echo.
%TOOL% keys --all
goto :pause_menu

:push
echo.
echo  Only needed for a release published with --access-gate, where the
echo  DOWNLOAD is locked by key as well. Normal keys are already live.
echo.
%TOOL% republish
if errorlevel 1 goto :pause_menu
%TOOL% pointer --gist
if errorlevel 1 (
    echo.
    echo  The manifest did not reach the gist, so players still see the
    echo  OLD key list. Fix the error above and choose 4 again.
    goto :pause_menu
)
echo.
echo  Done.
goto :pause_menu

:pause_menu
echo.
pause
goto :menu

:cli_new
set "COUNT=%~2"
if "%COUNT%"=="" set "COUNT=1"
%TOOL% keygen --count %COUNT%
goto :finish

:cli_list
%TOOL% keys --all
goto :finish

:cli_revoke
if "%~2"=="" (
    echo  Usage: manage_keys.bat revoke TT-XXXXX-XXXXX-XXXXX
    goto :finish
)
%TOOL% revoke "%~2"
goto :finish

:cli_push
%TOOL% republish
if errorlevel 1 goto :finish
%TOOL% pointer --gist
goto :finish

:finish
echo %CMDCMDLINE% | find /i "/c" >nul && pause
endlocal
exit /b 0
