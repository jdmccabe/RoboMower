# Temporary per-session AP; leaves persistent Windows hotspot configuration intact.
param([Parameter(Mandatory=$true)][string]$RunDirectory, [switch]$ReuseJoinDetails)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'private')) + '\'
$run = [IO.Path]::GetFullPath($RunDirectory)
if (-not $run.StartsWith($root,[StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $run -PathType Container)) { throw 'Run directory must exist under private.' }
$stateFile = Join-Path $run 'hotspot.json'
if (Test-Path -LiteralPath $stateFile) { throw 'New run directory required.' }
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringSessionAccessPointConfiguration,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await-Operation($operation) {
    $task = $asTask.MakeGenericMethod([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult]).Invoke($null,@($operation))
    if (-not $task.Wait(45000)) { throw 'Hotspot operation timed out; inspect live state before retrying.' }
    return $task.Result
}
function Await-Action($operation) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and -not $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
    $task = $method.Invoke($null,@($operation))
    if (-not $task.Wait(10000)) { throw 'Hotspot timeout-setting operation timed out.' }
    $task.GetAwaiter().GetResult()
}
$profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
$manager = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile)
if ($manager.TetheringOperationalState.ToString() -ne 'Off') { throw 'Existing hotspot is not Off; leaving it untouched.' }
$config = New-Object Windows.Networking.NetworkOperators.NetworkOperatorTetheringSessionAccessPointConfiguration
$config.Ssid = 'MowerCapture-' + (Split-Path $run -Leaf).Substring((Split-Path $run -Leaf).Length - 6)
$bytes = New-Object byte[] 18
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($bytes)
$rng.Dispose()
$config.Passphrase = [Convert]::ToBase64String($bytes).Replace('+','A').Replace('/','B')
if ($ReuseJoinDetails) {
    $details = Get-Content -LiteralPath (Join-Path $run 'join-hotspot.txt')
    $ssidLine = @($details | Where-Object { $_ -like 'Network: MowerCapture-*' })
    $passLine = @($details | Where-Object { $_ -like 'Password: *' })
    if ($ssidLine.Count -ne 1 -or $passLine.Count -ne 1) { throw 'Invalid previous temporary connection details.' }
    $config.Ssid = $ssidLine[0].Substring(9)
    $config.Passphrase = $passLine[0].Substring(10)
}
$config.Band = [Windows.Networking.NetworkOperators.TetheringWiFiBand]::TwoPointFourGigahertz
$config.AuthenticationKind = [Windows.Networking.NetworkOperators.TetheringWiFiAuthenticationKind]::Wpa2
$report = [ordered]@{utc=[DateTime]::UtcNow.ToString('o');pid=$PID;ssid=$config.Ssid;phase='starting';perSession=$true;expiresUtc=[DateTime]::UtcNow.AddMinutes(30).ToString('o')}
function Save-State { $report | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $stateFile -Encoding UTF8 }
Save-State
$started = $false
$timeoutChanged = $false
try {
    $report.originalIdleTimeoutEnabled = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::IsNoConnectionsTimeoutEnabled()
    if ($report.originalIdleTimeoutEnabled) {
        Await-Action ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::DisableNoConnectionsTimeoutAsync())
        $timeoutChanged = $true
    }
    $result = Await-Operation ($manager.StartTetheringAsync($config))
    $report.operationStatus = $result.Status.ToString()
    if ($report.operationStatus -ne 'Success') { throw ('Hotspot start failed: ' + $report.operationStatus) }
    $started = $true
    $report.phase = 'ready'
    $report.state = $manager.TetheringOperationalState.ToString()
    @("Temporary mower capture Wi-Fi", "Network: $($config.Ssid)", "Password: $($config.Passphrase)", '2.4 GHz / WPA2. Join from Automower Connect; leave your phone on its usual network.', 'Expires after 30 minutes. Do not remove the mower''s saved home network.') | Set-Content -LiteralPath (Join-Path $run 'join-hotspot.txt') -Encoding UTF8
    Save-State
    $until = [DateTime]::UtcNow.AddMinutes(30)
    while ([DateTime]::UtcNow -lt $until -and -not (Test-Path -LiteralPath (Join-Path $run 'stop-hotspot'))) {
        if ($manager.TetheringOperationalState.ToString() -eq 'Off') { $report.phase = 'stopped_externally'; break }
        Start-Sleep -Seconds 2
    }
} catch {
    $report.error = $_.Exception.Message
    $report.phase = 'error'
} finally {
    if ($started -and $manager.TetheringOperationalState.ToString() -eq 'On') {
        $result = Await-Operation ($manager.StopTetheringAsync())
        $report.stopStatus = $result.Status.ToString()
        $report.phase = 'stopped'
    }
    $report.state = $manager.TetheringOperationalState.ToString()
    $report.finishedUtc = [DateTime]::UtcNow.ToString('o')
    if ($timeoutChanged) {
        Await-Action ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::EnableNoConnectionsTimeoutAsync())
        $report.idleTimeoutRestored = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::IsNoConnectionsTimeoutEnabled()
    }
    Save-State
}
