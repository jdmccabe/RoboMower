[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

$expected = [ordered]@{
    'open_mower_ros'         = 'dd66a9895da2c610215fc1eecf6fb4929a49837c'
    'fw-openmower-v2'        = '563ebb2190c60f6a6b550ffa25797314d6b68f3a'
    'hw-openmower-universal' = '62dd369044c0bcecd5c6d7a50d026cd0edc651ff'
    'OpenMowerOS'            = 'ec7ead48073c2fb799b33435d1775523f4e4ca41'
    'openmower-app'          = '5ff0df88092b4868a41d1da9a08253da0c511286'
    'xESC'                   = 'eb74d213ca0059e65915ae93835ea62e9edeb11c'
}

$failed = $false
foreach ($name in $expected.Keys) {
    $path = Join-Path $root "upstream\$name"
    if (-not (Test-Path -LiteralPath (Join-Path $path '.git'))) {
        Write-Error "$name is missing or incomplete: $path"
    }
    $safePath = $path.Replace('\', '/')
    $actual = (& git -c "safe.directory=$safePath" -C $path rev-parse HEAD).Trim()
    $ok = $actual -eq $expected[$name]
    [pscustomobject]@{ Repository = $name; Expected = $expected[$name]; Actual = $actual; Match = $ok }
    if (-not $ok) { $failed = $true }
}

$archive = Join-Path $root 'upstream\hw-openmower-universal\release-assets\release-hw-openmower-universal-v1.1.1-beta.zip'
$expectedArchive = 'AE49D05AC6A51A7EE8B5FCD91AD9F4631130F8161939A32DE5A1D6709C9D9703'
if (-not (Test-Path -LiteralPath $archive)) {
    Write-Error "Universal-board release archive is missing: $archive"
}
$actualArchive = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
[pscustomobject]@{ Repository = 'Universal release archive'; Expected = $expectedArchive; Actual = $actualArchive; Match = ($actualArchive -eq $expectedArchive) }
if ($actualArchive -ne $expectedArchive) { $failed = $true }

$rosRepo = Join-Path $root 'upstream\open_mower_ros'
$rosPatch = Join-Path $root 'patches\open_mower_ros-generated-header-race.patch'
$rosSafePath = $rosRepo.Replace('\', '/')
& git -c "safe.directory=$rosSafePath" -C $rosRepo apply --reverse --check $rosPatch 2>$null
$rosPatchApplied = $LASTEXITCODE -eq 0
[pscustomobject]@{ Repository = 'ROS generated-header race patch'; Expected = 'applied'; Actual = $(if ($rosPatchApplied) { 'applied' } else { 'missing' }); Match = $rosPatchApplied }
if (-not $rosPatchApplied) { $failed = $true }

$rosChanged = @(& git -c "safe.directory=$rosSafePath" -C $rosRepo diff --name-only --ignore-submodules=dirty)
$onlyExpectedRosChange = $rosChanged.Count -eq 1 -and $rosChanged[0] -eq 'src/mower_logic/CMakeLists.txt'
[pscustomobject]@{ Repository = 'ROS tracked-file scope'; Expected = 'src/mower_logic/CMakeLists.txt'; Actual = ($rosChanged -join ', '); Match = $onlyExpectedRosChange }
if (-not $onlyExpectedRosChange) { $failed = $true }

if ($failed) {
    throw 'One or more pinned sources do not match.'
}

Write-Host 'Pinned source verification passed.'
