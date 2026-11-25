# One temporary inbound rule, restricted to the verified mower and local TLS listener.
param([Parameter(Mandatory=$true)][string]$RunDirectory)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'private')) + '\'
$run = [IO.Path]::GetFullPath($RunDirectory)
if (-not $run.StartsWith($root,[StringComparison]::OrdinalIgnoreCase)) { throw 'Private run required.' }
$statePath = Join-Path $run 'firewall-state.json'
if (Test-Path -LiteralPath $statePath) { throw 'New firewall run required.' }
$state = [ordered]@{pid=$PID;phase='preflight';utc=[DateTime]::UtcNow.ToString('o')}
function Save-State { $state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8 }
$created = $false
$ruleName = 'MowerTlsTest-' + [Guid]::NewGuid().ToString('N')
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not (New-Object Security.Principal.WindowsPrincipal($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Administrator approval required.' }
    $config = Get-Content -LiteralPath (Join-Path $run 'test-config.json') -Raw | ConvertFrom-Json
    if ($config.client_ip -notmatch '^192\.168\.137\.(\d{1,3})$' -or [int]$Matches[1] -lt 2 -or [int]$Matches[1] -gt 254) { throw 'Invalid mower IP.' }
    $null = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
    $null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
    $profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
    $manager = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile)
    $clients = @($manager.GetTetheringClients())
    if ($clients.Count -ne 1 -or $clients[0].MacAddress.ToLower().Replace('-',':') -ne '02:00:00:00:00:02' -or @($clients[0].HostNames | ForEach-Object { $_.CanonicalName }) -notcontains $config.client_ip) { throw 'Sole mower client does not match.' }
    New-NetFirewallRule -Name $ruleName -DisplayName 'Temporary mower TLS diagnostic' -Direction Inbound -Action Allow -Protocol TCP -LocalAddress 192.168.51.1 -LocalPort 8443 -RemoteAddress $config.client_ip -Profile Any | Out-Null
    $created = $true
    $state.ruleName = $ruleName
    $state.phase = 'ready'
    Save-State
    $deadline = [DateTime]::UtcNow.AddMinutes(20)
    while ([DateTime]::UtcNow -lt $deadline -and -not (Test-Path -LiteralPath (Join-Path $run 'stop-firewall'))) { Start-Sleep -Seconds 2 }
} catch {
    $state.error = $_.Exception.Message
    $state.phase = 'error'
} finally {
    if ($created) {
        try {
            Remove-NetFirewallRule -Name $ruleName
            $state.phase = 'removed'
        } catch { $state.cleanupError = $_.Exception.Message }
    }
    Save-State
}
