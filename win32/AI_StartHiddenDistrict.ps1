param(
    [Parameter(Mandatory = $true)]
    [string]$DistrictName,

    [Parameter(Mandatory = $true)]
    [int]$BaseChannel,

    [Parameter(Mandatory = $true)]
    [string]$RepoRoot,

    [Parameter(Mandatory = $true)]
    [string]$SessionDir,

    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Escape-BatchValue {
    param([string]$Value)
    return ($Value -replace '"', '""')
}


function Wait-TcpPort {
    param(
        [string]$HostName = '127.0.0.1',
        [int]$Port = 7199,
        [int]$TimeoutSeconds = 45
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $client = $null
        try {
            $client = New-Object System.Net.Sockets.TcpClient
            $async = $client.BeginConnect($HostName, $Port, $null, $null)
            if ($async.AsyncWaitHandle.WaitOne(1000, $false)) {
                $client.EndConnect($async)
                return $true
            }
        } catch {
            # Astron is still coming up.
        } finally {
            if ($client) { $client.Close() }
        }
        Start-Sleep -Milliseconds 500
    }

    return $false
}

function Write-StartError {
    param([string]$Message)
    try {
        New-Item -ItemType Directory -Force -Path $script:AiLogDir | Out-Null
        $errorLog = Join-Path $script:AiLogDir 'ai_start_errors.log'
        Add-Content -LiteralPath $errorLog -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $Message"
    } catch {}
}

try {
    $RepoRoot = [System.IO.Path]::GetFullPath($RepoRoot)
    $SessionDir = [System.IO.Path]::GetFullPath($SessionDir)
} catch {
    # Keep the original strings if Windows path normalization is not available.
}

$script:AiLogDir = Join-Path $RepoRoot 'logs\ai'

try {
    New-Item -ItemType Directory -Force -Path $script:AiLogDir, $SessionDir | Out-Null

    $safeName = $DistrictName -replace '[^\w.-]+', '_'
    if ([string]::IsNullOrWhiteSpace($safeName)) {
        $safeName = 'district'
    }

    $logPath = Join-Path $script:AiLogDir "$safeName.log"
    $worker = Join-Path $PSScriptRoot 'start_ai_server.bat'
    $pidFile = Join-Path $SessionDir 'ai-pids.txt'
    $districtPidFile = Join-Path $SessionDir 'ai-districts.txt'
    $runnerPath = Join-Path $SessionDir ("ai_{0}_{1}.cmd" -f $safeName, $BaseChannel)

    if (-not (Test-Path -LiteralPath $worker)) {
        throw "Missing worker batch file: $worker"
    }

    $escapedRepoRoot = Escape-BatchValue $RepoRoot
    $escapedWorker = Escape-BatchValue $worker
    $escapedDistrict = Escape-BatchValue $DistrictName
    $escapedLogPath = Escape-BatchValue $logPath

    $runner = @(
        '@echo off',
        'setlocal EnableExtensions EnableDelayedExpansion',
        "cd /d `"$escapedRepoRoot`"",
        "echo.>> `"$escapedLogPath`"",
        "echo ==== AI manager requested district $escapedDistrict on channel $BaseChannel at %DATE% %TIME% ====>> `"$escapedLogPath`"",
        "call `"$escapedWorker`" --run-district `"$escapedDistrict`" `"$BaseChannel`" >> `"$escapedLogPath`" 2>&1",
        'set "EXIT_CODE=%ERRORLEVEL%"',
        "echo ==== District $escapedDistrict launcher exited with code !EXIT_CODE! at %DATE% %TIME% ====>> `"$escapedLogPath`"",
        'exit /b !EXIT_CODE!'
    )

    if ($DryRun) {
        Write-Output "DRY RUN runner: $runnerPath"
        $runner | ForEach-Object { Write-Output $_ }
        Write-Output "SESSION $SessionDir"
        exit 0
    }

    if (-not (Wait-TcpPort -HostName '127.0.0.1' -Port 7199 -TimeoutSeconds 45)) {
        throw "Message Director 127.0.0.1:7199 did not open within 45 seconds. Start Astron before starting districts."
    }

    Set-Content -LiteralPath $runnerPath -Value $runner -Encoding ASCII

    # Use System.Diagnostics.Process instead of Start-Process here. It gives a
    # reliable PID on Windows and avoids the fragile nested /s /c quoting that
    # was making the manager report every launch as failed.
    $cmd = $env:ComSpec
    if ([string]::IsNullOrWhiteSpace($cmd)) {
        $cmd = 'cmd.exe'
    }

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $cmd
    $psi.Arguments = '/d /s /c ""' + $runnerPath + '""'
    $psi.WorkingDirectory = $RepoRoot
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true

    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $psi
    if (-not $process.Start()) {
        throw "cmd.exe refused to start the generated runner: $runnerPath"
    }

    $process.StandardOutput.Close()
    $process.StandardError.Close()

    Add-Content -LiteralPath $pidFile -Value $process.Id
    Add-Content -LiteralPath $districtPidFile -Value "$($process.Id)|$DistrictName|$BaseChannel|$logPath"

    # Keep stdout machine-readable for AI_Manager.bat.
    Write-Output $process.Id
    exit 0
} catch {
    Write-StartError "Failed to start '$DistrictName' on channel ${BaseChannel}: $($_.Exception.Message)"
    Write-Error $_
    exit 1
}
