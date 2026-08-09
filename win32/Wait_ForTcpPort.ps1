param(
    [string]$HostName = '127.0.0.1',
    [int]$Port = 7199,
    [int]$TimeoutSeconds = 15
)

$ErrorActionPreference = 'SilentlyContinue'

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    $client = $null
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $async = $client.BeginConnect($HostName, $Port, $null, $null)
        if ($async.AsyncWaitHandle.WaitOne(250, $false)) {
            $client.EndConnect($async)
            exit 0
        }
    } catch {
    } finally {
        if ($client) {
            $client.Close()
        }
    }

    Start-Sleep -Milliseconds 100
}

Write-Error "Timed out waiting for ${HostName}:$Port after $TimeoutSeconds seconds."
exit 1
