# Temporary local-only inbound TCP diagnostic. No hotspot or mower changes.
param([Parameter(Mandatory=$true)][string]$RunDirectory)
$ErrorActionPreference = 'Stop'
$privateRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'private')) + '\'
$run = [IO.Path]::GetFullPath($RunDirectory)
if (-not $run.StartsWith($privateRoot,[StringComparison]::OrdinalIgnoreCase)) { throw 'Private run required.' }
$statePath = Join-Path $run 'firewall-state.json'
if (Test-Path -LiteralPath $statePath) { throw 'New firewall run required.' }
$state = [ordered]@{pid=$PID;phase='preflight';utc=[DateTime]::UtcNow.ToString('o')}
function Save-State { $state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8 }
$created = $false
$ruleName = 'MowerLanTest-' + [Guid]::NewGuid().ToString('N')
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not (New-Object Security.Principal.WindowsPrincipal($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Administrator approval required.' }
    $config = Get-Content -LiteralPath (Join-Path $run 'test-config.json') -Raw | ConvertFrom-Json
    $bindIp = [IPAddress]::Parse($config.bind)
    $octets = $bindIp.GetAddressBytes()
    if ($octets.Length -ne 4 -or $bindIp.ToString() -ne $config.bind -or -not ($octets[0] -eq 10 -or ($octets[0] -eq 172 -and $octets[1] -ge 16 -and $octets[1] -le 31) -or ($octets[0] -eq 192 -and $octets[1] -eq 168))) { throw 'Canonical private LAN address required.' }
    if ($config.mode -ne 'private-lan' -or $config.port -lt 1024 -or $config.port -gt 65535) { throw 'Wrong LAN test configuration.' }
    if (-not (Get-NetIPAddress -AddressFamily IPv4 | Where-Object IPAddress -eq $config.bind)) { throw 'Listener address is not assigned to this PC.' }
    $remote = 'LocalSubnet'
    if ($config.client_ip) { $remote = [IPAddress]::Parse($config.client_ip).ToString() }
    $python = Join-Path $PSScriptRoot 'tools\ble-venv\Scripts\python.exe'
    New-NetFirewallRule -Name $ruleName -DisplayName 'Temporary mower LAN diagnostic' -Direction Inbound -Action Allow -Protocol TCP -LocalAddress $config.bind -LocalPort $config.port -RemoteAddress $remote -Program $python -Profile Any | Out-Null
    $created = $true
    $state.ruleName = $ruleName; $state.phase = 'ready'; Save-State
    $deadline = [DateTime]::UtcNow.AddMinutes(20)
    while ([DateTime]::UtcNow -lt $deadline -and -not (Test-Path -LiteralPath (Join-Path $run 'stop-firewall'))) { Start-Sleep -Seconds 2 }
} catch {
    $state.error = $_.Exception.Message; $state.phase = 'error'
} finally {
    if ($created) {
        try { Remove-NetFirewallRule -Name $ruleName; $state.phase = 'removed' }
        catch { $state.cleanupError = $_.Exception.Message }
    }
    Save-State
}
