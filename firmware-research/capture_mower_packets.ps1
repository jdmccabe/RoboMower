# One bounded, mower-IP-filtered capture. Launch through UAC, never a general command broker.
param([Parameter(Mandatory=$true)][string]$RunDirectory, [switch]$HotspotOnly)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'private')) + '\'
$run = [IO.Path]::GetFullPath($RunDirectory)
if (-not $run.StartsWith($root,[StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $run -PathType Container)) { throw 'Existing private run directory required.' }
$stateFile = Join-Path $run 'capture-state.json'
if (Test-Path -LiteralPath $stateFile) { throw 'New capture run required.' }
$state = [ordered]@{utc=[DateTime]::UtcNow.ToString('o');pid=$PID;phase='preflight';captureStarted=$false}
$pktmon = Join-Path $env:SystemRoot 'System32\pktmon.exe'
$etl = Join-Path $run 'mower.etl'
$filterName = 'MowerCapture' + (Split-Path $run -Leaf).Replace('-','')
$addedFilters = $null
function Save-State { $state | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $stateFile -Encoding UTF8 }
function Invoke-Pktmon([string[]]$Arguments) {
    $output = (& $pktmon @Arguments 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) { throw "Pktmon failed ($LASTEXITCODE): $output" }
    return $output
}
function Get-TextHash([string]$Text) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Text)))).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}
Save-State
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Windows administrator token required.' }
    $state.baselineStatus = Invoke-Pktmon -Arguments @('status')
    $state.baselineFilters = Invoke-Pktmon -Arguments @('filter','list')
    if ($state.baselineStatus -ne 'Packet Monitor is not running.' -or $state.baselineFilters -notmatch '^Packet Filters:\s+None$') { throw 'Pre-existing or unrecognized capture/filter state; leaving it untouched.' }
    $state.statusHash = Get-TextHash $state.baselineStatus
    $state.filtersHash = Get-TextHash $state.baselineFilters
    $state.phase = 'awaiting_verified_target'
    Save-State
    # Agent must inspect baseline for no recording and no filters, then verify
    # the sole hotspot client is the owner's mower before creating arm.json.
    $deadline = [DateTime]::UtcNow.AddMinutes(25)
    $jobFile = Join-Path $run 'arm.json'
    while (-not (Test-Path -LiteralPath $jobFile)) {
        if ([DateTime]::UtcNow -ge $deadline -or (Test-Path -LiteralPath (Join-Path $run 'cancel-capture'))) { throw 'Capture setup expired or cancelled; no recording started.' }
        Start-Sleep -Seconds 1
    }
    $job = Get-Content -LiteralPath $jobFile -Raw | ConvertFrom-Json
    if ($job.mac -notmatch '^[0-9A-Fa-f]{2}([:-][0-9A-Fa-f]{2}){5}$') { throw 'Invalid target MAC.' }
    if ($job.statusHash -ne $state.statusHash -or $job.filtersHash -ne $state.filtersHash) { throw 'Preflight evidence mismatch.' }
    if ((Get-TextHash (Invoke-Pktmon -Arguments @('status'))) -ne $state.statusHash -or (Get-TextHash (Invoke-Pktmon -Arguments @('filter','list'))) -ne $state.filtersHash) { throw 'Pktmon state changed; leaving it untouched.' }
    $null = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
    $null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
    $profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
    $manager = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile)
    $clients = @($manager.GetTetheringClients())
    $targetMac = $job.mac.Replace(':','').Replace('-','').ToUpperInvariant()
    if ($manager.TetheringOperationalState.ToString() -ne 'On' -or $clients.Count -ne 1 -or $clients[0].MacAddress.Replace(':','').Replace('-','').ToUpperInvariant() -ne $targetMac) { throw 'Expected exactly the verified mower on the hotspot.' }
    if ($job.ip -notmatch '^192\.168\.137\.([1-9]|[1-9][0-9]|1[0-9][0-9]|2[0-4][0-9]|25[0-4])$' -or $job.ip -eq '192.168.51.1') { throw 'Target must be a client on our verified hotspot subnet.' }
    if (@($clients[0].HostNames | ForEach-Object { $_.CanonicalName }) -notcontains $job.ip) { throw 'Target IP is not assigned to the verified mower MAC.' }
    if (Test-Path -LiteralPath $etl) { throw 'Capture file already exists.' }
    $state.components = Invoke-Pktmon -Arguments @('list','--json')
    $selector = 'all'
    if ($HotspotOnly) {
        $interface = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -eq '192.168.51.1' })
        if ($interface.Count -ne 1) { throw 'Hotspot interface is ambiguous.' }
        $adapter = @(Get-NetAdapter -IncludeHidden | Where-Object { $_.ifIndex -eq $interface[0].InterfaceIndex })
        if ($adapter.Count -ne 1 -or $adapter[0].InterfaceDescription -notlike 'Microsoft Wi-Fi Direct Virtual Adapter*') { throw 'Unexpected hotspot adapter.' }
        $components = @(($state.components | ConvertFrom-Json) | ForEach-Object { $_.Components })
        $match = @($components | Where-Object {
            $_.Name -eq $adapter[0].InterfaceDescription -and @($_.Properties | Where-Object { $_.Name -eq 'ifGuid' -and $_.Value.Trim('{}') -eq $adapter[0].InterfaceGuid.ToString().Trim('{}') }).Count -eq 1
        })
        if ($match.Count -ne 1) { throw 'Pktmon hotspot component is ambiguous.' }
        $selector = $match[0].Id.ToString()
        $state.hotspotComponent = $match[0]
        $state.filterAdd = 'No packet filter; capture is limited to the verified hotspot adapter.'
    } else {
        $state.filterAdd = Invoke-Pktmon -Arguments @('filter','add',$filterName,'-i',$job.ip)
        $addedFilters = Invoke-Pktmon -Arguments @('filter','list')
    }
    $state.startResult = Invoke-Pktmon -Arguments @('start','--capture','--comp',$selector,'--pkt-size','0','--file-size','64','--log-mode','circular','--file-name',$etl)
    $state.captureStarted = $true
    $state.startedUtc = [DateTime]::UtcNow.ToString('o')
    $state.phase = 'recording'
    $state.targetMac = $job.mac
    $state.targetIp = $job.ip
    $state.trafficVerified = $false
    $state.counterSamples = @()
    $state.seconds = 300
    Save-State
    $deadline = [DateTime]::UtcNow.AddSeconds(300)
    $nextSample = [DateTime]::UtcNow.AddSeconds(5)
    while ([DateTime]::UtcNow -lt $deadline -and -not (Test-Path -LiteralPath (Join-Path $run 'stop-capture'))) {
        if ([DateTime]::UtcNow -ge $nextSample) {
            $state.counterSamples += @{utc=[DateTime]::UtcNow.ToString('o');counters=(Invoke-Pktmon -Arguments @('counters','--json'))}
            $state.trafficVerified = Test-Path -LiteralPath (Join-Path $run 'traffic-verified')
            Save-State
            $nextSample = [DateTime]::UtcNow.AddSeconds(10)
        }
        Start-Sleep -Seconds 1
    }
} catch {
    $state.error = $_.Exception.Message
    $state.phase = 'error'
} finally {
    if ($state.captureStarted) {
        try {
            $current = Invoke-Pktmon -Arguments @('status')
            if ($current -notlike "*$etl*") { throw 'Capture ownership could not be verified; no global stop issued.' }
            $state.stopResult = Invoke-Pktmon -Arguments @('stop')
            $state.stoppedUtc = [DateTime]::UtcNow.ToString('o')
            $state.convertResult = Invoke-Pktmon -Arguments @('etl2pcap',$etl,'--out',(Join-Path $run 'mower.pcapng'))
            $state.sha256 = (Get-FileHash -LiteralPath (Join-Path $run 'mower.pcapng') -Algorithm SHA256).Hash
            $state.phase = 'completed'
        } catch { $state.cleanupError = $_.Exception.Message }
    }
    if ($null -ne $addedFilters) {
        try {
            if ((Invoke-Pktmon -Arguments @('filter','list')) -eq $addedFilters) { $state.filterCleanup = Invoke-Pktmon -Arguments @('filter','remove') }
            else { $state.filterCleanup = 'Filters changed; no global removal issued.' }
        } catch { $state.filterCleanupError = $_.Exception.Message }
    }
    $state.finishedUtc = [DateTime]::UtcNow.ToString('o')
    Save-State
}
