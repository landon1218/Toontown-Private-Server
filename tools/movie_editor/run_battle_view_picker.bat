@echo off
setlocal

set "ROOT=%~dp0..\.."
set "PPYTHON="

if exist "%ROOT%\PPYTHON_PATH" (
    for /f "usebackq delims=" %%P in ("%ROOT%\PPYTHON_PATH") do (
        if not defined PPYTHON set "PPYTHON=%%P"
    )
)

if not defined PPYTHON set "PPYTHON=python"

pushd "%ROOT%"
"%PPYTHON%" "%ROOT%\tools\movie_editor\tt_battle_view_picker.py" --root "%ROOT%"
set "EXITCODE=%ERRORLEVEL%"
popd

exit /b %EXITCODE%
