[CmdletBinding()]
param(
    [string]$RadminIp = '26.96.33.168',
    [ValidateRange(1, 65535)]
    [int]$ClientPort = 7198
)

$ErrorActionPreference = 'Stop'

function Write-Step {
    param([string]$Message)
    Write-Host "`n== $Message ==" -ForegroundColor Cyan
}

$rootDir = Split-Path -Parent $PSScriptRoot
$astronConfig = Join-Path $rootDir 'astron\config\astrond.yml'
$ruleName = "Open Toontown - Radmin ClientAgent $ClientPort"

Write-Step 'Checking the Radmin VPN address'
$radminAddress = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $RadminIp -ErrorAction SilentlyContinue
if ($radminAddress) {
    Write-Host "Found $RadminIp on interface: $($radminAddress.InterfaceAlias)" -ForegroundColor Green
} else {
    Write-Warning "Windows does not currently show $RadminIp on a network adapter. Open Radmin VPN and verify that this is still the host IP."
}

Write-Step 'Checking Astron ClientAgent configuration'
if (-not (Test-Path -LiteralPath $astronConfig)) {
    throw "Could not find Astron configuration: $astronConfig"
}

$configText = Get-Content -LiteralPath $astronConfig -Raw
$clientAgentMatch = [regex]::Match(
    $configText,
    '(?ms)^\s*-\s+type:\s*clientagent\s*$.*?^\s*bind:\s*([^\r\n#]+)'
)
if (-not $clientAgentMatch.Success) {
    throw 'Could not locate the clientagent bind setting in astron/config/astrond.yml.'
}

$clientAgentBind = $clientAgentMatch.Groups[1].Value.Trim().Trim('"').Trim("'")
$allowedBinds = @(
    "0.0.0.0:$ClientPort",
    "$RadminIp`:$ClientPort",
    "[::]:$ClientPort"
)
if ($allowedBinds -notcontains $clientAgentBind) {
    throw "Astron ClientAgent is bound to '$clientAgentBind'. It must be 0.0.0.0:$ClientPort or $RadminIp`:$ClientPort for Radmin clients."
}
Write-Host "Astron ClientAgent bind is correct: $clientAgentBind" -ForegroundColor Green

Write-Step 'Creating the Windows Firewall rule'
Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue |
    Remove-NetFirewallRule -ErrorAction SilentlyContinue

$firewallParameters = @{
    DisplayName   = $ruleName
    Description   = 'Allows Open Toontown clients on Radmin VPN to reach Astron ClientAgent.'
    Direction     = 'Inbound'
    Action        = 'Allow'
    Enabled       = 'True'
    Profile       = 'Any'
    Protocol      = 'TCP'
    LocalPort     = $ClientPort
    LocalAddress  = $RadminIp
    RemoteAddress = '26.0.0.0/8'
}
New-NetFirewallRule @firewallParameters | Out-Null
Write-Host "Allowed TCP $ClientPort on $RadminIp for Radmin VPN addresses only." -ForegroundColor Green

Write-Step 'Checking whether Astron is running'
$listener = Get-NetTCPConnection -State Listen -LocalPort $ClientPort -ErrorAction SilentlyContinue |
    Where-Object { $_.LocalAddress -in @('0.0.0.0', '::', $RadminIp) }

if ($listener) {
    $addresses = ($listener | Select-Object -ExpandProperty LocalAddress -Unique) -join ', '
    Write-Host "Astron is listening on TCP $ClientPort at: $addresses" -ForegroundColor Green
} else {
    Write-Host "The firewall is ready, but nothing is listening on TCP $ClientPort yet." -ForegroundColor Yellow
    Write-Host 'Start Astron, then UberDOG, then your AI districts.' -ForegroundColor Yellow
}

Write-Step 'Host setup complete'
Write-Host "Your brother's client should use GAME_SERVER=$RadminIp`:$ClientPort" -ForegroundColor Green
Write-Host 'Your own normal start_game.bat can continue using 127.0.0.1.'
Write-Host 'No router port forwarding is needed for Radmin VPN.'
