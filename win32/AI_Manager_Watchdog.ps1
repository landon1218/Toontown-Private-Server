param(
    [Parameter(Mandatory = $true)]
    [int]$ManagerPid,

    [Parameter(Mandatory = $true)]
    [string]$SessionDir,

    [string]$RepoRoot = ''
)

$ErrorActionPreference = 'SilentlyContinue'

function Stop-ProcessTreeById {
    param([int]$ProcessId)
    if ($ProcessId -gt 0) {
        & taskkill.exe /PID $ProcessId /T /F | Out-Null
    }
}

function Stop-TrackedDistricts {
    $pidFile = Join-Path $SessionDir 'ai-pids.txt'
    $districtPidFile = Join-Path $SessionDir 'ai-districts.txt'

    if (Test-Path $pidFile) {
        Get-Content $pidFile | ForEach-Object {
            $pidText = $_.Trim()
            if ($pidText -match '^\d+$') {
                Stop-ProcessTreeById -ProcessId ([int]$pidText)
            }
        }
    }

    if (Test-Path $districtPidFile) {
        Get-Content $districtPidFile | ForEach-Object {
            $pidText = ($_ -split '\|')[0].Trim()
            if ($pidText -match '^\d+$') {
                Stop-ProcessTreeById -ProcessId ([int]$pidText)
            }
        }
    }
}

function Stop-OrphanedAiProcesses {
    $repoNeedle = $null
    if ($RepoRoot) {
        try {
            $repoNeedle = [System.IO.Path]::GetFullPath($RepoRoot).TrimEnd('\')
        } catch {
            $repoNeedle = $RepoRoot.TrimEnd('\')
        }
    }

    Get-CimInstance Win32_Process | Where-Object {
        $cmd = $_.CommandLine
        if (-not $cmd) { return $false }

        $isAiPython = $cmd -like '*toontown.ai.AIStart*'
        $isAiLauncher = $cmd -like '*start_ai_server.bat*--run-district*'
        $isHiddenStarter = $cmd -like '*AI_StartHiddenDistrict.ps1*'
        if (-not ($isAiPython -or $isAiLauncher -or $isHiddenStarter)) {
            return $false
        }

        if ($repoNeedle) {
            return ($cmd -like "*$repoNeedle*" -or $isAiPython)
        }

        return $true
    } | ForEach-Object {
        Stop-ProcessTreeById -ProcessId ([int]$_.ProcessId)
    }
}

try {
    Wait-Process -Id $ManagerPid
} catch {
    # If the manager closed before this watchdog fully started, cleanup anyway.
}

# Multiple cleanup passes handle the race where the user closes the command
# windows while districts are still being spawned and written to the pid file.
for ($i = 0; $i -lt 20; $i++) {
    Stop-TrackedDistricts
    Stop-OrphanedAiProcesses
    Start-Sleep -Milliseconds 250
}

Remove-Item -LiteralPath $SessionDir -Recurse -Force
