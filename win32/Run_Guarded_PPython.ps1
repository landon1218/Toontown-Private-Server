param(
    [Parameter(Mandatory = $true)]
    [int]$ParentPid,

    [Parameter(Mandatory = $true)]
    [string]$PpythonPath,

    [Parameter(Mandatory = $true)]
    [string]$WorkingDirectory,

    [Parameter(Mandatory = $true)]
    [string]$Module,

    [string]$ArgsFile = '',

    [Parameter(Position = 0, ValueFromRemainingArguments = $true)]
    [object[]]$ArgsList = @()
)

$ErrorActionPreference = 'Stop'

function Quote-CommandLineArg {
    param([string]$Value)

    if ($null -eq $Value -or $Value.Length -eq 0) {
        return '""'
    }

    if ($Value -notmatch '[\s"]') {
        return $Value
    }

    # Good enough for these launcher args: preserve spaces and embedded quotes.
    return '"' + ($Value -replace '"', '\"') + '"'
}

$guardScript = Join-Path $PSScriptRoot 'PPython_CloseGuard.ps1'

$resolvedArgs = @()
if ($ArgsFile -and (Test-Path -LiteralPath $ArgsFile)) {
    $resolvedArgs += Get-Content -LiteralPath $ArgsFile
}
if ($ArgsList) {
    $resolvedArgs += @($ArgsList | ForEach-Object { [string]$_ })
}

# Windows PowerShell can otherwise try to bind Python-style options such as
# --base-channel as PowerShell parameters before they reach the wrapped
# ppython.exe. The start scripts now prefer -ArgsFile, but keeping this script
# permissive prevents old launchers from dying on numeric values like 430000000.

$allArgs = @('-m', $Module) + $resolvedArgs
$argumentString = ($allArgs | ForEach-Object { Quote-CommandLineArg $_ }) -join ' '

$process = Start-Process -FilePath $PpythonPath `
                         -ArgumentList $argumentString `
                         -WorkingDirectory $WorkingDirectory `
                         -NoNewWindow `
                         -PassThru

Start-Process -FilePath powershell.exe `
              -WindowStyle Hidden `
              -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $guardScript, '-ParentPid', "$ParentPid", '-ChildPid', "$($process.Id)") | Out-Null

$process.WaitForExit()
exit $process.ExitCode
