param(
    [int]$DistrictCount = 5,
    [string]$DistrictsFile = '',
    [int]$BaseChannelStart = 401000000,
    [int]$ChannelsPerDistrict = 1000000,
    [int]$StateServer = 4002,
    [string]$MessageDirectorIp = '127.0.0.1:7199',
    [string]$EventLoggerIp = '127.0.0.1:7197'
)

$ErrorActionPreference = 'Stop'
$script:ManagedProcesses = New-Object System.Collections.Generic.List[object]
$script:ReportedExit = @{}
$script:Stopping = $false

function Write-ServerLine {
    param(
        [string]$Tag,
        [string]$Text,
        [string]$Color = 'Gray'
    )

    if ($null -eq $Text) {
        return
    }

    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    $line = '[{0}] {1,-14} {2}' -f $stamp, "[$Tag]", $Text
    try {
        Write-Host $line -ForegroundColor $Color
    } catch {
        Write-Output $line
    }
}

function Quote-CommandLineArg {
    param([string]$Value)

    if ($null -eq $Value -or $Value.Length -eq 0) {
        return '""'
    }

    if ($Value -notmatch '[\s"]') {
        return $Value
    }

    return '"' + ($Value -replace '"', '\"') + '"'
}

function Resolve-RepoRoot {
    return [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
}

function Resolve-PPythonPath {
    param([string]$RepoRoot)

    $candidates = New-Object System.Collections.Generic.List[string]
    $pathFile = Join-Path $RepoRoot 'PPYTHON_PATH'
    if (Test-Path -LiteralPath $pathFile) {
        $fromFile = (Get-Content -LiteralPath $pathFile -TotalCount 1).Trim().Trim('"')
        if (-not [string]::IsNullOrWhiteSpace($fromFile)) {
            $candidates.Add($fromFile)
        }
    }

    $candidates.Add('B:\Panda3D-1.11.0-x64\python\ppython.exe')
    $candidates.Add('B:\Panda3D-1.11.0-x64\python\python.exe')

    foreach ($candidate in $candidates) {
        if (-not [string]::IsNullOrWhiteSpace($candidate) -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }

    throw "Could not find Panda3D ppython/python. Create $pathFile with your Panda3D Python path, for example B:\Panda3D-1.11.0-x64\python\ppython.exe"
}

function Wait-TcpPort {
    param(
        [string]$HostName,
        [int]$Port,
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
            if ($client) {
                $client.Close()
            }
        }

        Start-Sleep -Milliseconds 200
    }

    return $false
}

function Start-LoggedProcess {
    param(
        [string]$Tag,
        [string]$FilePath,
        [string[]]$Arguments,
        [string]$WorkingDirectory,
        [string]$Color = 'Gray'
    )

    if (-not (Test-Path -LiteralPath $FilePath)) {
        throw "$Tag executable was not found: $FilePath"
    }

    $argumentString = ($Arguments | ForEach-Object { Quote-CommandLineArg ([string]$_) }) -join ' '

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.Arguments = $argumentString
    $psi.WorkingDirectory = $WorkingDirectory
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.EnvironmentVariables['PYTHONUNBUFFERED'] = '1'
    $psi.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'

    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $psi
    $process.EnableRaisingEvents = $true

    $stdoutHandler = [System.Diagnostics.DataReceivedEventHandler]{
        param([object]$sender, [System.Diagnostics.DataReceivedEventArgs]$eventArgs)
        if ($null -ne $eventArgs.Data) {
            Write-ServerLine -Tag $Tag -Text $eventArgs.Data -Color $Color
        }
    }.GetNewClosure()

    $stderrHandler = [System.Diagnostics.DataReceivedEventHandler]{
        param([object]$sender, [System.Diagnostics.DataReceivedEventArgs]$eventArgs)
        if ($null -ne $eventArgs.Data) {
            Write-ServerLine -Tag $Tag -Text $eventArgs.Data -Color 'Red'
        }
    }.GetNewClosure()

    $process.add_OutputDataReceived($stdoutHandler)
    $process.add_ErrorDataReceived($stderrHandler)

    if (-not $process.Start()) {
        throw "$Tag refused to start."
    }

    $process.BeginOutputReadLine()
    $process.BeginErrorReadLine()

    $script:ManagedProcesses.Add([pscustomobject]@{
        Tag = $Tag
        Process = $process
        StdoutHandler = $stdoutHandler
        StderrHandler = $stderrHandler
        Color = $Color
    }) | Out-Null

    Write-ServerLine -Tag $Tag -Text ("Started PID {0}: {1} {2}" -f $process.Id, $FilePath, $argumentString) -Color $Color
    return $process
}

function Stop-ManagedProcesses {
    if ($script:Stopping) {
        return
    }
    $script:Stopping = $true

    Write-ServerLine -Tag 'MANAGER' -Text 'Stopping server processes launched by this manager...' -Color 'DarkYellow'
    foreach ($entry in @($script:ManagedProcesses)) {
        $process = $entry.Process
        try {
            if ($process -and -not $process.HasExited) {
                Write-ServerLine -Tag $entry.Tag -Text ("Stopping PID {0}" -f $process.Id) -Color 'DarkYellow'
                Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
            }
        } catch {
        }
    }
}

function Get-Districts {
    param([string]$Path)

    $districts = New-Object System.Collections.Generic.List[object]
    $index = 0
    foreach ($rawLine in Get-Content -LiteralPath $Path) {
        $line = $rawLine.Trim()
        if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith('#')) {
            continue
        }

        $index++
        $districts.Add([pscustomobject]@{
            Index = $index
            Name = $line
            Channel = $BaseChannelStart + (($index - 1) * $ChannelsPerDistrict)
        }) | Out-Null
    }

    return $districts
}

$repoRoot = Resolve-RepoRoot
if ([string]::IsNullOrWhiteSpace($DistrictsFile)) {
    $DistrictsFile = Join-Path $repoRoot 'config\districts.txt'
}

$astronExe = Join-Path $repoRoot 'astron\win32\astrond.exe'
$astronConfig = Join-Path $repoRoot 'astron\config\astrond.yml'
$ppythonPath = Resolve-PPythonPath -RepoRoot $repoRoot
$districtsPath = [System.IO.Path]::GetFullPath($DistrictsFile)

Clear-Host
Write-Host '=====================================================================' -ForegroundColor Cyan
Write-Host ' Open Toontown Server Manager' -ForegroundColor Cyan
Write-Host ' Astron + UberDOG + AI districts in one live console' -ForegroundColor Cyan
Write-Host '=====================================================================' -ForegroundColor Cyan
Write-Host 'Press Ctrl+C to stop the server. Crash tracebacks/errors stay here.' -ForegroundColor DarkGray
Write-Host ''

try {
    Write-ServerLine -Tag 'MANAGER' -Text ("Repo root: $repoRoot") -Color 'Gray'
    Write-ServerLine -Tag 'MANAGER' -Text ("Panda Python: $ppythonPath") -Color 'Gray'

    Start-LoggedProcess -Tag 'ASTRON' -FilePath $astronExe -Arguments @('--loglevel', 'info', $astronConfig) -WorkingDirectory (Join-Path $repoRoot 'astron\win32') -Color 'Cyan' | Out-Null

    Write-ServerLine -Tag 'MANAGER' -Text 'Waiting for Astron Message Director at 127.0.0.1:7199...' -Color 'Gray'
    if (-not (Wait-TcpPort -HostName '127.0.0.1' -Port 7199 -TimeoutSeconds 45)) {
        throw 'Astron did not open 127.0.0.1:7199 within 45 seconds. Check the ASTRON output above.'
    }

    Start-LoggedProcess -Tag 'UBERDOG' -FilePath $ppythonPath -Arguments @('-u', '-m', 'toontown.uberdog.UDStart', '--base-channel', '1000000', '--max-channels', '999999', '--stateserver', "$StateServer", '--messagedirector-ip', $MessageDirectorIp, '--eventlogger-ip', $EventLoggerIp) -WorkingDirectory $repoRoot -Color 'Yellow' | Out-Null

    if (-not (Test-Path -LiteralPath $districtsPath)) {
        throw "District list was not found: $districtsPath"
    }

    $districts = @(Get-Districts -Path $districtsPath)
    if ($districts.Count -eq 0) {
        throw "No districts were found in: $districtsPath"
    }

    $countToStart = [Math]::Min([Math]::Max($DistrictCount, 1), $districts.Count)
    $selectedDistricts = @($districts | Select-Object -First $countToStart)
    Write-ServerLine -Tag 'MANAGER' -Text ("Starting $countToStart AI district(s)...") -Color 'Gray'

    foreach ($district in $selectedDistricts) {
        $aiTag = 'AI-{0}' -f $district.Index
        Write-ServerLine -Tag 'MANAGER' -Text ("Starting $aiTag: $($district.Name)") -Color 'Gray'
        Start-LoggedProcess -Tag $aiTag -FilePath $ppythonPath -Arguments @('-u', '-m', 'toontown.ai.AIStart', '--base-channel', "$($district.Channel)", '--max-channels', '999999', '--stateserver', "$StateServer", '--messagedirector-ip', $MessageDirectorIp, '--eventlogger-ip', $EventLoggerIp, '--district-name', $district.Name) -WorkingDirectory $repoRoot -Color 'Green' | Out-Null
        Start-Sleep -Milliseconds 250
    }

    Write-Host ''
    Write-ServerLine -Tag 'MANAGER' -Text 'Server is running. Live output from Astron, UberDOG, and AI will appear below.' -Color 'Green'

    while ($true) {
        $runningCount = 0
        foreach ($entry in @($script:ManagedProcesses)) {
            $process = $entry.Process
            if ($process -and -not $process.HasExited) {
                $runningCount++
                continue
            }

            if ($process -and -not $script:ReportedExit.ContainsKey($process.Id)) {
                $script:ReportedExit[$process.Id] = $true
                Write-ServerLine -Tag $entry.Tag -Text ("PID {0} exited with code {1}" -f $process.Id, $process.ExitCode) -Color 'Red'
            }
        }

        if ($runningCount -eq 0) {
            break
        }

        Start-Sleep -Milliseconds 250
    }

    Write-ServerLine -Tag 'MANAGER' -Text 'All launched server processes have exited.' -Color 'DarkYellow'
    exit 0
} catch {
    Write-ServerLine -Tag 'MANAGER' -Text $_.Exception.Message -Color 'Red'
    exit 1
} finally {
    Stop-ManagedProcesses
}
