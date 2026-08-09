@echo off
setlocal
set HELPER_DIR=%~dp0Helper
set PANDA_PY=B:\Panda3D-1.11.0-x64\python\python.exe
if not exist "%PANDA_PY%" (
    echo Panda3D Python was not found at:
    echo %PANDA_PY%
    echo.
    echo Edit Helper\config.json or this .bat if your Panda path moved.
    pause
    exit /b 1
)
"%PANDA_PY%" "%HELPER_DIR%\launcher.py"
if errorlevel 1 pause
