@echo off
setlocal EnableExtensions EnableDelayedExpansion
set "SCRIPT_DIR=%~dp0"
set "ROOT_DIR=%SCRIPT_DIR%.."
cd /d "%ROOT_DIR%"

set "DISTRICTS_FILE=config\districts.txt"
set "BASE_CHANNEL_START=401000000"
set "CHANNELS_PER_DISTRICT=1000000"
set "AUTO_START_DISTRICTS=3"
set "DEFAULT_RANDOM_DISTRICTS=3"
set "AI_LOG_DIR=logs\ai"
set "SESSION_ROOT=logs\ai_manager"
set "ERROR_LOG=%AI_LOG_DIR%\ai_start_errors.log"

set "QUIET_START="
if /I "%~1"=="--list" set "QUIET_START=1"

if not defined QUIET_START (
    title Open Toontown - AI Manager
    cls
    call :banner
    echo.
    echo   Preparing AI manager...
)

call :setup_session

if /I "%~1"=="--auto-start" (
    echo.
    echo   Auto-starting %AUTO_START_DISTRICTS% random districts...
    call :start_random_impl "%AUTO_START_DISTRICTS%"
    goto menu
)
if /I "%~1"=="--start-random" (
    set "START_COUNT=%~2"
    if "!START_COUNT!"=="" set "START_COUNT=%DEFAULT_RANDOM_DISTRICTS%"
    echo.
    echo   Starting !START_COUNT! random districts...
    call :start_random_impl "!START_COUNT!"
    goto menu
)
if /I "%~1"=="--start-all" (
    echo.
    echo   Starting all districts...
    call :start_all_impl
    goto menu
)
if /I "%~1"=="--list" goto list_quiet
if /I "%~1"=="--dry-start-one" (
    call :get_district "1"
    set /a "BASE_CHANNEL=BASE_CHANNEL_START"
    call :start_background "!SELECTED_DISTRICT!" "!BASE_CHANNEL!" "--dry-run"
    goto exit_no_stop
)

:menu
title Open Toontown - AI Manager
cls
call :banner
echo.
call :show_status
echo.
echo   [1] Start %DEFAULT_RANDOM_DISTRICTS% random districts in background
echo   [2] Start one district in background
echo   [3] Start all districts in background
echo   [4] List district channels
echo   [5] Stop background districts
echo   [6] Edit district list
echo   [7] Exit and stop districts
echo.
choice /c 1234567 /n /m "  Select an option: "
if errorlevel 7 goto exit_manager
if errorlevel 6 goto edit_districts
if errorlevel 5 goto stop_ai
if errorlevel 4 goto list_districts
if errorlevel 3 goto start_all
if errorlevel 2 goto start_one
if errorlevel 1 goto start_random
goto menu

:banner
echo   ================================================================
echo    ____                  _____                  _
echo   ^|  _ \ _ __ ___ _ __  ^|_   _^|__   ___  _ __ ^| ^|_ ___  _ __
echo   ^| ^| ^| ^| '__/ _ \ '_ \   ^| ^|/ _ \ / _ \^| '_ \^| __/ _ \^| '_ \
echo   ^| ^|_^| ^| ^| ^|  __/ ^| ^| ^|  ^| ^| (_) ^| (_) ^| ^| ^| ^| ^|_^ (_) ^| ^| ^| ^|
echo   ^|____/^|_^|  \___^|_^| ^|_^|  ^|_^|\___/ \___/^|_^| ^|_^|\__\___/^|_^| ^|_^|
echo.
echo                  AI DISTRICT COMMAND CENTER
echo   ================================================================
exit /b

:setup_session
if not exist "%AI_LOG_DIR%" mkdir "%AI_LOG_DIR%" >nul 2>nul
if not exist "%SESSION_ROOT%" mkdir "%SESSION_ROOT%" >nul 2>nul

for /f %%P in ('powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%AI_GetParentPid.ps1"') do set "MANAGER_PID=%%P"
if not defined MANAGER_PID set "MANAGER_PID=%RANDOM%%RANDOM%"

set "SESSION_DIR=%SESSION_ROOT%\%MANAGER_PID%"
set "PID_FILE=%SESSION_DIR%\ai-pids.txt"
set "DISTRICT_PID_FILE=%SESSION_DIR%\ai-districts.txt"

if not exist "%SESSION_DIR%" mkdir "%SESSION_DIR%" >nul 2>nul
call :start_watchdog
exit /b

:start_watchdog
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath powershell.exe -WindowStyle Hidden -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','%SCRIPT_DIR%AI_Manager_Watchdog.ps1','-ManagerPid','%MANAGER_PID%','-SessionDir','%CD%\%SESSION_DIR%','-RepoRoot','%CD%')" >nul 2>nul
exit /b

:show_status
set /a "RUNNING=0"
if exist "%PID_FILE%" (
    for /f "usebackq delims=" %%P in ("%PID_FILE%") do (
        tasklist /FI "PID eq %%P" 2>nul | find "%%P" >nul
        if not errorlevel 1 set /a "RUNNING+=1"
    )
)
echo   Background districts running from this manager: !RUNNING!
echo   Auto-start launches %AUTO_START_DISTRICTS% random districts for a faster client startup.
echo   Use option 1, 2, or 3 to start more districts when you need them.
echo   Logs: %CD%\%AI_LOG_DIR%
exit /b

:start_random
cls
call :banner
echo.
call :start_random_impl "%DEFAULT_RANDOM_DISTRICTS%"
echo.
pause
goto menu

:start_random_impl
set "START_COUNT=%~1"
if "%START_COUNT%"=="" set "START_COUNT=%DEFAULT_RANDOM_DISTRICTS%"

if not exist "%DISTRICTS_FILE%" (
    echo   District file not found: %DISTRICTS_FILE%
    echo   Current directory: %CD%
    exit /b 1
)

set /a "REQUESTED_COUNT=0"
call :start_bulk "Random" "%START_COUNT%" "random districts"
exit /b %ERRORLEVEL%

:start_all
cls
call :banner
echo.
call :start_all_impl
echo.
pause
goto menu

:start_all_impl
if not exist "%DISTRICTS_FILE%" (
    echo   District file not found: %DISTRICTS_FILE%
    echo   Current directory: %CD%
    exit /b 1
)

call :start_bulk "All" "0" "districts"
exit /b %ERRORLEVEL%

:start_bulk
set "BULK_MODE=%~1"
set "BULK_COUNT=%~2"
set "BULK_LABEL=%~3"
if "%BULK_LABEL%"=="" set "BULK_LABEL=districts"

set /a "REQUESTED_COUNT=0"
set /a "STARTED_COUNT=0"
set /a "FAILED_COUNT=0"
if not exist "%SESSION_DIR%" mkdir "%SESSION_DIR%" >nul 2>nul

echo   Waiting for Astron Message Director at 127.0.0.1:7199...
echo   If Astron is still starting, this can take up to 45 seconds.

for /f "tokens=1,2,3,4,* delims=|" %%A in ('powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%AI_StartHiddenDistricts.ps1" -DistrictsFile "%CD%\%DISTRICTS_FILE%" -Mode "%BULK_MODE%" -Count "%BULK_COUNT%" -RepoRoot "%CD%" -SessionDir "%CD%\%SESSION_DIR%" -BaseChannelStart %BASE_CHANNEL_START% -ChannelsPerDistrict %CHANNELS_PER_DISTRICT% 2^>^> "%ERROR_LOG%"') do (
    set "BULK_STATUS=%%A"
    if /I "!BULK_STATUS!"=="STARTED" (
        echo   PID %%B  %%D
        set /a "STARTED_COUNT+=1"
    ) else if /I "!BULK_STATUS!"=="ALREADY" (
        echo   Already running PID %%B  %%D
        set /a "STARTED_COUNT+=1"
    ) else if /I "!BULK_STATUS!"=="FAILED" (
        if not "%%E"=="" (
            echo   Failed to start %%D: %%E
        ) else (
            echo   Failed to start %%D. See %CD%\%ERROR_LOG%
        )
        set /a "FAILED_COUNT+=1"
    ) else if /I "!BULK_STATUS!"=="INFO" (
        echo   %%D
    ) else if /I "!BULK_STATUS!"=="SUMMARY" (
        set "REQUESTED_COUNT=%%B"
    )
)

if !REQUESTED_COUNT! EQU 0 set /a "REQUESTED_COUNT=STARTED_COUNT + FAILED_COUNT"

echo   Requested !REQUESTED_COUNT! !BULK_LABEL! in the background.
echo   Started or already running: !STARTED_COUNT!.
if !FAILED_COUNT! GTR 0 echo   Failed: !FAILED_COUNT!. See %CD%\%ERROR_LOG%
echo   Close this manager or choose option 7 to stop districts started here.
echo   Empty districts will sleep until a toon enters them.
if !FAILED_COUNT! GTR 0 exit /b 1
exit /b 0

:start_one
cls
call :banner
echo.
call :show_districts
echo.
set "PICK="
set /p "PICK=  District number, or blank to cancel: "
if "%PICK%"=="" goto menu

set "BAD_PICK="
for /f "delims=0123456789" %%A in ("%PICK%") do set "BAD_PICK=1"
if defined BAD_PICK (
    echo.
    echo   Please enter a number from the list.
    pause
    goto start_one
)

call :get_district "%PICK%"
if not defined SELECTED_DISTRICT (
    echo.
    echo   No district exists at number %PICK%.
    pause
    goto start_one
)

set /a "BASE_CHANNEL=BASE_CHANNEL_START + (PICK - 1) * CHANNELS_PER_DISTRICT"
call :start_background "%SELECTED_DISTRICT%" "%BASE_CHANNEL%"
echo.
pause
goto menu

:list_districts
cls
call :banner
echo.
call :show_districts
echo.
pause
goto menu

:list_quiet
call :show_districts
goto exit_no_stop

:show_districts
if not exist "%DISTRICTS_FILE%" (
    echo   District file not found: %DISTRICTS_FILE%
    exit /b 1
)

set /a "INDEX=0"
for /f "usebackq delims=" %%D in ("%DISTRICTS_FILE%") do (
    set "LINE=%%D"
    if not "!LINE!"=="" if not "!LINE:~0,1!"=="#" (
        set /a "INDEX+=1"
        set /a "BASE_CHANNEL=BASE_CHANNEL_START + (INDEX - 1) * CHANNELS_PER_DISTRICT"
        call :district_is_running "!LINE!"
        set "STATUS="
        if defined DISTRICT_RUNNING_PID set "STATUS=  RUNNING pid !DISTRICT_RUNNING_PID!"
        set "NUM=  !INDEX!"
        set "NUM=!NUM:~-2!"
        echo   [!NUM!] !LINE!  -  channel !BASE_CHANNEL!!STATUS!
    )
)
exit /b 0

:get_district
set "SELECTED_DISTRICT="
set /a "INDEX=0"
for /f "usebackq delims=" %%D in ("%DISTRICTS_FILE%") do (
    set "LINE=%%D"
    if not "!LINE!"=="" if not "!LINE:~0,1!"=="#" (
        set /a "INDEX+=1"
        if !INDEX! EQU %~1 set "SELECTED_DISTRICT=!LINE!"
    )
)
exit /b 0

:district_is_running
set "DISTRICT_RUNNING_PID="
if exist "%DISTRICT_PID_FILE%" (
    for /f "usebackq tokens=1,2 delims=|" %%P in ("%DISTRICT_PID_FILE%") do (
        if /I "%%Q"=="%~1" (
            tasklist /FI "PID eq %%P" 2>nul | find "%%P" >nul
            if not errorlevel 1 set "DISTRICT_RUNNING_PID=%%P"
        )
    )
)
exit /b 0

:start_background
set "START_NAME=%~1"
set "START_CHANNEL=%~2"
set "DRY_ARG=%~3"
set "STARTED_PID="
set "START_TEMP=%SESSION_DIR%\start_!START_CHANNEL!.txt"

if "%START_NAME%"=="" (
    echo   No district name was provided.
    exit /b 1
)

call :district_is_running "%START_NAME%"
if defined DISTRICT_RUNNING_PID (
    echo   Already running PID !DISTRICT_RUNNING_PID!  !START_NAME!
    exit /b 0
)

if /I "%DRY_ARG%"=="--dry-run" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%AI_StartHiddenDistrict.ps1" -DistrictName "%START_NAME%" -BaseChannel "%START_CHANNEL%" -RepoRoot "%CD%" -SessionDir "%CD%\%SESSION_DIR%" -DryRun
    exit /b 0
)

echo   Waiting for Astron Message Director at 127.0.0.1:7199...
echo   If Astron is still starting, this can take up to 45 seconds.

if exist "!START_TEMP!" del /q "!START_TEMP!" >nul 2>nul
if not exist "%SESSION_DIR%" mkdir "%SESSION_DIR%" >nul 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%AI_StartHiddenDistrict.ps1" -DistrictName "%START_NAME%" -BaseChannel "%START_CHANNEL%" -RepoRoot "%CD%" -SessionDir "%CD%\%SESSION_DIR%" > "!START_TEMP!" 2>&1
set "POWERSHELL_EXIT=!ERRORLEVEL!"

for /f "usebackq tokens=1" %%P in ("!START_TEMP!") do (
    echo %%P| findstr /R "^[0-9][0-9]*$" >nul
    if not errorlevel 1 if not defined STARTED_PID set "STARTED_PID=%%P"
)

if not defined STARTED_PID (
    call :district_is_running "%START_NAME%"
    if defined DISTRICT_RUNNING_PID set "STARTED_PID=!DISTRICT_RUNNING_PID!"
)

if defined STARTED_PID (
    echo   PID !STARTED_PID!  !START_NAME!
    exit /b 0
)

>> "%ERROR_LOG%" echo [%DATE% %TIME%] AI_Manager.bat did not receive a PID for "%START_NAME%" on channel %START_CHANNEL%. PowerShell exit: !POWERSHELL_EXIT!
if exist "!START_TEMP!" type "!START_TEMP!" >> "%ERROR_LOG%"
echo   Failed to start !START_NAME!. See %CD%\%ERROR_LOG%
exit /b 1

:stop_ai
cls
call :banner
echo.
echo   This stops hidden AI district processes started by this manager.
echo   Astron, Uberdog, and the client stay open.
echo.
choice /c YN /n /m "  Stop background districts? [Y/N]: "
if errorlevel 2 goto menu
echo.
call :stop_ai_impl
echo.
pause
goto menu

:stop_ai_impl
if exist "%PID_FILE%" (
    for /f "usebackq delims=" %%P in ("%PID_FILE%") do (
        taskkill /PID %%P /T /F >nul 2>nul
    )
)
if exist "%PID_FILE%" del /q "%PID_FILE%" >nul 2>nul
if exist "%DISTRICT_PID_FILE%" del /q "%DISTRICT_PID_FILE%" >nul 2>nul
echo   Background districts stopped.
exit /b 0

:edit_districts
if not exist "%DISTRICTS_FILE%" (
    echo District file not found: %DISTRICTS_FILE%
    pause
    goto menu
)
start "" notepad "%CD%\%DISTRICTS_FILE%"
goto menu

:exit_manager
call :stop_ai_impl >nul 2>nul
goto exit_no_stop

:exit_no_stop
endlocal
