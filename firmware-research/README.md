# Firmware research workspace

See [the investigation report](../docs/440IQ_FIRMWARE_REVERSE_ENGINEERING.md).

## Current result, October 30, 2026

The owner-signed fixed sector 6/23 diagnostic and exact restore both passed with
the Pico physically disconnected. Complete wireless pre/post image fingerprints,
startup checks, native stage retirement, logout and owner screen checks passed.
Current baseline SHA-256 is
`0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45`.

Read [the Wi-Fi install protocol](../docs/440IQ_WIFI_FIRMWARE_PROTOCOL.md) for
framing, file transfer, signing, staging, activation, verification, failure rules
and initial SWD/bootstrap requirements. This is a fixed research route, not a
general installer. Wi-Fi delivered the files; detached activation/verification
used Bluetooth and freshly checked cached source files. OEM inputs, signing keys
and local evidence are excluded from Git. The original mowing lockup is not fixed.

November 1: [keypad-free update access](../docs/440IQ_UNATTENDED_UPDATE_ACCESS.md)
passed actual signed-package Bluetooth delivery/readback/removal, a normal restart
and later known-address service reconnection without an operator PIN. Full image
checks still match `0ec500`; no new firmware was installed in those access tests.
A subsequent full diagnostic installation and exact restore now also passed
without PIN entry or the Pico, using the same cached signed packages. The owner
approved an assembled safe-space setup with motor motion permitted. All128
pre/post fingerprints matched in each trial; startup, owned stage retirement and
logout passed. `no_keypad_install.py` preserves the sealed original modules and
worker bytes while adding typed no-local-login gates, a PIN/motion-denying RPC
allowlist and separate one-shot claims. Its eight offline checks passed. Those
new claims are consumed; do not replay them. See the
[verified result](../docs/verification/no-keypad-install-2026-11-01.json).

The [manual-action investigation](../docs/440IQ_MANUAL_ACTION_AND_RECOVERY.md)
contains every direct dashboard message branch, the complete shared170-code
inventory and89 native error-policy rows. `inspect_recovery_policy.py` reproduced
the fatal/confirmation lookups in688 native instruction executions.
`capture_recovery_state.py` reads33 fixed, typed recovery getters, with optional
service access and no clearing/control commands. A working local Start cleared
both two-action latches and software STOP. The intermittent failed Start remains
unreproduced. A filtered/faster log-capture option has four offline checks but
is not yet live-qualified. November 2: the owner reports normal mowing after
charging and has deferred deliberate reproduction until a natural recurrence.
The [improvement roadmap](../docs/440IQ_FEATURE_ROADMAP.md) records the next
requested features and their proposed implementation/testing order.

An [optional local PIN policy](../docs/440IQ_PIN_POLICY.md) is now prepared and
tested offline. It is not installed, and it needs a separately qualified 5/23
worker. The existing 6/23 packages cannot install it. Native PIN policy remains
the default; the prototype exposes the existing Require PIN preference as its
runtime toggle and retains remote link authentication.

The remaining entries below are dated investigation history; their then-pending
capabilities are superseded by this result. Do not execute obsolete packages or
historical restore paths against the current baseline.

November 14 follow-up: [reset diagnostic semantics](../docs/440IQ_RESTART_DIAGNOSTICS.md)
are verified offline. The native reset logger clears its saved80-byte history;
the restart-reason getter reads a software marker. Neither establishes the
cause of the cache diagnostic's extra startup. That diagnostic remains
startup-unaccepted, its installer remains pending, and exact baseline recovery
is still required. No device was contacted by this follow-up.

## Earlier stages

Latest October 24: **live diagnostic programming and restoration passed.**
The fixed `Random.c` to `Random.C` edit booted with exact full-image readbacks;
the original firmware was then restored, booted and verified byte for byte.
Only sectors 6/23 were erased/programmed, four times total. Temporary debug
settings were restored. The owner confirmed normal screen response and no
new errors. The test is accepted. Mower/Pico may stay connected between
software checks; power down for wiring changes and keep motor outputs unplugged.
This validates the main-MCU SWD write route; no mowing fix or unreachable-code
recovery is claimed. See the [live result](../docs/440IQ_FIRST_WRITE_TEST_PLAN.md).
Evidence: `private/first-write-test-20261023/live-20261024T131431851459Z-cycle/`.

Earlier October 23: **three complete 2 MiB internal-flash images match byte for
byte** (SHA-256 `5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9`).
Live CPU halt/resume passed, and OpenOCD reports 24 unprotected flash sectors.
The bootloader's application length/footer and two additive checksums were
traced and reproduced exactly. Controlled SYSRESETREQ reset-halt caught the
original bootloader entry and resumed the application; the third image is
the matching post-reset readback. No firmware write, erase or protection
change was requested. The owner confirms normal screen response, no new
error, then battery/Pico USB disconnected. Flash programming/restore and
recovery from unreachable software remain untested.
Later October 23: the fixed `Random.c` to `Random.C` diagnostic image and write/restore controller
are prepared: exactly three byte changes, sectors 6/23 only, with original
sector images retained. Sixteen Python and 21 native Tcl checks passed
offline. The October 24 live result supersedes this preparation status.
See the [first-write plan](../docs/440IQ_FIRST_WRITE_TEST_PLAN.md).
See [controlled reset result](../docs/440IQ_RESET_RECOVERY_TEST.md) and
[verified backup and programming path](../docs/440IQ_FIRMWARE_BACKUP_AND_PROGRAMMING.md).

Earlier October 22: live SWD established on F/red clock, B/blue data and I/white
reference. The MCU reports device ID `0x434`, Cortex-M4, 2048 KiB flash and RDP
level 0. Eight vector words were read successfully without target-memory
writes, halt/reset or protection changes. Custom long reads stopped on
parity/ACK errors; two partial copies have an identical 81,408-byte prefix,
but there is no verified full backup yet. The owner confirmed the official
probe's F/red -> GP2, B/blue -> GP3 and I/white -> GND hookup. Official Pico
debug-probe firmware is installed, Windows WinUSB is ready, and OpenOCD's
generic memory-AP identity check passes. The first OpenOCD read lost DP
contact after 1,028,096 bytes; both older partial copies match its prefix.
It contains the expected main application version and a separately named
bootloader. Full backup remains pending.
Evidence: `private/pico-setup-20261022/`.

Earlier October 22: installed official MicroPython 1.29.0 on the attached RP2040
Pico and copied the reviewed identification script as a non-startup file. Its
hash, import, bounded fake-link scan and cancellation checks pass on the actual
Pico without GPIO access. This earlier MicroPython preparation was followed
by the live reads and replacement probe described above.
Evidence: `private/pico-setup-20261022/`.

October 18: the owner attached A–J leads and measured 0–3.25 V on the
ten round contacts. I is the measured reference; J is a supply candidate, and
signal functions are still unknown. No debug probe is available. Prepared
`pico_swd_id_scan.py`, a bounded MicroPython ID-only experiment for an original
RP2040 Pico/Pico H with five 1 kΩ series resistors. Eleven host-simulation
tests pass; no live GPIO, pinout, flash read or restore path is verified.
Physical blade/wheel drive isolation and wiring checks are prerequisites to
the active experiment. See [current findings and connection proposal](../docs/440IQ_BOARD_INSPECTION_NEXT_STEP.md).

Earlier: ten new controller photos identify Application Board Type 6,
`5997027-01` Rev K, with **STM32F469NIH6** and labelled JTAG pads. Its internal
flash is 2 MiB. The owner reports unpowered continuity between the USB shell
and radio shield; individual debug signals, circuit ground, voltage and readout
protection remain unverified. The subsequent `mower-jtag.jpg` shows ten round
JTAG contacts and twenty rectangular JTAG/TRACE contacts. Round-contact labels
A–J and the unpowered resistance procedure are recorded in the board report;
the latest owner measurements show I-to-shell and shorted probes both at 0.2 Ω.
The rectangular pads could not be measured because of insulating coating.
On October 13, the owner reports that installed pads are obscured by a plastic
sheet and the normal harness prevents moving the board. The direct voltage
survey is deferred. Temporary insulated measurement leads attached while
unpowered could provide access after refitting; supply/debug signals remain
unmapped. The actual target voltage must still be verified before connecting a
debugger. No probe connection or adapter pinout is established.
Evidence is in `private/usb-board-analysis-20261012/`. No debug probe, firmware
read or write ran during this photo review. See
[board findings and next steps](../docs/440IQ_BOARD_INSPECTION_NEXT_STEP.md).

Also on October 12, USB service reads worked on COM5 (`Husqvarna Automower FS`,
VID `0483`, PID `5740`). Identity and Main firmware 112.3 were verified. Main
external-flash and WifiBle application-flash reads were denied. File listings
exposed 419 unique Main paths and 53 WifiBle paths, with no executable package;
the cached-update version was empty. Two USB copies of the package index match
each other and the previously preserved metadata. Firmware acquisition and a
validated installation path remain incomplete. See the updated
[board findings and next steps](../docs/440IQ_BOARD_INSPECTION_NEXT_STEP.md).

`usb_status.py` permits fixed identity/status getters. `usb_read_probe.py`
performs bounded flash probes, read-only listings and an optional index copy;
`--list-only` skips already-denied flash probes. The shared protocol reader now
matches each application reply to a distinct transaction ID. Duplicate-reply
regressions failed before the correction and pass afterward; three final tests
pass. Initial/final evidence and live USB reports are in
`private/usb-inspection-20261012/`. No firmware, settings or maps were changed.

Earlier: local and owner-approved Cloudflare interception tests failed certificate
validation. WifiBle logs confirm the tunnel failure and a successful vendor
connection after endpoint restoration. No firmware package or validated
installation path was obtained. Home Wi-Fi is restored; the tunnel, temporary
hotspot, firewall rule and PIN forms are closed. See
[tunnel findings](../docs/440IQ_HTTPS_TUNNEL_PROPOSAL.md) and
[board inspection next step](../docs/440IQ_BOARD_INSPECTION_NEXT_STEP.md).

The official Windows updater and owner's Android APK were acquired. They are
analysis inputs, **not a 440 iQ firmware package**. The package lookup returned
a missing-file error and the service blob route requires authenticated access.

`extract_updater.py` reproduces static extraction of the verified updater.
It performs no network request and sends no mower commands. The extracted CAB
passed 7-Zip's integrity test. `analysis/` contains selected decompiled classes;
`private/` holds the APK, app decompilation and owner-specific responses.

Do not run extracted application code or connect the GARDENA updater to the
440 iQ. No compatible image or complete flash/restore procedure is established.

`ble_inventory.py` performs a bounded Husqvarna BLE scan. With an explicit
rediscovered address it reads the device name and protocol descriptor only.
It does not pair automatically or write GATT values. Use the local
`tools/ble-venv/Scripts/python.exe` and a new `--output private/<name>.json`.
The latest scan found AM440 iQ and its identity read succeeded. The phone shows
mower firmware 112.3. `ble_status.py` provides fixed read-only status requests
over a temporary linked channel; --pair requests normal OS pairing. Protocol
access currently awaits pairing mode on the mower: unpaired notification access
was rejected, and the first Windows pairing attempt returned FAILED. After the
owner enabled Connect mode, pairing and status reads succeeded. File listing,
readback, node inventory and vendor local service authentication now work.
See the report's current-results section for evidence and limits. No executable
firmware package or complete flashing procedure has been obtained yet.

`request_firmware_package.ps1 -PreviewOnly` stages the owner-specific package
lookup without network access. The user approved the live request. After matching
the vendor's board filtering, the backend returned a missing-blob error for the
identified ZIP. The mower rejected a FOTA check at service level with Not allowed.
The owner entered the PIN through a local masked browser form. Operator login
and one FOTA download check succeeded; the mower connected to its server but
did not download a package. Both installation flags were false, logout was
verified, and the one-use form server was closed. No PIN was saved by the tool.

`ble_access_probe.py` requests only authentication metadata and never answers a
challenge. Main and WifiBle request advanced key ID 3, which is unavailable
offline; the recovered service key is ID 2. A subsequent read confirmed login
level zero and all four attempt counters at five. Direct application readback
and a complete flashing procedure remain unavailable. The next physical step
is identification of the actual service/debug connector, before any wiring.

Before the October 4 board inspection, the owner initially declined opening
the sealed chassis. A live bounded test
with `ble_flash_read_probe.py` confirmed WifiBle application-bound getters and
a 128-byte Flash.Read at offset zero return Not allowed at both unauthenticated
level 0 and successfully authenticated service level 2. Logout was verified.
No flash bytes were obtained and no write/reset was sent. Passive update
capture and the subsequent TLS tests did not acquire a firmware package.
Neither a compatible image nor full restore procedure is available. The owner
has since opened the chassis and supplied photographs; no factory reset or
firmware write has been performed by this investigation.
