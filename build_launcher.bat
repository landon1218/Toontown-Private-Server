@echo off
rem Wrapper for launcher/build_launcher.py -- freezes ToontownLauncher.exe.
rem
rem You only need this when the manifest URL changes or the launcher's own code
rem changes. Ordinary game updates do not require rebuilding the exe.
rem
rem Usage:
rem   build_launcher.bat --manifest-url https://gist.githubusercontent.com/.../manifest.json
setlocal
cd /d "%~dp0"

set "PYEXE=C:\Users\seagram\AppData\Local\Programs\Python\Python313\python.exe"
if not exist "%PYEXE%" set "PYEXE=python"

if "%~1"=="" (
    echo.
    echo You must pass the manifest URL, for example:
    echo.
    echo   build_launcher.bat --manifest-url https://gist.githubusercontent.com/you/ID/raw/manifest.json
    echo.
    echo Get that URL from:  publish_update.bat pointer --gist
    echo.
    echo %CMDCMDLINE% | find /i "/c" >nul && pause
    exit /b 2
)

"%PYEXE%" launcher\build_launcher.py %*
set "EXITCODE=%ERRORLEVEL%"

if not "%EXITCODE%"=="0" (
    echo.
    echo [ Build failed with exit code %EXITCODE% ]
)
echo %CMDCMDLINE% | find /i "/c" >nul && pause
exit /b %EXITCODE%
