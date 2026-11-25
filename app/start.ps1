param([ValidateRange(1024, 65535)][int]$Port = 8321, [switch]$NoOpen)
$ErrorActionPreference = 'Stop'
$taskAppRoot = $PSScriptRoot
$taskPython = Join-Path $taskAppRoot 'server\.venv\Scripts\python.exe'
$taskUrl = "http://127.0.0.1:$Port"
if (-not (Test-Path -LiteralPath $taskPython)) {
    throw 'Set up the Python environment first. See app/README.md.'
}
if (-not (Test-Path -LiteralPath (Join-Path $taskAppRoot 'dist\index.html'))) {
    Push-Location -LiteralPath $taskAppRoot
    try { npm run build; if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' } }
    finally { Pop-Location }
}
$taskHealth = $null
try { $taskHealth = Invoke-RestMethod "$taskUrl/api/health" -TimeoutSec 2 } catch { }
if ($taskHealth -and $taskHealth.application -ne 'robomower-companion') {
    throw "Another application is using $taskUrl. Choose a different port."
}
if (-not $taskHealth) {
    $taskRuntime = Join-Path $taskAppRoot 'private\runtime'
    New-Item -ItemType Directory -Force -Path $taskRuntime | Out-Null
    $taskStamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    $taskProcess = Start-Process -FilePath $taskPython -ArgumentList @(
        '-m', 'uvicorn', 'server.main:app', '--host', '127.0.0.1', '--port', "$Port", '--no-access-log', '--no-proxy-headers'
    ) -WorkingDirectory $taskAppRoot -WindowStyle Hidden -PassThru `
      -RedirectStandardOutput (Join-Path $taskRuntime "$taskStamp-out.log") `
      -RedirectStandardError (Join-Path $taskRuntime "$taskStamp-error.log")
    for ($taskTry = 0; $taskTry -lt 40; $taskTry++) {
        if ($taskProcess.HasExited) { throw "Service failed to start. See $taskRuntime." }
        try { $taskHealth = Invoke-RestMethod "$taskUrl/api/health" -TimeoutSec 1; break } catch { }
        Start-Sleep -Milliseconds 200
    }
    if (-not $taskHealth -or $taskHealth.application -ne 'robomower-companion') {
        throw "Service did not become ready. See $taskRuntime."
    }
    @{ pid = $taskProcess.Id; url = $taskUrl; started = (Get-Date).ToString('o') } |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRuntime 'server.json') -Encoding utf8
}
Write-Output "$taskUrl/#/overview"
if (-not $NoOpen) { Start-Process "$taskUrl/#/overview" }
