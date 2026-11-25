# Usage: .\run.ps1 list; .\run.ps1 action MOWER_ID Pause
# Prompts avoid putting secrets in command history. Nothing is saved to disk.
$ErrorActionPreference = 'Stop'
$oldKey = $env:HUSQVARNA_CLIENT_ID
$oldSecret = $env:HUSQVARNA_CLIENT_SECRET
try {
    $needsAuth = ($args.Count -eq 0) -or ($args[0] -in @('list','status','work-areas','messages','zones')) -or ($args -contains '--apply')
    if ($needsAuth -and -not $env:HUSQVARNA_CLIENT_ID) {
        $env:HUSQVARNA_CLIENT_ID = Read-Host 'Application key'
    }
    if ($needsAuth -and -not $env:HUSQVARNA_CLIENT_SECRET) {
        $secure = Read-Host 'Application secret' -AsSecureString
        $env:HUSQVARNA_CLIENT_SECRET = [System.Net.NetworkCredential]::new('', $secure).Password
    }
    & "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\automower.py" @args
    $result = $LASTEXITCODE
} finally {
    $env:HUSQVARNA_CLIENT_ID = $oldKey
    $env:HUSQVARNA_CLIENT_SECRET = $oldSecret
    if ($secure) { $secure.Dispose() }
}
exit $result
