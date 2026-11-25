param(
    [Parameter(Mandatory=$true)][string]$OutputPath,
    [switch]$PreviewOnly
)
$ErrorActionPreference = 'Stop'
$researchRoot = $PSScriptRoot
$repoRoot = Split-Path $researchRoot -Parent
$mower = Get-Content -LiteralPath (Join-Path $repoRoot 'connect\private\backups\20260911T124010Z\mower.json') -Raw | ConvertFrom-Json
$inventory = Get-Content -LiteralPath (Join-Path $researchRoot 'private\ble-board-inventory-refreshed.json') -Raw | ConvertFrom-Json
$serial = [string]$mower.data.attributes.system.serialNumber
if ($serial -notmatch '^\d+$' -or $mower.data.attributes.system.model -notmatch '440.*iQ') {
    throw 'Owner mower identity does not match the inspected 440 iQ.'
}
# Match MowerG4.GetMowerBoardCollectionWithNativeAttributes: skip records
# without a serial, and exclude zero-type/zero-serial placeholders.
$eligibleBoards = @($inventory.board_inventory | Where-Object {
    $boardSerial = [string]$_.serial_number
    if ([string]::IsNullOrEmpty($boardSerial)) { $false }
    else {
        if ($boardSerial.Length -gt 9) { $boardSerial = $boardSerial.Substring(0, 9) }
        -not ($_.board_type -eq '0.0' -and [UInt64]::Parse($boardSerial) -eq 0)
    }
})
$boardTypes = @($eligibleBoards.board_type | Sort-Object -Unique)
if ($boardTypes.Count -lt 1) { throw 'Board inventory is empty.' }
$endpoint = 'https://consumer-backend-api.azurewebsites.net/bundles/link'
$queryParts = [System.Collections.Generic.List[string]]::new()
$queryParts.Add('serialNumber=' + [Uri]::EscapeDataString($serial))
$queryParts.Add('deviceType=42')
$queryParts.Add('deviceVariant=3')
$queryParts.Add('isClassic=false')
foreach ($board in $boardTypes) {
    if ($board -notmatch '^\d+\.\d+$') { throw 'Invalid board type.' }
    $queryParts.Add('boardTypes=' + [Uri]::EscapeDataString($board))
}
$target = [IO.Path]::GetFullPath($OutputPath)
if (Test-Path -LiteralPath $target) { throw 'Output exists; choose a new filename.' }
if ($PreviewOnly) {
    $preview = [ordered]@{
        method = 'GET'; endpoint = $endpoint; serialNumber = $serial
        deviceType = 42; deviceVariant = 3; isClassic = $false; boardTypes = $boardTypes
        credentialSource = 'Official consumer updater client header, read from local decompilation'
        firmwareAction = 'None. Request a package download link only.'
    }
    [IO.File]::WriteAllText($target, ($preview | ConvertTo-Json -Depth 5))
    Write-Output 'Private request preview saved; no network request sent.'
    exit
}
$source = Get-Content -LiteralPath (Join-Path $researchRoot 'analysis\ConsumerBackendApiBase.cs') -Raw
$clientValue = [regex]::Match($source, '_clientSecret\s*=\s*"([^"]+)"').Groups[1].Value
if ([string]::IsNullOrWhiteSpace($clientValue)) { throw 'Official client header not found.' }
$uri = $endpoint + '?' + ($queryParts -join '&')
try {
    $reply = Invoke-WebRequest -Uri $uri -Headers @{'x-client-secret'=$clientValue} -TimeoutSec 30
    $body = $reply.Content
    $status = [int]$reply.StatusCode
} catch {
    if ($null -eq $_.Exception.Response) { throw 'Package request failed before an HTTP response.' }
    $status = [int]$_.Exception.Response.StatusCode
    $body = $_.ErrorDetails.Message
}
[IO.File]::WriteAllText($target, $body)
Write-Output ('Package lookup HTTP status: ' + $status + '. Response saved privately.')
