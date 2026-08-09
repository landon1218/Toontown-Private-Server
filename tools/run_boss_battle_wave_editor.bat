@echo off
cd /d "%~dp0\.."
where python >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    python tools\boss_battle_wave_editor.py
    goto done
)
where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py tools\boss_battle_wave_editor.py
    goto done
)
echo Python was not found. Install Python 3 or add python.exe to PATH.
:done
pause
