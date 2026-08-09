@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 "%~dp0cog_building_difficulty_editor.py"
) else (
    python "%~dp0cog_building_difficulty_editor.py"
)
if errorlevel 1 pause
