# Owner-attended Windows approval only. No mower connection or firmware action.
param([switch]$Preview)
$ErrorActionPreference = 'Stop'
$run = Join-Path $PSScriptRoot 'private\owner-wifi-approval-20261114\firewall'
$helper = Join-Path $PSScriptRoot 'allow_wifi_transport.ps1'
$expectedHelper = '0a4cb4e05e13a5cbc5c3ad896ecb3b9a9536c1fc6e7e143d8c12eb5faee3e808'
if ((Get-FileHash -LiteralPath $helper -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expectedHelper) {
    throw 'The qualified firewall helper changed. Ask Codex to review it before opening approval.'
}
$config = Get-Content -LiteralPath (Join-Path $run 'test-config.json') -Raw | ConvertFrom-Json
if ($config.mode -ne 'private-lan' -or $config.bind -ne '192.168.50.10' -or $config.port -ne 59747 -or $config.client_network -ne '192.168.1.0/24' -or $config.client_ip) {
    throw 'The prepared local-network test configuration changed.'
}
if (Test-Path -LiteralPath (Join-Path $run 'firewall-state.json')) {
    throw 'This approval attempt has already been used. Ask Codex to inspect its result; do not delete it.'
}
if ($Preview) {
    [pscustomobject]@{action='Preview only; nothing launched';bind=$config.bind;port=$config.port;remote='LocalSubnet';program=(Join-Path $PSScriptRoot 'tools\ble-venv\Scripts\python.exe');maximum_minutes=20;firmware_actions=0}
    return
}
$arguments = @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',('"'+$helper+'"'),'-RunDirectory',('"'+$run+'"'))
try {
    Start-Process -FilePath powershell.exe -ArgumentList $arguments -Verb RunAs -WindowStyle Hidden -ErrorAction Stop | Out-Null
    Write-Output 'Windows accepted the launch. Tell Codex after approving; it will verify that the rule is ready.'
    Write-Output 'The helper removes its temporary rule after 20 minutes, or sooner when Codex finishes.'
} catch {
    Write-Output ('Windows approval failed: ' + $_.Exception.Message)
    Write-Output ('Error type: ' + $_.Exception.GetType().FullName + '; HRESULT: ' + $_.Exception.HResult)
    if ($_.Exception.InnerException) { Write-Output ('Details: ' + $_.Exception.InnerException.Message) }
    exit 1
}
