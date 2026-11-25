# 440 iQ firmware backup and programming path

For the consolidated wire protocol, source map and stock-to-owner access limits,
see [Wi-Fi firmware install protocol](440IQ_WIFI_FIRMWARE_PROTOCOL.md).

November 1 follow-up: [update access without keypad visits](440IQ_UNATTENDED_UPDATE_ACCESS.md)
now includes actual signed-package Bluetooth delivery without an operator PIN,
a no-keypad normal restart and service reconnection, followed by a complete
fixed diagnostic installation and exact restore without PIN entry or the Pico.
All128 expected blocks matched before and after each installation; current flash
is `0ec500`, both owned installers are retired and logout is verified. The owner
approved the assembled mower in a safe space with motor motion permitted. This
cycle reused byte-identical cached signed files; no new Wi-Fi upload was run.
Native Require PIN is saved off; the optional custom PIN firmware remains
uninstalled. The next functional priority is the original unrecoverable
"Manual action required" state and automatic/app fault recovery.

The [manual-action condition catalogue and recovery investigation](440IQ_MANUAL_ACTION_AND_RECOVERY.md)
now separate the app's state-based label, native error-confirmation policy and
motor-start gates. A fresh normal local Start cleared the STOP/two-action latches
and reached running/planning. The original unrecoverable failure is still not
reproduced; no recovery patch is installed.

## Current result, October30,2026

The mower now has a read-only internal-flash fingerprint extension, image
`0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45`.
The Pico programmed only sectors21/23 after exact preimage checks. Complete2MiB
readbacks matched before and after boot, and startup produced one Main start and
a stable minute. All128 SHA256 fingerprints for16KiB blocks then matched over
Bluetooth without opening a USB debug interface. After the overnight wake, the
owner reported a stable home screen after entering the PIN twice, with no visible
reboot. That wake behavior remains unexplained. A fresh morning check again
matched all128 blocks; the battery was75%, power Active, with no active integrity
errors. Protected security getters returned denied responses and were not treated
as meaningful settings values.

The extension uses a reserved virtual name in the existing file-checksum command.
Native filename/access checks, ordinary file handling and serialized SHA busy
checks/cleanup remain in place. It changes no PIN, motor or safety policy.
It passed11 native instruction/boot cases,24 guarded programming/recovery cases
and8 host protocol/admission checks before installation. Failed prototype/fixture
evidence is retained under `firmware-research/private/wireless-image-verification-20261030`.

Qualification: `firmware-research/private/wireless-image-verification-20261030/install-20261030T062346571685Z/qualification-result.json`.
The older signed workers below target e596/fede; they must not be used against
the new0ec500 baseline. A matching signed diagnostic/restore pair is now prepared:
diagnostic image5cc60abdd609f8dc076a9eb84d97fa20a8cc007a72c069f148492f4f264ce81c
and exact restore to0ec500. These fixed6/23 workers passed10 native model cases;
matching explicit Pico recovery passed15 controller and5 host cases. Both workers
subsequently passed the live cycles below. Preparation and signing evidence is under
`firmware-research/private/verified-worker-updates-20261030`.

The read-only Wi-Fi fingerprint session passed all128 blocks in6.8seconds. Both
266240-byte workers and their256-byte signatures then uploaded in separate
20.4/21.1-second Wi-Fi sessions. Complete independent Bluetooth readback matched
all four files, logout returned00, the vendor endpoint was restored and the scoped
firewall rule was removed. No installer ran in that transfer step.

The original helper stopped after a10-second reconnect wait, although the native
reconnect took about14seconds and all uploads completed. That failure is preserved.
A separate readback also exposed an overly strict read-only gate: native FOTA
state1 is Idle while connection2 means Connected. The corrected read-only checker
accepts that combination; programming still requires connection0. The regression
failed before correction and all15 helper checks then passed. Accepted transport
and source-readback evidence:
`firmware-research/private/verified-worker-updates-20261030/upload-qualification.json`.

The connection later closed naturally. No native programming-pause or schedule
change was sent. The matching diagnostic write and exact0ec500 restore both passed:
fresh signed-file readbacks,128-block pre/post image matches,12 stable startup
checks, classified native configuration cycle, own-stage invalidation acknowledged
0/empty and final logout00. The owner confirmed the restored home screen. The Pico
remained attached for recovery; no USB debug interface was opened. Both logs
contained the known configuration-triggered extra restart, even though the owner
did not notice it. This behavior was classified, not suppressed.

Pair qualification:
`firmware-research/private/verified-worker-updates-20261030/connected-write-restore-qualification.json`.
Its executed source snapshots and original eight-test proof remain intact. The
separately claimed detached diagnostic and exact restore have now also passed:
Pico USB absent and all three signal/ground leads physically removed,128-block
pre/post matches,12 stable checks, classified native configuration cycle,
own-stage invalidation acknowledged0/empty and logout00. Their10 offline gates
passed before execution. The owner confirmed responsive home screens after both
detached tests, completing acceptance. No extra reboot was noticed at the screen;
the captured logs still contain the known native configuration cycle.

Package delivery used Wi-Fi. Activation/control and detached image verification
used Bluetooth. The detached tests reused the byte-identical Wi-Fi-delivered
files, freshly read in full before each installation. The exact0ec500 baseline
is restored. A separate public, unauthenticated bench snapshot reports stopped2,
error0, driver owner0, no planner restriction and64% battery; it did not send a
PIN, keep-alive or control command.

Detached evidence:
`firmware-research/private/verified-worker-updates-20261030/detached-write-restore-qualification.json`.
This establishes the fixed signed6/23 patch/restore path without a Pico. General
arbitrary-image updating and interrupted-write/cold-power-loss recovery remain
unqualified. Native invalidation was acknowledged; no detached raw SPI-header
readback was performed. The known configuration-triggered extra restart remains.
The original mowing lockup remains unresolved.

### Earlier passive write and restore

An ordinary wireless restart with the Pico wall-powered and absent from PC USB
passed a stable minute, one Main startup and the owner's screen check. The same
previously qualified diagnostic worker was then staged and activated without
PC debugging. Its cached signed source files passed fresh complete BLE readback;
this activation did not repeat their earlier Wi-Fi upload. It reached the normal
home screen after an extra reboot. After separate causal review and installer
cleanup, an independent read-only Pico capture verified the complete2MiB diagnostic
image, SHA-256 `fede8401c58599807e737e96f120284b983502beabe2fb2affc367aeed42c3a6`.
Normal application execution and debug settings were confirmed. The owner reported
no extra reboot on the subsequent normal power-on. The passive diagnostic write
is accepted. The corresponding passive restore also passed a stable minute and
the exact logged configuration-cycle check. Independent complete2MiB readback
matched baseline `e596b2418cf3bd6f458d2107cbbbcae581d1b81496c8f17a1fcba136d85c7d29`.
Its saved installer was cleared, native readback found24FF header bytes, normal
debug settings/application resumed, and the owner confirmed normal operation.
Both fixed passive-powered installations are accepted.

The extra reboot is explained by the captured configuration sequence and native
code: SystemSettingsCore changes from AutoConfig5 to Idle0 and calls the power-cycle
routine with3seconds. Native execution tests confirm that branch and its queued
power request. The observer now waits through this exact logged cycle; unexplained
or additional startups still stop. Power logic and PIN policy were not changed.
The original stopped trial is preserved. A separate hash-bound causal review
cleared only its saved installer through4842/2, acknowledged0, then logged out00.
Final raw header verification after restore confirmed no valid staged installer.

Evidence: `firmware-research/private/owner-updater-20261024/passive-worker-diagnostic-20261030T044920025540Z/startup-review-result.json`.
Full image proofs: `passive-image-readback-20261030T051814081106Z/result.json` and
`passive-image-readback-20261030T052907101094Z/result.json` under the same private
owner-updater folder. Final header: `header-live-20261030T053023588163Z/result.json`.
Pico signal wires remain attached and the Pico remains separately powered during
the passive activation. This does not qualify operation with the probe physically
detached, general full-image updating, or interrupted-write recovery.

### Earlier accepted write and restore

The fixed wireless diagnostic write and exact restore are physically verified,
including complete2MiB images before and after boot for each. The two signed
260KiB workers arrived in separate Wi-Fi sessions (about20seconds each), passed
independent complete BLE readback, then executed through native signature/staging
and boot paths. The workers programmed sectors6/23 themselves; the Pico guarded
entry and checked the bytes. The final image is the prior owner-bootstrap e596,
not the factory5f65 image. The saved installer was invalidated once; an independent
native capture found24FF header bytes and returned to the normal application.

Both automatic postboot observations lost SWD access. Their failures remain
preserved. Fresh read-only Pico sessions after local PIN entry proved the full
diagnostic image and full restored baseline, with normal debug settings. The owner
observed an additional reboot during restore PIN entry. The later passive trial
identified the native configuration-driven power cycle described above; the older
observer failures remain preserved.
This is a fixed two-sector wireless write/restore proof, with manual startup
assistance. General full-image updating, operation with Pico detached, automatic
startup recovery, interrupted writes and cold power-loss remain unqualified.
The original mowing bug and requested optional PIN bypass are unchanged.

Evidence: `firmware-research/private/owner-updater-20261024/wireless-fixed-write-restore-20261030.json`.
The owner entered the PIN after cleanup and confirmed no new error or extra
reboot. The fixed write/restore trial is accepted with manual startup assistance.
Older preparation text below is historical.


Updated October 24, 2026. Capture folder retains its October 22 start date.

**The diagnostic firmware write/restore cycle passed on October 24.** The
fixed `Random.c` to `Random.C` edit and recomputed footer were programmed to
sectors 6/23, verified against the complete candidate image and booted. The
original sectors were then restored, verified before and after startup, and
temporary debug settings restored. The final 2 MiB image exactly matches the
original SHA-256 below at the end of that test. Later bootstrap installations
changed the current image to `e596b2418cf3bd6f458d2107cbbbcae581d1b81496c8f17a1fcba136d85c7d29`.
The owner confirmed normal screen response and no
new errors. The write/restore test is accepted; mower/Pico may remain connected
for software work with mower USB and motor outputs still disconnected.
See [live write/restore evidence](440IQ_FIRST_WRITE_TEST_PLAN.md).

**The main processor's complete 2 MiB internal flash has been acquired.**
Two separate OpenOCD sessions produced byte-for-byte identical images.
These original backup sessions did not write, erase or change protection.
CPU halt/resume and a controlled
SYSRESETREQ reset-halt test passed. The reset caught the original bootloader
entry before startup, then resumed into the application. A third complete
readback is identical to both originals. The owner confirmed normal screen
response with no new error, then disconnected battery and Pico USB.

## Saved firmware

Files are in `firmware-research/private/pico-setup-20261022/`:

- `main-internal-openocd500-pass1.bin`
- `main-internal-openocd500-pass2b.bin`
- `main-internal-analysis.json`: comparison, vector tables and per-sector hashes.
- `openocd500-backup-pass1.txt` and `openocd500-backup-pass2b.txt`: successful session logs.

Each binary is **2,097,152 bytes**, covering `0x08000000..0x081FFFFF`.
Both have SHA-256:

```text
5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9
```

All earlier partial reads agree with the corresponding prefix. The full copy
contains `40.105_Main-Boot-P21_112.1` and `40.16_Main-App-P21NA_112.3`.
The latter matches the mower's previously reported main application version.
Raw images and extracted strings stay private: they can contain device data.
Keep an additional backup on another disk before changing firmware.

## Hardware and memory layout

The photographed MCU is STM32F469NIH6. Live reads found device ID `0x434`,
2048 KiB flash, Cortex-M4 and RDP byte `0xAA` (level 0). The measured
`FLASH_OPTCR=0x0FFFAAED` and `FLASH_OPTCR1=0x0FFF0000` are preserved in the logs.
No readout-protection downgrade is required.

| Location | Observation |
| --- | --- |
| `0x08000000` | Initial vector table; reset handler `0x0801F164`; bootloader identity in the first 128 KiB |
| `0x08020000` | Second vector table; main application identity; reset handler `0x081AE648` |
| `0x081C0000..0x081DFFFF` | All bytes `0xFF`; purpose not established |
| `0x081FFF00..0x081FFF0F` | Sixteen-byte application-validation footer; remainder of sector 23 is `0xFF` |

Vector locations, strings and bootloader address getters establish the
application base at `0x08020000`. They do not identify every data region or
every possible boot acceptance rule. Preserve the bootloader and unexplained data regions.
An erased-looking region is not evidence that it is available for patches.

This backup excludes external SPI storage, OTP, and other processors.
It is not a signed multi-board Husqvarna update package or a map backup.

## Installation route

The concrete route is **PC -> USB -> Pico CMSIS-DAP -> SWD -> STM32 flash**.
This avoids dependence on the mower's FOTA download service. The verified
signals are F/red = SWCLK, B/blue = SWDIO and I/white = GND. For the installed
official probe, use GP2, GP3 and GND respectively; retain both 1 kΩ resistors.
Other mower leads, Pico power pins, GP1 reset and UART remain disconnected.
The Pico's three-pin debug socket is not used.

OpenOCD's `stm32f2x` flash driver explicitly handles device ID `0x434`.
Live probing confirmed 2 MiB dual-bank flash and **24 unprotected sectors**.
A real Cortex-M4 target briefly halted and resumed the processor; hardware
status confirmed both transitions. Original `DBGMCU_CR=0` and watchdog-freeze
register `0x1000` were restored. Seven offline fault-injection tests checked
identity gating, halt/resume failure handling and register cleanup before use.
Controlled reset recovery at the original bootloader entry has also passed;
PC/MSP matched its initial vectors and application VTOR returned after resume.
Flash programming/restoration of the diagnostic edit subsequently passed on
October 24. **Recovery from unreachable software remains untested.** Intermittent DP
connection failures were observed; their cause is not established. The normal
STM32 debug low-power settings were zero and are a lead, not a proven cause.

The current `440iq_mem_ap_read.cfg` intentionally has no CPU-control target.
Do not program with it: a `mem_ap` halt changes OpenOCD's logical state
without halting the actual processor. The separate
`440iq_cortex_m_staged.cfg` selects the real Cortex-M4 and internal-flash
driver, backs up the RAM work area, and disables automatic initialization.
It has now passed live CPU-control and flash-inventory checks. It performs
no erase/write by itself. Cortex-M attachment also configures volatile CPU
debug/trace units; the owner powered down afterward.

## Bootloader application check

Static control-flow inspection located validation at `0x08006E9A`, an
additive byte-sum routine at `0x08007102`, and the footer getter at
`0x0801BFF6`. Its four little-endian 32-bit fields are:

| Footer offset | Field | Original value |
| --- | --- | --- |
| `+0` | Format | `1` |
| `+4` | Application byte count from `0x08020000` | `1,634,686` (`0x18F17E`) |
| `+8` | Sum of those bytes, modulo 2^32 | `0x0A3E1CEC` |
| `+12` | Sum of the first 12 footer bytes, modulo 2^32 | `0x000002D8` |

Both sums reproduce exactly from the two identical firmware copies. The
covered application ends at `0x081AF17D` inclusive. This identifies the
checks in that main-bootloader path; it does not prove that no other code
performs additional checks. It also says nothing about signatures on the
separate Husqvarna update-package wrapper. Evidence:
`main-boot-application-check.json` and `loader-app-validation-candidates.txt`.

An eventual application edit must retain a valid footer. Sector 23 therefore
belongs in the backup/restore plan whenever the application checksum changes.
The October 24 diagnostic cycle changed the filename and footer temporarily,
then restored the original bytes exactly.

## Next steps, in order

1. The fixed detached write/restore and owner screen check passed. Leave the
   Pico disconnected and the debug-wire ends insulated. Power down for wiring
   changes; motor outputs remain disconnected until normal reassembly.
2. The owner identified the primary bug: after charging or a stop requiring
   manual action, menus respond but selecting Mow does nothing. Trace that
   restart failure first; narrow-area and coverage changes are deferred.
   `StartTrigger` reaches `0x08082282`, which checks application state and
   driver ownership before queuing a start. A different driver owner can
   reject the request; this is a lead, not an established cause. Read the
   state/error/owner before resetting a failed mower. After the owner woke
   it, MEM-AP status reads passed. One local Mow attempt progressed from
   stopped/unowned to pending-start/owner 245, then Lift15/unowned because
   the cover is off. Wireless getters confirmed this expected fault. This
   is a working-start comparison, not reproduction of the original bug.
   Seating the cover cleared the lift input and stored fault, returning to
   stopped/unowned without a requested reset. The owner's next app start
   succeeded: main internal state 7, inactive reason 2 (searching for
   satellites), error 0, driver owner 245 and lift input clear. This is a
   working comparison; the original intermittent lockup remains unreproduced.
   Fifteen retained logs from three earlier frozen events showed an accepted
   start and later position/destination/collision faults, with no captured
   refused start. A charging/restart observation remains useful, but the owner
   deferred moving the open mower and prioritized wireless firmware updating.
   That fixed patch/restore route is now accepted without the Pico. The next
   field test needs the mower reassembled and sealed for normal charging.
3. Review recovery and validation for that change. This three-wire hookup
   still has no hardware-reset signal; today's result does not establish
   recovery if later software makes SWD unreachable.

The requested follow-up behavior is app recovery from cleared, recoverable
stops. Active STOP/lift/tilt conditions must continue to inhibit motor motion.
The copied Android app routes `MowerApp.StartTrigger` through Bluetooth;
planner overrides and the local start trigger are separate operations.
Current investigation evidence and the active checkpoint are in the accepted
write/restore run's `result.json`, under `restart_investigation`.

### Charging/start capture prepared October30

`firmware-research/capture_mow_start.py` reuses the existing BLE/filesystem
implementation for16 pinned public status reads and at most four closed logs
(128KiB total). It validates the owner mower/version and preserves each capture
in a new private folder. It sends no PIN, service login, keep-awake, start, error
acknowledgement, reset or settings command. A BLE connection can itself wake a
processor, so this is not a passive power-state observation.

Its live bench check passed all16 reads and four log downloads:
`firmware-research/private/restart-analysis-20261024/start-bench-20261030T153637134509Z/result.json`.
The mower was stopped2, error0, driver owner0, no planner restriction, local
operator logged in1 and battery63%. This is a healthy stopped bench comparison,
not a reproduction or repair of the original failed start.

The next field test needs normal reassembly with the replacement seal and motor
connections, keeping the Pico disconnected and unused debug leads insulated
inside the chassis, clear of the seal and moving parts. Once assembled, capture
before charging, after charging, and immediately after any refused app Start.
Preserve a failed state before another PIN entry, error acknowledgement, power
cycle or repositioning. Record the exact app/screen message and time. Retained
onboard logs can be read later if Bluetooth does not reach the charging station.

For the investigating agent, offline validation is the default; an explicit live
capture is:

```powershell
& firmware-research/tools/ble-venv/Scripts/python.exe firmware-research/capture_mow_start.py --execute --phase start-refused --logs
```

The existing `connect/monitor_mower.py` can also record cloud state when account
credentials are available; it sends no mower control action. No cloud monitor
has been started for this field test.

## Wi-Fi transport bootstrap, October 24

The connection patch is now installed through the Pico. Exact sector checks
and complete image readbacks before and after boot passed. The owner confirmed
a responsive screen with no new error. At that initial stage wireless installation
was unverified. The later accepted results are at the top of this document.
File transfer, signed inert execution and warm-reset recovery had passed; the
fixed flash-programming worker was prepared for the subsequent live tests.
It hooks the main processor's TLS-policy getter at `0x0806FCEE`, adding a
172-byte routine at `0x081AF180`. Only backend 1 (the Robotics/FOTA connection)
with a canonical RFC1918 IPv4 host can return TLS disabled. Vendor hostnames,
other backends and failed host lookups retain their native policy. This lets
us test a direct LAN connection to the owner's PC without the certificate
failure that blocked earlier tests. It does not change package signatures,
motor logic, Wi-Fi credentials or the bootloader.

Candidate SHA-256:
`b59831067d05cc2800c91de6bcbf139263193d41b6fef765bebb4b69de55b8ab`.
The hook, appended routine and updated footer affect sectors **7, 21 and 23**.
The fixed host/controller verifies a fresh full original image before writing,
then each changed sector and the entire candidate before and after boot.
Separate restoration uses the retained original sectors. Failures after erase
hold the processor for review; they do not automatically retry or restore.

Eight CPU-emulation checks (including the native bootloader validator), 25
native offline controller fault cases, eight host checks and seven loopback/
endpoint-rollback checks passed. These remain offline evidence. The subsequent
live installation passed with fresh owner readiness and all four motor outputs
disconnected. Evidence: `private/wireless-update-20261024/`
`live-20261024T203316947803Z-install/result.json`. The fresh preinstall battery
reading was 43 percent.

The passive LAN test succeeded: the mower at `192.168.50.20` sent three valid
17-byte TIF create-link frames. The recorder sent no application bytes or
firmware. Husqvarna's endpoint was restored, authentication returned to level0,
and the temporary firewall rule was removed. Evidence:
`private/wireless-update-20261024/lan-test-20261024T203316Z/result.json`.

The next test acknowledges the link, selects the already verified TIF protocol
and sends only `LinkManager.GetVersionString`. It now also answers the native
packet-size question once, advertising 2,048 bytes for the offered link only.
The unchanged native encoder reproduces the captured hello; native handlers
accept the acknowledgement and protocol selection in emulation. Packet,
loopback and rollback checks passed. The live version read then returned
`40.16_Main-App-P21NA_112.3` over Wi-Fi. The vendor endpoint was restored,
login level returned to0 and the temporary firewall rule was removed.
Evidence: `private/wireless-update-20261024/`
`version-test-native-20261024T2136Z/result.json`. The earlier attempt timed out
at the initial BLE handshake before changing the endpoint; the native Windows
helper succeeded where the sandboxed launch did not.
The one-use PIN helper again checks that
automatic installation is off and restores the vendor endpoint afterward.
No further Pico flash write is needed for this test. Image transfer, installer
acceptance and interrupted-update recovery remain unimplemented or unverified.

Sources: `prepare_wifi_transport.py`, `440iq_private_lan_tls.S`,
`wifi_transport_host.py`, `440iq_wifi_transport.tcl`,
`wifi_transport_capture.py`. Prepared evidence and hashes are in
`private/wireless-update-20261024/preparation-plan.json`.

### Offline installer investigation while the owner is away

The existing bootloader contains a RAM-installer path. Header reader
`0x0801CE04` reads 24 bytes at external SPI offset0 and checks length and an
additive header checksum. Loader `0x0801CE6A` copies the body, starting at
offset24, through `0xC0000000` and checks its additive checksum both during
transfer and afterward. Handoff `0x0801CF5C` then copies it to `0x20000000`,
loads its stack pointer and calls its reset vector. This path does not program
internal flash itself.

Six offline tests execute those unchanged routines with external SPI reads and
two platform calls mocked. An inert payload reaches its expected RAM entry;
its instructions are intercepted before execution. Corrupted headers/bodies
and the tested read failures do not reach that entry. This is **emulated RAM
handoff**, not a working installer or live recovery test. Evidence:
`private/wireless-update-20261024/native-staged-loader-tests-v1.txt`.

The native main application limits staged payloads to **327,656 bytes**
(`0x50000 - 24`). Keep this tighter limit: the bootloader header reader accepts
up to 1 MiB without checking that it fits execution SRAM, and does not validate
the format or data-offset fields. Normal SRAM ends at `0x2004FFFF`, with CCM
data RAM separate, as shown in [ST's STM32F469 datasheet, memory map](https://www.st.com/resource/en/datasheet/stm32f469ni.pdf#page=83).
Copying an installer over SRAM also overwrites bootloader globals, so calling
its SPI/flash drivers afterward cannot be assumed to work.

A full application does not fit the staging limit even when compressed
(1,058,321 bytes with gzip; 866,452 with xz). A smaller proposed route is a
self-contained RAM worker containing compressed changed sectors. For the
diagnostic text change on top of the installed transport patch, both before
and after images of sectors6/23 total **174,873 gzip bytes**, leaving room
within the staging limit for code and metadata. This is a size estimate only:
no worker, package or power-loss recovery has been built or verified. Evidence:
`private/wireless-update-20261024/update-storage-feasibility.json`.

Installer-file verification uses RSA key7. Its public modulus at `0x08174BB0`
differs from service-login key2 at `0x081746B0`; the locally available login
keys therefore do not supply the installer-signing key. The separate owner-key
bootstrap described below provides custom package authorization and preserves
ordinary vendor verification.

| Step | Current evidence |
| --- | --- |
| Wi-Fi connection to PC | Live capture passed; vendor endpoint restored |
| Bidirectional TIF/version read | Live version read passed; endpoint and firewall cleanup verified |
| File upload and readback | Live192KiB test matched every byte; temporary file removed |
| Owner-signed inert package staging | Native staging and complete135,168-byte SPI readback verified |
| Native RAM-installer handoff | Live inert execution and software-reset recovery passed; full internal flash unchanged |
| Sector programming and rollback from RAM | Fixed worker passes offline models; signed; physical programming unrun |

The isolated192KiB temporary-file round trip passed in48.354 seconds, using
1,800-byte chunks below the native2,018-byte write limit. The test file was
removed and its absence verified; the vendor endpoint, login level0 and
firewall cleanup were verified too. Evidence:
`private/wireless-update-20261024/file-test-v2-20261024T2148Z/result.json`.
The first attempt uploaded all bytes but exceeded its40-second test budget
during readback; its file and endpoint cleanup also passed. The revised
connection budget was50 seconds plus an8-second cleanup window.

This proves file transport, not firmware installation. Native staging has since
accepted the signed inert package described below. Full staged readback and
physical inert handoff have passed. Actual RAM flash programming and physical
interrupted-write recovery remain unrun; keep the Pico connected for the trial.

### Current owner bootstrap and wireless trial

Current complete internal-flash SHA-256:
`e596b2418cf3bd6f458d2107cbbbcae581d1b81496c8f17a1fcba136d85c7d29`.
The owner-authentication installation matched before and after startup, and the
owner confirmed normal screen operation. Exact `cxu-<16 lower hex>.bin` names
select the new owner public key in the file-specific verifier; ordinary vendor
packages retain key7. The private owner key is protected with current-user DPAPI.
The native read-error guard rejects signed-prefix acceptance on I/O failure.

The signed132KiB inert package passed Wi-Fi upload/readback, native signature
acceptance, full staged SPI readback, actual RAM entry and its own software
reset. The Pico observed the loader and execution marker; it did not inject the
payload or send the activation reset. Full2MiB internal flash remained exactly
e596 before/after recovery. The owner again confirmed a normal screen.

Accepted artifacts under `firmware-research/private/owner-updater-20261024/`:

- `live-20261025T014246308645Z-install/result.json`: current bootstrap.
- `signed-upload-20261025T015605Z/`: signed inert Wi-Fi roundtrip.
- `staging-live-20261025T025515891793Z/`: native signed staging.
- `staged-readback-live-20261025T030438492746Z/`: complete staged bytes.
- `inert-handoff-live-20261025T031757518424Z/`: physical inert execution/reset.
- `retirement-sequence-20261025T043144625467Z/`: native invalidation and an
  independently captured erased24-byte header. The saved inert installer can
  no longer run on startup; its filesystem source files remain preserved.

The bootloader deliberately resets twice during watchdog self-tests. Header
inspection waits through these tests before selecting the SPI loader. Earlier
failed captures and fixtures are retained; they do not qualify later candidates.

The next trial uses two fixed260KiB RAM workers. The diagnostic worker changes
only `Random.c` to `Random.C` plus the application/footer checksums, in sectors6
and23. Its target SHA is
`fede8401c58599807e737e96f120284b983502beabe2fb2affc367aeed42c3a6`.
The second worker restores exact e596. Both are signed locally. The first diagnostic source-file upload completed
its writes but lost the connection after61.746 seconds before complete readback;
no signature or installer was staged or run. The created source file was removed
and its absence verified. Vendor endpoint and firewall cleanup passed. They preserve the bootloader, owner bootstrap,
PIN policy and all motor behavior.

Eleven native-code/MMIO model checks passed: identity/protection/CRC refusal,
fixed sector addresses, verify-before-normal-reset, partial-target retry, exact
restore, error/busy parking and watchdog-window refresh. These are modeled
results, not physical flash or power-loss evidence. An assembler branch-target
defect was corrected before signing; the failed runs remain available.

The first physical trial arms the Pico observer before native staging. The
observer checks the full preimage, every execution-RAM byte and the complete
post-write image before/after boot. It sends no erase/program/reset commands.
Seventeen host/transport checks and fifteen observer fault cases passed offline.
An independent e596 Pico emergency restore controller passed sixteen controller
and three host checks; that new recovery controller is physically unrun. It is
never invoked automatically after a failure.

Preparation: `ram-flash-trial-plan.json` and
`flash-worker-preparation-20261025T040148660063Z/qualification.json`.
Emergency restore: `current-baseline-recovery-plan.json`. A failed flash trial
must stay powered and held for inspection; never force a normal boot while dirty.
After exact restoration, retire the saved worker with native4842/2 and verify
its header is erased before field use. Cold power-loss recovery and operation
with the Pico physically disconnected remain unqualified.

The revised transfer uses two short Wi-Fi uploads and complete independent BLE
readbacks before permitting staging. Its actual transfer is unrun. The mower
accepted the native temporary three-minute keep-awake request. Battery was18%
after cleanup, below the existing20% gate; recharge is required before continuing.
No actual RAM flash write has been attempted.

The owner reported a harder wake, no PIN prompt and a brief menu delay before
inert-stage retirement. Their cause is unknown. The requested optional local-PIN
bypass is recorded; it has not been implemented. The original intermittent
refusal to mow also remains unreproduced and unfixed.

## Evidence and sources

The owner verified resistor paths, shared reference, insulation and physical
motor isolation before live access. Full reads used official Raspberry Pi
debugprobe v2.3.1 and portable xPack OpenOCD 0.12.0-7. One session connected
and read at 500 kHz; the second successful full read connected at 100 kHz
and then switched to 500 kHz. Failures are retained alongside successful logs;
their cause remains unproven.

- [Exact Raspberry Pi probe release](https://github.com/raspberrypi/debugprobe/releases/tag/debugprobe-v2.3.1)
- [Exact Pico probe pin assignment](https://github.com/raspberrypi/debugprobe/blob/debugprobe-v2.3.1/include/board_pico_config.h)
- [OpenOCD memory-AP target implementation](https://github.com/openocd-org/openocd/blob/v0.12.0/src/target/mem_ap.c)
- [OpenOCD STM32 flash driver: F469/479 ID and geometry](https://github.com/openocd-org/openocd/blob/v0.12.0/src/flash/nor/stm32f2x.c)
- [OpenOCD memory-image commands](https://openocd.org/doc/html/General-Commands.html#Image-loading-commands)
