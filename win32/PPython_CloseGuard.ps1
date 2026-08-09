param(
    [Parameter(Mandatory = $true)]
    [int]$ParentPid,

    [Parameter(Mandatory = $true)]
    [int]$ChildPid
)

$ErrorActionPreference = 'SilentlyContinue'

while ($true) {
    $child = Get-Process -Id $ChildPid -ErrorAction SilentlyContinue
    if (-not $child) {
        exit 0
    }

    $parent = Get-Process -Id $ParentPid -ErrorAction SilentlyContinue
    if (-not $parent) {
        & taskkill.exe /PID $ChildPid /T /F | Out-Null
        exit 0
    }

    Start-Sleep -Milliseconds 250
}
