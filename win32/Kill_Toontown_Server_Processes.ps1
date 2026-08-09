param(
    [string]$RepoRoot = ''
)

$ErrorActionPreference = 'SilentlyContinue'

if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    $RepoRoot = Join-Path $PSScriptRoot '..'
}

try {
    $RepoRoot = [System.IO.Path]::GetFullPath($RepoRoot)
} catch {
}

function Write-KillLine {
    param([string]$Text)
    Write-Host $Text
}

function Stop-ServerProcess {
    param([object]$ProcessInfo, [string]$Reason)

    if ($null -eq $ProcessInfo -or $null -eq $ProcessInfo.ProcessId) {
        return
    }

    Write-KillLine ("Stopping PID {0} ({1}) - {2}" -f $ProcessInfo.ProcessId, $ProcessInfo.Name, $Reason)
    try {
        Stop-Process -Id $ProcessInfo.ProcessId -Force -ErrorAction SilentlyContinue
    } catch {
        cmd /c "taskkill /PID $($ProcessInfo.ProcessId) /T /F >nul 2>nul" | Out-Null
    }
}

$processes = @(Get-CimInstance Win32_Process)

foreach ($proc in $processes) {
    $name = [string]$proc.Name
    $cmd = [string]$proc.CommandLine
    $exe = [string]$proc.ExecutablePath

    if ($name -ieq 'astrond.exe') {
        if ([string]::IsNullOrWhiteSpace($exe) -or $exe.StartsWith((Join-Path $RepoRoot 'astron'), [System.StringComparison]::OrdinalIgnoreCase)) {
            Stop-ServerProcess -ProcessInfo $proc -Reason 'Astron server'
        }
        continue
    }

    if ($name -match '^(python|pythonw|ppython)\.exe$') {
        if ($cmd -match 'toontown\.ai\.AIStart' -or $cmd -match 'toontown\.uberdog\.UDStart') {
            Stop-ServerProcess -ProcessInfo $proc -Reason 'Toontown server Python module'
        }
        continue
    }

    if ($name -ieq 'cmd.exe' -and $cmd -match 'logs\\ai_manager\\.*\\ai_.*\.cmd') {
        Stop-ServerProcess -ProcessInfo $proc -Reason 'old hidden AI district runner'
    }
}
