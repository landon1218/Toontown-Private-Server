@echo off
title Open Toontown - Toon Bots Log
cd..

rem Live view of the Toon Bot service log. The bots themselves run inside the
rem AI district server process (want-bots in etc/Configrc.prc); every bot
rem event is written to logs\bots\bots.log and streamed here.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$p = 'logs\bots\bots.log';" ^
  "Write-Host '[Toon Bots] Waiting for the AI server to open the bot log...' -ForegroundColor Yellow;" ^
  "while (-not (Test-Path -LiteralPath $p)) { Start-Sleep -Milliseconds 500 };" ^
  "Write-Host ('[Toon Bots] Streaming ' + $p) -ForegroundColor Green;" ^
  "Get-Content -LiteralPath $p -Wait -Tail 60"

pause
