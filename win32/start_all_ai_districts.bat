@echo off
setlocal EnableExtensions EnableDelayedExpansion

rem Launch every configured district in its own visible command window.
rem Each window runs start_ai_server.bat directly, so its live output,
rem warnings, exceptions, and restart messages remain visible there.

cd /d "%~dp0.."

set "DISTRICTS_FILE=%CD%\config\districts.txt"
set "BASE_CHANNEL_START=401000000"
set "CHANNELS_PER_DISTRICT=1000000"

if not exist "%DISTRICTS_FILE%" (
    echo.
    echo ERROR: District list was not found:
    echo   %DISTRICTS_FILE%
    echo.
    pause
    exit /b 1
)

set /a "DISTRICT_INDEX=0"

for /f "usebackq tokens=* delims= " %%D in ("%DISTRICTS_FILE%") do (
    set "DISTRICT_NAME=%%D"

    rem Ignore comment lines while preserving district names with spaces.
    if defined DISTRICT_NAME if not "!DISTRICT_NAME:~0,1!"=="#" (
        set /a "DISTRICT_INDEX+=1"
        set /a "BASE_CHANNEL=BASE_CHANNEL_START + (DISTRICT_INDEX - 1) * CHANNELS_PER_DISTRICT"

        echo Starting !DISTRICT_NAME! on base channel !BASE_CHANNEL!...
        start "Open Toontown - AI District: !DISTRICT_NAME!" "%ComSpec%" /k call "%~dp0start_ai_server.bat" --run-district "!DISTRICT_NAME!" "!BASE_CHANNEL!"

        rem Stagger startup slightly so all districts do not initialize at once.
        timeout /t 1 /nobreak >nul
    )
)

if !DISTRICT_INDEX! EQU 0 (
    echo.
    echo ERROR: No district names were found in:
    echo   %DISTRICTS_FILE%
    echo.
    pause
    exit /b 1
)

echo Started !DISTRICT_INDEX! district window(s).
exit /b 0
