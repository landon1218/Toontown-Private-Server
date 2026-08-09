@echo off
rem Uploads one tiny throwaway file to fuckingfast.net and prints the raw
rem response, the parsed fields, and the resolved download URL.
rem
rem Run this before any large publish. It confirms three things in about five
rem seconds: that the account id is being picked up, what expiry the service
rem actually grants, and that the landing-page -> download-URL resolve still
rem works. Their download flow is undocumented and can change; finding that out
rem here costs seconds, finding it out after a 535 MB upload costs an evening.
setlocal
cd /d "%~dp0"

set "PYEXE=C:\Users\seagram\AppData\Local\Programs\Python\Python313\python.exe"
if not exist "%PYEXE%" set "PYEXE=python"

rem Pick up the saved account id so the upload is owned rather than anonymous
rem (anonymous uploads were observed expiring in 4 days instead of 15).
if not defined FF_ACCOUNT_ID (
    if exist "dist\ff_account_id.txt" (
        for /f "usebackq delims=" %%i in ("dist\ff_account_id.txt") do set "FF_ACCOUNT_ID=%%i"
    )
)

if defined FF_ACCOUNT_ID (
    echo Using fuckingfast account id from dist\ff_account_id.txt
) else (
    echo No account id found - uploading ANONYMOUSLY ^(short expiry^).
    echo Put your account id in dist\ff_account_id.txt to fix that.
)
echo.

"%PYEXE%" -m tools.client_dist.ffhost probe %*
set "EXITCODE=%ERRORLEVEL%"

if not "%EXITCODE%"=="0" (
    echo.
    echo [ Probe failed with exit code %EXITCODE% ]
)
echo %CMDCMDLINE% | find /i "/c" >nul && pause
exit /b %EXITCODE%
