param(
    [Parameter(Mandatory = $true)]
    [string]$DistrictsFile,

    [int]$Count = 5
)

$ErrorActionPreference = 'Stop'

$items = New-Object System.Collections.Generic.List[object]
$index = 0
foreach ($rawLine in Get-Content -LiteralPath $DistrictsFile) {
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
    })
}

if ($items.Count -le 0) {
    exit 0
}

$take = [Math]::Min([Math]::Max(1, $Count), $items.Count)
if ($take -eq $items.Count) {
    $selected = @($items | ForEach-Object { $_ })
} else {
    $selected = @($items | Get-Random -Count $take)
}
$selected | ForEach-Object {
    '{0}|{1}' -f $_.Index, $_.Name
}
