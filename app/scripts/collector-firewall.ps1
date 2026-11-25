# Temporary, mower-specific inbound permission for the native log receiver.
# Default is a preview. No mower operation or service launch is performed.
param(
    [Parameter(Mandatory=$true)][string]$RunDirectory,
    [ValidateRange(5,180)][int]$Minutes = 120,
    [switch]$EnableTemporary
)
$ErrorActionPreference = 'Stop'
$taskRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$taskPrivate = [IO.Path]::GetFullPath((Join-Path $taskRepo 'firmware-research\private\native-delivery-20261121'))
$taskRun = [IO.Path]::GetFullPath($RunDirectory)
if (-not $taskRun.StartsWith($taskPrivate + '\',[StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $taskRun -PathType Container)) {
    throw 'An existing private logging-test directory is required.'
}
$taskLauncher = Join-Path $taskRepo 'app\server\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $taskLauncher -PathType Leaf)) { throw 'The companion Python launcher is missing.' }
# Windows venv python.exe launches the base executable as a child. Firewall
# application matching uses that child's path, not sys.executable/the launcher.
$taskProgram = & $taskLauncher -B -c 'import sys; print(sys._base_executable)'
if ($LASTEXITCODE -ne 0 -or $taskProgram -is [array] -or -not [IO.Path]::IsPathRooted($taskProgram)) {
    throw 'The actual Python socket-owner program could not be identified.'
}
$taskProgram = [IO.Path]::GetFullPath($taskProgram)
$taskPlanPath = Join-Path $taskRepo 'app\private\onboard\native-delivery.json'
$taskImagePath = Join-Path $taskRepo 'app\private\onboard\native-delivery-image.bin'
$taskPlan = Get-Content -LiteralPath $taskPlanPath -Raw | ConvertFrom-Json
$taskLoggingImages = @(
    '1ba82722d7534a691c034c39b50e4f2cc3e44383ccc849b3702bedff79de088c',
    '1b130be7feb9e3dab13b30ea179c58c604810400ababbf67c947477317daeea2'
)
if ($taskPlan.version -ne 1 -or $taskPlan.serial -ne 123456789 -or $taskPlan.peer -ne '192.168.50.20' -or
    $taskPlan.image_sha256 -notin $taskLoggingImages -or
    (Get-FileHash -LiteralPath $taskImagePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskPlan.image_sha256) {
    throw 'The commissioned owner logging image and mower address must match.'
}
if (-not (Test-Path -LiteralPath $taskProgram -PathType Leaf)) { throw 'The companion Python program is missing.' }
$taskBind = '192.168.50.10'
$taskPort = 59747
if (-not (Get-NetIPAddress -AddressFamily IPv4 | Where-Object IPAddress -eq $taskBind)) {
    throw 'The configured receiver address is not assigned to this PC.'
}
$taskStatePath = Join-Path $taskRun 'firewall-state.json'
if (Test-Path -LiteralPath $taskStatePath) { throw 'Preserve the previous firewall attempt; use a new private directory.' }
if (-not $EnableTemporary) {
    [pscustomobject]@{action='Preview only';program=$taskProgram;bind=$taskBind;port=$taskPort;peer=$taskPlan.peer;minutes=$Minutes;hardware_actions=0}
    return
}
$taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($taskIdentity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Windows administrator approval is required to add the temporary rule.'
}
$taskRule = 'RoboMowerCollector-' + [Guid]::NewGuid().ToString('N')
$taskCreated = $false
$taskState = [ordered]@{pid=$PID;phase='preflight';utc=[DateTime]::UtcNow.ToString('o');rule=$taskRule;program=$taskProgram;launcher=$taskLauncher;peer=$taskPlan.peer;bind=$taskBind;port=$taskPort;minutes=$Minutes}
function Save-CollectorState { $taskState | ConvertTo-Json | Set-Content -LiteralPath $taskStatePath -Encoding utf8 }
try {
    New-NetFirewallRule -Name $taskRule -DisplayName 'Temporary owner mower log receiver' -Direction Inbound -Action Allow -Protocol TCP `
        -Program $taskProgram -LocalAddress $taskBind -LocalPort $taskPort -RemoteAddress $taskPlan.peer -Profile Any | Out-Null
    $taskCreated = $true
    $taskState.phase = 'ready'
    Save-CollectorState
    $taskDeadline = [DateTime]::UtcNow.AddMinutes($Minutes)
    while ([DateTime]::UtcNow -lt $taskDeadline -and -not (Test-Path -LiteralPath (Join-Path $taskRun 'stop-firewall'))) {
        Start-Sleep -Seconds 2
    }
} catch {
    $taskState.phase = 'error'
    $taskState.error = $_.Exception.Message
} finally {
    if ($taskCreated) {
        try { Remove-NetFirewallRule -Name $taskRule; $taskState.phase = 'removed' }
        catch { $taskState.cleanupError = $_.Exception.Message }
    }
    Save-CollectorState
}
