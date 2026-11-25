[CmdletBinding()]
param(
    [switch]$InstallPrerequisites,
    [switch]$Firmware,
    [switch]$RosContainer,
    [switch]$App,
    [switch]$All
)

$ErrorActionPreference = 'Stop'
$distro = 'Ubuntu-22.04'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$linuxRoot = '/mnt/' + $root.Substring(0, 1).ToLowerInvariant() + $root.Substring(2).Replace('\', '/')

if (-not ($InstallPrerequisites -or $Firmware -or $RosContainer -or $App -or $All)) {
    throw 'Choose -InstallPrerequisites, -Firmware, -RosContainer, -App, or -All.'
}

function Invoke-WslRoot {
    param([Parameter(Mandatory)][string]$Command)
    & wsl.exe -d $distro -u root -- bash -lc $Command
    if ($LASTEXITCODE -ne 0) {
        throw "WSL command failed with exit code $LASTEXITCODE"
    }
}

if ($InstallPrerequisites -or $All) {
    Invoke-WslRoot @'
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y gcc-arm-none-eabi libnewlib-arm-none-eabi libstdc++-arm-none-eabi-newlib libasio-dev cmake make git docker.io docker-buildx ca-certificates python3 python3-pip python3.10-venv
'@
}

if ($Firmware -or $All) {
    $firmwarePath = "$linuxRoot/upstream/fw-openmower-v2"
    Invoke-WslRoot "set -euo pipefail; git config --global --add safe.directory '$firmwarePath'; cd '$firmwarePath'; git submodule update --init --recursive; mkdir -p build/_deps; cmake . --preset=Release -DROBOT_PLATFORM=Universal5S -DFETCHCONTENT_BASE_DIR='$firmwarePath/build/_deps' -Bbuild/Universal5S; cmake --build build/Universal5S --parallel 4; sha256sum build/Universal5S/openmower.bin build/Universal5S/openmower.hex build/Universal5S/openmower.elf"
}

if ($RosContainer -or $All) {
    $rosPath = "$linuxRoot/upstream/open_mower_ros"
    $rosPatch = "$linuxRoot/patches/open_mower_ros-generated-header-race.patch"
    Invoke-WslRoot "set -euo pipefail; service docker start >/dev/null 2>&1 || true; docker info >/dev/null; git config --global --add safe.directory '$rosPath'; cd '$rosPath'; git submodule update --init --recursive; if ! grep -q 'add_dependencies(mower_logic mower_comms_v2)' src/mower_logic/CMakeLists.txt; then git apply '$rosPatch'; fi; DOCKER_BUILDKIT=1 docker build --provenance=false --file docker/Dockerfile --tag robomower/open_mower_ros:verified .; docker image inspect robomower/open_mower_ros:verified --format='id={{.Id}} size={{.Size}}'"
}

if ($App -or $All) {
    $appPath = Join-Path $root 'upstream\openmower-app'
    Push-Location $appPath
    try {
        & cmd.exe /c npm.cmd ci
        if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
        & cmd.exe /c npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'OpenMower App build failed.' }
        & cmd.exe /c npm.cmd audit --omit=dev
        if ($LASTEXITCODE -ne 0) {
            Write-Warning 'The production dependency audit found vulnerabilities. Treat this as a deployment stop gate.'
        }
    }
    finally {
        Pop-Location
    }
}
