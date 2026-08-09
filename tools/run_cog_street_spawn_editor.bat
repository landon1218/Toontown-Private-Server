@echo off
setlocal
cd /d "%~dp0.."

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 tools\cog_street_spawn_editor.py
    goto :done
)

where python >nul 2>nul
if %errorlevel%==0 (
    python tools\cog_street_spawn_editor.py
    goto :done
)

where python3 >nul 2>nul
if %errorlevel%==0 (
    python3 tools\cog_street_spawn_editor.py
    goto :done
)

echo.
echo Could not find Python.
echo Install Python 3, or add Python to PATH, then run this again.
echo You can also run the editor manually with:
echo     python tools\cog_street_spawn_editor.py
echo.

:done
pause
