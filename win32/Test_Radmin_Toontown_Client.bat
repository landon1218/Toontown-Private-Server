@echo off
setlocal

title Test Open Toontown Radmin Connection

echo Testing Radmin host 26.96.33.168 on Astron ClientAgent port 7198...
echo The Toontown host must have Radmin VPN and Astron running first.
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$test = Test-NetConnection -ComputerName '26.96.33.168' -Port 7198 -WarningAction SilentlyContinue;" ^
  "Write-Host ('Remote address: ' + $test.RemoteAddress);" ^
  "Write-Host ('TCP 7198 open: ' + $test.TcpTestSucceeded);" ^
  "if ($test.TcpTestSucceeded) { exit 0 } else { exit 1 }"

set "EXIT_CODE=%ERRORLEVEL%"
echo.
if "%EXIT_CODE%"=="0" (
    echo SUCCESS: Your brother's PC can reach the Toontown server.
    echo Run start_game_radmin_brother.bat next.
) else (
    echo FAILED: TCP port 7198 could not be reached.
    echo Check that both PCs are in the same Radmin network, Astron is running,
    echo and Setup_Radmin_Toontown_Host.bat was run on the host PC.
)
echo.
pause
exit /b %EXIT_CODE%
