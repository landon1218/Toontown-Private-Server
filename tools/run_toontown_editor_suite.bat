@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 toontown_editor_suite.py
    goto :done
)

where python >nul 2>nul
if %errorlevel%==0 (
    python toontown_editor_suite.py
    goto :done
)

echo Python was not found. Install Python 3 with tkinter enabled, or add Python to PATH.
pause

:done
endlocal
