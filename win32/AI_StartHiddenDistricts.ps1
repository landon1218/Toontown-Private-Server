param(
    [Parameter(Mandatory = $true)]
    [string]$DistrictsFile,

    [Parameter(Mandatory = $true)]
    [string]$RepoRoot,

    [Parameter(Mandatory = $true)]
    [string]$SessionDir,

    [ValidateSet('All', 'Random', 'all', 'random')]
    [string]$Mode = 'Random',

    [int]$Count = 5,
    [int]$BaseChannelStart = 401000000,
    [int]$ChannelsPerDistrict = 1000000,
    [int]$TcpPort = 7199,
    [int]$TcpTimeoutSeconds = 45,
    [int]$LaunchSpacingMilliseconds = 50,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Escape-BatchValue {
    param([string]$Value)
    return ($Value -replace '"', '""')
}

function Clean-Field {
    param([string]$Value)
    return (($Value -replace '\|', '/') -replace "(`r|`n)", ' ')
}

function Write-StatusLine {
    param([object[]]$Fields)
    Write-Output (($Fields | ForEach-Object { Clean-Field ([string]$_) }) -join '|')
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
            if ($async.AsyncWaitHandle.WaitOne(500, $false)) {
                $client.EndConnect($async)
                return $true
            }
        } catch {
        } finally {
            if ($client) { $client.Close() }
        }

        Start-Sleep -Milliseconds 200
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

function Get-DistrictItems {
    param([string]$Path)

    $items = New-Object System.Collections.Generic.List[object]
    $index = 0
    foreach ($rawLine in Get-Content -LiteralPath $Path) {
        $line = $rawLine.Trim()
        if ([string]::IsNullOrWhiteSpace($line)) {
            continue
        }
        if ($line.StartsWith('#')) {
            continue
        }

        $index++
        $items.Add([pscustomobject]@{
            Index = $index
            Name = $line
            Channel = $BaseChannelStart + (($index - 1) * $ChannelsPerDistrict)
        })
    }

    return $items
}

function Get-TrackedDistrictPid {
    param(
        [string]$Path,
        [string]$DistrictName
    )

    if (-not (Test-Path -LiteralPath $Path)) {
        return 0
    }

    foreach ($line in Get-Content -LiteralPath $Path) {
        $parts = $line -split '\|', 4
        if ($parts.Count -lt 2) {
            continue
        }

        if ($parts[1] -ieq $DistrictName -and $parts[0] -match '^\d+$') {
            $pidValue = [int]$parts[0]
            if (Get-Process -Id $pidValue -ErrorAction SilentlyContinue) {
                return $pidValue
            }
        }
    }

    return 0
}

function New-DistrictRunner {
    param(
        [string]$DistrictName,
        [int]$BaseChannel,
        [string]$LogPath,
        [string]$RunnerPath
    )

    $escapedRepoRoot = Escape-BatchValue $RepoRoot
    $escapedWorker = Escape-BatchValue $script:Worker
    $escapedDistrict = Escape-BatchValue $DistrictName
    $escapedLogPath = Escape-BatchValue $LogPath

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

    Set-Content -LiteralPath $RunnerPath -Value $runner -Encoding ASCII
}

function Start-District {
    param(
        [string]$DistrictName,
        [int]$BaseChannel,
        [string]$PidFile,
        [string]$DistrictPidFile
    )

    $alreadyPid = Get-TrackedDistrictPid -Path $DistrictPidFile -DistrictName $DistrictName
    if ($alreadyPid -gt 0) {
        Write-StatusLine @('ALREADY', $alreadyPid, $BaseChannel, $DistrictName)
        return
    }

    $safeName = $DistrictName -replace '[^\w.-]+', '_'
    if ([string]::IsNullOrWhiteSpace($safeName)) {
        $safeName = 'district'
    }

    $logPath = Join-Path $script:AiLogDir "$safeName.log"
    $runnerPath = Join-Path $SessionDir ("ai_{0}_{1}.cmd" -f $safeName, $BaseChannel)

    if ($DryRun) {
        Write-StatusLine @('DRYRUN', 0, $BaseChannel, $DistrictName, $runnerPath)
        return
    }

    New-DistrictRunner -DistrictName $DistrictName -BaseChannel $BaseChannel -LogPath $logPath -RunnerPath $runnerPath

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

    Add-Content -LiteralPath $PidFile -Value $process.Id
    Add-Content -LiteralPath $DistrictPidFile -Value "$($process.Id)|$DistrictName|$BaseChannel|$logPath"
    Write-StatusLine @('STARTED', $process.Id, $BaseChannel, $DistrictName)

    if ($LaunchSpacingMilliseconds -gt 0) {
        Start-Sleep -Milliseconds $LaunchSpacingMilliseconds
    }
}

try {
    $RepoRoot = [System.IO.Path]::GetFullPath($RepoRoot)
    $SessionDir = [System.IO.Path]::GetFullPath($SessionDir)
} catch {
}

$script:AiLogDir = Join-Path $RepoRoot 'logs\ai'
$script:Worker = Join-Path $PSScriptRoot 'start_ai_server.bat'
$pidFile = Join-Path $SessionDir 'ai-pids.txt'
$districtPidFile = Join-Path $SessionDir 'ai-districts.txt'

try {
    New-Item -ItemType Directory -Force -Path $script:AiLogDir, $SessionDir | Out-Null

    if (-not (Test-Path -LiteralPath $DistrictsFile)) {
        throw "District file not found: $DistrictsFile"
    }

    if (-not (Test-Path -LiteralPath $script:Worker)) {
        throw "Missing worker batch file: $script:Worker"
    }

    $items = @(Get-DistrictItems -Path $DistrictsFile)
    if ($items.Count -le 0) {
        Write-StatusLine @('SUMMARY', 0, 0, 0)
        exit 0
    }

    if ($Mode -ieq 'All') {
        $selected = @($items)
    } else {
        $take = [Math]::Min([Math]::Max(1, $Count), $items.Count)
        if ($take -eq $items.Count) {
            $selected = @($items)
        } else {
            $selected = @($items | Get-Random -Count $take)
        }
    }

    if (-not $DryRun) {
        Write-StatusLine @('INFO', 0, 0, "Waiting for Message Director 127.0.0.1:$TcpPort...")
        if (-not (Wait-TcpPort -HostName '127.0.0.1' -Port $TcpPort -TimeoutSeconds $TcpTimeoutSeconds)) {
            $message = "Message Director 127.0.0.1:$TcpPort did not open within $TcpTimeoutSeconds seconds. Start Astron before starting districts."
            foreach ($district in $selected) {
                Write-StartError "Failed to start '$($district.Name)' on channel $($district.Channel): $message"
                Write-StatusLine @('FAILED', 0, $district.Channel, $district.Name, $message)
            }
            Write-StatusLine @('SUMMARY', $selected.Count, 0, $selected.Count)
            exit 1
        }
        Write-StatusLine @('INFO', 0, 0, 'Message Director is ready. Launching districts...')
    }

    $started = 0
    $failed = 0
    foreach ($district in $selected) {
        try {
            Start-District -DistrictName $district.Name -BaseChannel $district.Channel -PidFile $pidFile -DistrictPidFile $districtPidFile
            $started++
        } catch {
            $failed++
            $message = $_.Exception.Message
            Write-StartError "Failed to start '$($district.Name)' on channel $($district.Channel): $message"
            Write-StatusLine @('FAILED', 0, $district.Channel, $district.Name, $message)
        }
    }

    Write-StatusLine @('SUMMARY', $selected.Count, $started, $failed)
    if ($failed -gt 0) {
        exit 1
    }

    exit 0
} catch {
    $message = $_.Exception.Message
    Write-StartError $message
    Write-StatusLine @('FAILED', 0, 0, 'bulk district launcher', $message)
    Write-StatusLine @('SUMMARY', 1, 0, 1)
    Write-Error $_
    exit 1
}
