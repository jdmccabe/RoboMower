$ErrorActionPreference = 'Stop'
$taskRecordPath = Join-Path $PSScriptRoot 'private\runtime\server.json'
if (-not (Test-Path -LiteralPath $taskRecordPath)) { throw 'No recorded RoboMower service process.' }
$taskRecord = Get-Content -LiteralPath $taskRecordPath -Raw | ConvertFrom-Json
$taskUri = [Uri]$taskRecord.url
if ($taskUri.Host -ne '127.0.0.1' -or $taskUri.Scheme -ne 'http') { throw 'Unexpected service address.' }
$taskPython = Join-Path $PSScriptRoot 'server\.venv\Scripts\python.exe'
$taskWrapper = Get-CimInstance Win32_Process -Filter "ProcessId = $($taskRecord.pid)"
$taskListener = Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort $taskUri.Port -ErrorAction SilentlyContinue
if (-not $taskListener) { Write-Output 'RoboMower is already stopped.'; exit 0 }
$taskServer = Get-CimInstance Win32_Process -Filter "ProcessId = $($taskListener.OwningProcess)"
if (-not $taskWrapper -or $taskWrapper.ExecutablePath -ne $taskPython -or
    $taskServer.CommandLine.IndexOf($taskPython,[StringComparison]::OrdinalIgnoreCase) -lt 0 -or
    $taskServer.CommandLine -notmatch '-m uvicorn server\.main:app --host 127\.0\.0\.1' -or
    $taskServer.CommandLine -notmatch "--port\s+$($taskUri.Port)\b" -or
    ($taskServer.ProcessId -ne $taskWrapper.ProcessId -and $taskServer.ParentProcessId -ne $taskWrapper.ProcessId)) {
    throw 'Process ownership differs from the recorded app service. Nothing stopped.'
}
# Release the cloud token before terminating this verified service process.
Invoke-RestMethod "$($taskRecord.url)/api/demo" -Method Post -ContentType 'application/json' -Body '{}' -TimeoutSec 40 | Out-Null
Stop-Process -Id $taskServer.ProcessId
if ($taskWrapper.ProcessId -ne $taskServer.ProcessId) {
    $taskRemaining = Get-CimInstance Win32_Process -Filter "ProcessId = $($taskWrapper.ProcessId)"
    if ($taskRemaining -and $taskRemaining.ExecutablePath -eq $taskPython -and $taskRemaining.CommandLine -match '-m uvicorn server\.main:app') {
        Stop-Process -Id $taskRemaining.ProcessId
    }
}
Write-Output 'RoboMower PC service stopped.'
