@echo off
setlocal

REM Double-click this file to start the OpenToontown Model Browser.
REM It uses normal Windows Python. If py.exe is installed, that is preferred.

cd /d "%~dp0"

where py >nul 2>nul
if %ERRORLEVEL%==0 (
    py -3 OpenToontown_Model_Browser.py
    goto end
)

where python >nul 2>nul
if %ERRORLEVEL%==0 (
    python OpenToontown_Model_Browser.py
    goto end
)

echo Python was not found.
echo Install Python 3, or add it to PATH.
pause

:end
endlocal
