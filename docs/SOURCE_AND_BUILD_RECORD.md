# Source lock and build record

Snapshot date: 2026-08-17

## Pinned repositories

| Component | Local path | Upstream | Commit | License observed |
| --- | --- | --- | --- | --- |
| OpenMower ROS | `upstream/open_mower_ros` | [ClemensElflein/open_mower_ros](https://github.com/ClemensElflein/open_mower_ros) | `dd66a9895da2c610215fc1eecf6fb4929a49837c` | GPL-3.0 |
| xCore/OpenMower v2 firmware | `upstream/fw-openmower-v2` | [xtech/fw-openmower-v2](https://github.com/xtech/fw-openmower-v2) | `563ebb2190c60f6a6b550ffa25797314d6b68f3a` | GPL-2.0 |
| Universal carrier | `upstream/hw-openmower-universal` | [xtech/hw-openmower-universal](https://github.com/xtech/hw-openmower-universal) | `62dd369044c0bcecd5c6d7a50d026cd0edc651ff` / `v1.1.1-beta` | CC BY 4.0 |
| OpenMowerOS | `upstream/OpenMowerOS` | [ClemensElflein/OpenMowerOS](https://github.com/ClemensElflein/OpenMowerOS) | `ec7ead48073c2fb799b33435d1775523f4e4ca41` | No top-level license file found; clarify before redistributing modified images |
| OpenMower App | `upstream/openmower-app` | [xtech/openmower-app](https://github.com/xtech/openmower-app) | `5ff0df88092b4868a41d1da9a08253da0c511286` | No top-level license file found; public source is not automatically open-source licensed |
| Public xESC2 design | `upstream/xESC` | [ClemensElflein/xESC](https://github.com/ClemensElflein/xESC) | `eb74d213ca0059e65915ae93835ea62e9edeb11c` | CC BY-NC-SA 4.0; non-commercial restriction |

Run the following to check these commits, the local ROS patch, and the carrier
release archive. It intentionally does not update anything.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\verify-sources.ps1
```

## Build environment

- Windows 11 host with WSL 2.
- Ubuntu 22.04.5 LTS WSL distro.
- ARM GCC 10.3.1 (`gcc-arm-none-eabi`).
- CMake 3.22.1, Make 4.3.
- Python 3.10 with `python3.10-venv`.
- Docker Engine 29.1.3 and Buildx 0.30.1 from Ubuntu packages.
- Firmware prerequisites: `gcc-arm-none-eabi`, `libnewlib-arm-none-eabi`,
  `libstdc++-arm-none-eabi-newlib`, `libasio-dev`, `cmake`, `make`, `git`,
  `python3`, `python3-pip`, `python3.10-venv`, and `docker-buildx`.

The initial real firmware configure found that upstream's Dockerfile/package
list omits `python3.10-venv`, which its xbot code generator needs. The local
bootstrap script includes it.

## Verified builds

This section is updated only from actual command output.

### Universal 5S firmware

Command:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-openmower.ps1 -Firmware
```

Status: **passed** on 2026-08-17 with exit code 0.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `openmower.bin` | 265,672 | `71C06F0D4BC79725CCA355579AD3E12017E79CFEE5501E1F9647CBA47247E830` |
| `openmower.hex` | 747,343 | `7EEC0D038B9B41DF5DC4C9A798DFAD3F74674F50EE93561A8C6B4E6E178997FD` |
| `openmower.elf` | 1,178,992 | `5727B3026B32D8B0866B8884667367B8CA196AF47F10E49F91E53DCEBEB3EB55` |

The linker reported flash use 265,672 B of 896 KiB (28.96%). Its map reports
the primary 320 KiB RAM region as 100% allocated plus use in other RAM regions;
that is the upstream linker layout, not evidence of runtime headroom.

### OpenMower ROS container

Command:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-openmower.ps1 -RosContainer
```

Status: **passed** on 2026-08-17 after applying the documented local patch
`patches/open_mower_ros-generated-header-race.patch`.

- Image: `robomower/open_mower_ros:verified`
- Image ID: `sha256:c688e2d7ef3d04e5bad3b96c1add428343146de5fd65b2ae4cb1b008390cb7dd`
- Image configuration digest:
  `sha256:e5ea6705e3adb4f5108777756923401f583d883cfec2813fd5d5154f82df5704`
- Image size: 1,273,966,129 bytes
- Base image resolved by BuildKit:
  `ros:noetic-ros-base-focal@sha256:72b8bc59035dc0a5b8e07aae28c16caa84192971d72d207c72ed734fb1d5e97d`

The first clean build failed because `mower_logic` includes generated
`mower_comms_v2` headers without a target-level dependency. At `-j20`, it tried
to compile before `EmergencyServiceInterfaceBase.hpp` existed. The patch adds
`add_dependencies(mower_logic mower_comms_v2)`. A second clean `-j20` build
passed, and a container smoke test located the `open_mower` ROS package and
both `mower_logic` and `mower_comms_v2` executables. This is an upstream build
ordering defect, not evidence of a 440iQ-compatible runtime configuration.
The build script disables BuildKit provenance attestations so repeated exports
do not acquire a new attestation manifest unrelated to the compiled content.

### OpenMower App

Commands:

```powershell
Set-Location upstream\openmower-app
cmd /c npm.cmd ci
cmd /c npm.cmd run build
cmd /c npm.cmd audit --omit=dev
```

Status: production build **passed** on Node 24 with Next.js 16.2.1. The locked
dependency audit reported **20 production findings: 3 critical, 14 high, and 3
moderate**. This is a security stop gate, not a successful deployment result.
The source should be updated in a separate fork and retested; do not run
`npm audit fix --force` blindly because it proposes breaking upgrades.

### OpenMowerOS image

The source is present for reproducibility, and `ext/pi-gen` is initialized at
commit `7dadcf1fc5ce1648ab09409ab978831690c9a955`. A full ARM64 OS image build is
not required to compile modified firmware or ROS. Prefer the project's signed
release image for initial commissioning, then build the OS image only after the
controller is working.

## Important source findings

- The ROS stack requires ROS Noetic. Noetic is end-of-life; the announced ROS 2
  migration is not the current selected implementation.
- The root ROS repository is GPL-3.0, but nested components carry their own
  licenses, including non-commercial terms. Audit every redistributed image;
  the root license alone is not a blanket grant for all submodules.
- The firmware includes a recent `husq310MKII` target, showing active Husqvarna
  work, but it is not a 440iQ target and uses different hardware.
- `Universal5S` is a voltage-family baseline, not a model configuration.
- The generic Universal firmware has no finite cutter maximum-RPM override.
- Universal charging defaults to 0.5 A and is capped at 5 A in firmware.
- The Universal carrier README calls the board beta and has a `TBD` compatible
  mower list even though current documentation recommends v2. Treat this
  mismatch as a risk requiring maintainer confirmation.
- OpenMowerOS runs separate ROS, Mosquitto, and OpenMowerApp containers. Pin all
  three image digests for a deployed release; do not deploy mutable `latest`
  tags as the only rollback record.
- Neither the OpenMower App nor OpenMowerOS has a top-level license in the
  pinned repository. Clarify rights before redistribution. The public xESC2
  design is non-commercial and may not match the v2 kit module.
