# 440 iQ firmware reverse-engineering investigation

Started: 2026-09-12. Updated: 2026-10-30. **Complete2MiB main-MCU firmware acquired
and preserved. Wi-Fi-delivered owner-signed diagnostic and exact restore passed
with Pico USB and all debug leads physically disconnected. Full128-block pre/post
fingerprints, stable startup and native installer cleanup passed. The owner-enabled
0ec500 baseline is restored; the owner confirms a responsive restored home screen.**

Delivery uses Wi-Fi; activation/control and image checks use Bluetooth. This is
the fixed two-sector custom-patch route. A signed vendor download package, general
arbitrary-image installation and interrupted-write recovery remain unverified.
The known native configuration restart still occurs; the original mowing lockup
is not fixed. See the [current results and evidence](440IQ_FIRMWARE_BACKUP_AND_PROGRAMMING.md).

The owner authorized investigating unofficial extraction and firmware changes
after unsuccessful dealer service. This is a separate investigation from the
support task. The earlier report's blanket recommendation against reverse
engineering is not a technical finding that it is impossible.

## Results

### October 24 diagnostic write/restore cycle passed

One bounded live cycle programmed the `Random.c` to `Random.C` marker and its
recomputed checksums, verified all 2 MiB before/after startup, then restored
the original sectors and repeated the full-image/startup checks. The final
SHA-256 is exactly the original. Only sectors 6/23 were erased/programmed;
temporary debug settings were restored. The owner confirmed normal screen
response and no new errors, completing acceptance. Mower/Pico can remain
connected between software checks; power down before wiring changes. This establishes the main-MCU SWD write route, not a mowing fix
or a vendor package/update protocol. See [live evidence](440IQ_FIRST_WRITE_TEST_PLAN.md).

### October 23 diagnostic write/restore test prepared offline

The fixed `Random.c` to `Random.C` assertion-filename edit changes one text
byte plus two checksum bytes. Only sectors 6/23 are programmed; full original
and candidate images and sector backups are saved. Sixteen Python and
21 native Tcl checks passed, including failure handling and partial-sector
restoration. No live erase/program has occurred. The
[prepared test](440IQ_FIRST_WRITE_TEST_PLAN.md) awaits owner power/wiring confirmation.

### October 23 controlled SWD reset and bootloader interception passed

One explicit SYSRESETREQ reset-halt request stopped at the original bootloader
entry, PC `0x0801F164` and MSP `0x10000810`. After resume the application VTOR
returned to `0x08020000`. A complete third flash read is byte-for-byte
identical to both earlier 2 MiB images. Temporary debug settings were
restored. The owner reports normal screen response and no new error, then
disconnected battery and Pico USB. No erase/program/protection command was
issued. This proves startup interception of the known image; flash restore
or recovery when SWD is disabled remains untested.
See [reset test evidence and limits](440IQ_RESET_RECOVERY_TEST.md).

### October 23 full firmware, bootloader checksum and live CPU control

Two complete internal-flash readbacks have identical SHA-256
`5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9`.
The image includes main bootloader `40.105_Main-Boot-P21_112.1` and application
`40.16_Main-App-P21NA_112.3`. The bootloader's application-validation path
uses a 16-byte footer at `0x081FFF00`; its application length and both additive
checksums were reproduced from the matching copies. This is static validation,
not a modified-image boot test or a claim about the vendor package signature.

A real Cortex-M target successfully halted/resumed the processor, confirmed
through hardware status. OpenOCD reports 2 MiB dual-bank flash and all 24
sectors unprotected. Temporary low-power/watchdog debug settings were restored.
No firmware was written/erased, no protection changed and no reset requested.
The owner confirmed normal screen response, no new error, then disconnected
battery and Pico USB. The later controlled reset test passed as recorded
above. See [backup, image layout and programming path](440IQ_FIRMWARE_BACKUP_AND_PROGRAMMING.md).

### October 22 live SWD and unprotected 2 MiB internal flash

F/red is the verified debug clock, B/blue the data signal and I/white the
shared reference. Three parity-checked ARM DP-ID reads matched. Subsequent
register reads report STM32 device ID `0x434`, Cortex-M4, 2048 KiB flash and
RDP byte `0xAA` (level 0). The first eight internal-flash vector words were
successfully read. No target-memory writes, unlock, erase, halt or reset
were performed. Long MicroPython reads stopped on parity/ACK errors; two
partial readbacks match across 81,408 bytes. A complete backup remains
unverified. The owner confirmed the required GPIO rewire; official Raspberry
Pi debug-probe firmware is installed and OpenOCD's memory-AP-only identity
check passes. Its first long read lost DP contact after 1,028,096 bytes;
both older partial copies match its prefix. The bytes include
`40.105_Main-Boot-P21_112.1` and the expected main application version, with
a second vector-table candidate at `0x08020000`. A raw MCU dump is separate
from a signed update package
and a tested restore procedure.
See [live results and evidence](440IQ_BOARD_INSPECTION_NEXT_STEP.md).

### October 22 Pico prepared; runtime check without GPIO passed

The attached RP2040 Pico initially ran official MicroPython 1.29.0 and held the
unchanged reviewed identification script as a non-startup file. A check on
the actual Pico passed file-hash verification, import, fake-link scan bounds,
release and cancellation without calling `machine.Pin`. No physical SWD test
or mower command was performed during that initial preparation. Later live
results and the replacement official probe are recorded above.
See [Pico preparation evidence and next step](440IQ_BOARD_INSPECTION_NEXT_STEP.md).

### October 18 voltage survey complete; debug-pin identification prepared

The owner confirms new A–J wires and reports A 0 V, B 3.25 V, C 0.02 V,
D 3.25 V, E 0 V, F 0 V, G 3.25 V, H 3.25 V, I 0 V and J 3.25 V. No probe
is available. Combined with prior resistance measurements, these make J a
strong supply candidate and I the measured shared reference, but do not assign
SWDIO, SWCLK, reset or a verified MCU supply pin.

Prepared a restricted MicroPython SWD-ID experiment for an original RP2040
Pico/Pico H after reviewing existing pin-discovery software. It tries six
candidate pairs, validates ACK/parity/the expected ARM DPIDR three times, and
does not access target memory, flash or protection registers. Eleven host tests
pass. It remains an active electrical experiment requiring verified wiring,
series resistors and physical blade/wheel drive isolation. No real probe or
MicroPython hardware validation has occurred. A valid ID would establish a
debug connection candidate, not readable firmware or an installation route.
See [voltage evidence and the prepared experiment](440IQ_BOARD_INSPECTION_NEXT_STEP.md).

### October 13 installed debug-pad access constraint

Owner-reported low-range measurements put round contact I-to-USB-shell at
0.2 Ω, equal to the shorted-probe baseline. The rectangular pads are coated and
could not be measured. The installed round group is obscured by a plastic sheet;
the cable arrangement prevents moving the board with all connectors attached.
The proposed direct ten-pad voltage survey is deferred and is not a prerequisite
for further unpowered investigation. It would not establish a verified pinout.

The owner has fine-tip soldering tools and experience. Temporary labelled,
insulated measurement leads attached with battery and USB disconnected could
bring the contacts out past the sheet before normal refitting. No such harness
has been built. Electrical signal mapping and verification of the actual target
voltage remain prerequisites to debugger connection. See
[board findings and access proposal](440IQ_BOARD_INSPECTION_NEXT_STEP.md).

### October 12 photos identify the main MCU and debug-pad lead

The additional ten USB-board photos identify Application Board Type 6,
`5997027-01` Rev K, bare PCB `5997031-01 G`, and **STM32F469NIH6**. ST documents
this MCU as a Cortex-M4 with 2 MiB internal flash and SWD/JTAG support. An
Espressif shielded radio module and `JTAG`, `TRACE`, `SPI`, `WIFI` pad labels are
visible. External memory part numbers remain unreadable.

The owner reports near-zero resistance between the USB shell and radio shield
with USB and battery disconnected. This confirms a shared reference between
those parts, but does not map circuit ground or the debug signals. The subsequent
`mower-jtag.jpg` resolves ten round JTAG contacts and twenty rectangular
JTAG/TRACE contacts. The round contacts have local measurement labels A–J;
unpowered resistance mapping is next. No standard header pinout is assumed.
STLINK-V3MINIE is a compatible probe candidate, with connection adapter and
actual target voltage still undetermined. No probe was connected, and no debug
read or firmware write ran.

Actual protection settings are unknown. STM32F469 RDP level 1 to level 0
transition mass-erases flash; unlocking is not an acquisition procedure. If
readback is permitted, preserve two matching original dumps before considering
changes. A raw MCU dump would still require separate package/signature and
restore validation. See [board findings and next steps](440IQ_BOARD_INSPECTION_NEXT_STEP.md)
for photo provenance and ST's primary documentation. No executable firmware or
validated installation path has been acquired.

### October 12 USB service access works but flash reads are denied

The powered mower enumerated as `Husqvarna Automower FS` on COM5. Fixed USB
queries verified the owner's serial number, Main application 112.3, package
`5470181-06B_P21NA-SwPkg_112.3`, Main board type 27.6 and 81 percent battery.
Main external-flash readback and WifiBle application bounds/readback returned
Not allowed at login level zero. The exact models restrict those methods to
advanced authentication, so a normal operator PIN does not supply that access.

Read-only listings expose 419 unique Main files and 53 WifiBle files. No
executable package appears there, and the cached-update version is empty.
Two independent 4692-byte USB copies of the package index match the prior
preserved metadata, with SHA-256
`a133620d21ee0d351866377e985df3a32cfa6d64119c1bbd3f2c5481c0f0945d`.
No firmware bytes were recovered. Links and serial handles were closed, and no
authentication, reset, update check, installer action or mower-file write ran.

A duplicate-reply bug was reproduced and fixed in the shared protocol reader:
application requests now use distinct transaction IDs and match replies to
their requests. Both initial regressions failed; three final offline tests
pass. Corrected USB file reads were verified live; BLE transport validation is
offline. See [USB and board findings](440IQ_BOARD_INSPECTION_NEXT_STEP.md) and
`firmware-research/private/usb-inspection-20261012/` for evidence. The subsequent
photos above identify the processor; mapping debug access is the next acquisition
lead. A signed compatible firmware package and full flash/restore procedure
remain unavailable.

### Earlier public certificate tunnel fails verification

The owner-approved Cloudflare test reached certificate verification but failed
with Mbed TLS `-0x2700`, confirmed by the WifiBle diagnostic log containing the
exact temporary hostname. No decrypted request or firmware was acquired. The
log subsequently confirms a successful connection to Husqvarna after the
original endpoint was restored. Exact trust-policy cause and pinning remain
unproven. See [HTTPS tunnel findings](440IQ_HTTPS_TUNNEL_PROPOSAL.md).

The temporary tunnel, firewall rule, hotspot and PIN forms are closed. The owner
restored home Wi-Fi. Certificate controls are advanced-only in the exact model,
and no certificate store appears in the exposed WifiBle filesystem. Further
interception needs new trust-store/firmware evidence; another identical check
is not useful. Physical board identification is the next acquisition lead.

### Evening TLS test: self-signed certificate rejected

A local test server was reached through a temporary, readback-verified FOTA
endpoint change. The mower rejected its self-signed certificate with TLS alert
`unknown_ca`. Original `fota.husqvarna.net:443` was restored and verified, with
final login level zero. No firmware or decrypted request was obtained. See
[TLS trust test](440IQ_TLS_TRUST_TEST.md). A valid-CA certificate test remains a
possible next step if the owner has a domain; pinning is not established.

### Latest result: encrypted traffic captured, no firmware recovered

The controlled hotspot experiment is complete. Three PIN-authorized checks
across recorder revisions reported no offered firmware version. The final
recording observed encrypted FOTA traffic in both directions but has packet
gaps; it is not a complete update stream. No payload or download URL was
extracted, and no validated installation path exists. See
[packet capture findings](440IQ_PACKET_CAPTURE_FINDINGS.md) for evidence,
limitations and next candidates. The owner restored home Wi-Fi; the temporary
hotspot and PIN forms are closed. Work requiring the owner waits for their return.

### Prior recommendation: capture before reset or disassembly

The owner has reopened board access as an option and asked about interception.
See [capture and recovery next steps](440IQ_CAPTURE_AND_RECOVERY_NEXT_STEPS.md)
for new evidence and the current recommendation. The mower reports Wi-Fi
connected; a PC-only FOTA TLS handshake succeeded. The native site CBOR was
copied and all cloud-backup hashes verified, but full restoration is unproven.
Capture one update check on a controlled network first. Windows capture needs
an administrator session. No capture, reset, firmware installation or chassis
opening occurred in this step. The historical sections below retain prior states.

### Live flash-read permission test

After the owner refitted/powered on the mower, the bounded WifiBle test ran.
The exact application identity was 51.1_Wifi-BLE-App_112.1. At login level 0,
Flash.GetAppStart, Flash.GetAppStop and Flash.Read(offset=0,len=128) each
returned result 5 (Not allowed). No flash bytes were returned. Evidence:
private/ble-wifible-flash-read-probe-20260912.json.

The comparison under service authentication initially timed out before the
login precheck finished, with no authentication sent. A traced follow-up
successfully read Main's attempt counters (all 5), opened a fresh WifiBle
link, authenticated once using the requested vendor service key ID 2, and
verified level 2. The same three flash reads all returned result 5 again.
Logout was verified at level 0 and the temporary link was closed. Evidence:
private/ble-wifible-flash-read-service-precheck-trace.json. The earlier timeout
is not evidence of an authentication or read-permission rejection.

ble_flash_read_probe.py now has an explicit --vendor-source option for this
single service-login comparison. Its default still performs no authentication.
The service option neither supplies an advanced key nor changes any firmware
or security setting. No erase, write, unlock, reset or PIN command was sent.

This establishes actual denial of these WifiBle flash reads at levels 0 and 2,
not merely a schema restriction. It does not prove every possible extraction
route impossible. With the chassis kept sealed, the remaining dependencies are
a compatible firmware package from another authorized source or access to the
required advanced credential. Neither is currently available. The complete
firmware-acquisition and validated-installation objective remains incomplete.

### Owner label photos and sealed-chassis constraint

The owner supplied three label photographs on 2026-09-12. They confirm product
970727601, AM 440 iQ, type P21NA, year 2025, and EPOS plug-in type 15.9.1,
part 5475714-02. Radio-module labels list FCC IDs 2AC7Z-ESPS3WROOM1,
ZASHQ-RAD-1, MCQ-XB9XR and XMR202005BG95M5. Serial numbers and the full HID
remain in the owner's original photos rather than this public report.

The owner reports no accessible plugs without opening the sealed chassis and
does not want to break that seal. The display/control assembly has not been
removed. Leave both intact. The mower is currently off; no live command was
sent during this photo-review step. Neither the labels nor a module datasheet
establishes a service connector, pinout, or actual security-fuse settings.
The [ESP32-S3 module datasheet](https://documentation.espressif.com/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf)
describes chip download interfaces, but does not establish access to them in
this mower. A module image would also not equal the main navigation firmware.

Correction to the earlier readback conclusion: the exact protocol models mark
flash reads as advanced-only, and the live challenges established key ID 3.
We have not yet directly tested whether the running firmware rejects Flash.Read
or the application-bound getters at login level zero. Do not equate schema
metadata with a measured rejection of every read operation.

Prepared ble_flash_read_probe.py for that bounded test. It verifies the exact
WifiBle application identity, reads Flash.GetAppStart/GetAppStop, and requests
at most 128 bytes at flash offset zero using Flash.Read. It has no arbitrary
address input, authentication, erase, write, unlock or reset operation. Offline
fake-transport validation checked exact command bytes, rejection handling,
sample-size bound and the identity gate. The live test awaits the owner
refitting the cover and powering on the stopped mower within Bluetooth range.

### Current result after enabling Bluetooth pairing

**Paired Bluetooth protocol access, local service authentication and file
readback now work. A complete firmware payload has still not been acquired or
installed.** This supersedes the pairing blocker in the earlier session below.

Verified on the owner's mower:

- Read main node `40.16_Main-App-P21NA_112.3` and the package version over BLE,
  independently confirming the phone's values.
- Retrieved the exact main-node protocol model from the official updater's
  model service: 3,977 methods, metadata checksum a92db2f5b2f41a89ffc38da5187dd1.
  Retrieved matching ComBoard and WifiBle protocol models too. These JSON files
  are protocol definitions, not executable firmware.
- Discovered 12 nodes and read every application version. All match their
  corresponding entries in the installed package index.
- Listed 423 main-node filesystem entries and 53 WifiBle filesystem entries.
  Main volume 0 is described as external QSPI flash; WifiBle volume 0 is an
  Espressif SPIFFS partition. Neither listing shows an obvious complete firmware
  bundle or application image. This does not prove no payload exists elsewhere
  in flash. ComBoard exposes FileSystemBridge rather than this filesystem API.
- Copied `System/SwPkg/index.jbor`, 4,692 bytes, using read=1/write=0/create=0.
  Decoded its CBOR contents: exact image names, supported board types and
  external software branch names for package 112.3. This is a manifest, not the
  images it names. Original and decoded copies are private.
- Copied `System/.installresult`, 6 bytes, SHA-256
  0371b6e6528ffaa8068c8d110489c3b5f1fafa1ef3c2e766b9771108b1f76ca0.
  Both this record and InstallerResult.Get report Installation OK. The pending
  configuration flag is false. These findings do not support a failed firmware
  installation as the established cause of the mower's reported malfunction.
- FOTA reads: available=true, state=Idle, offered/downloaded update version
  empty, connection status=Not connected, last-check timestamp=0,
  bundle-not-found=false, invalid-hardware-configuration=false. These are a
  snapshot, not proof of backend health or absence of a newer release.
- Read reported board types through SystemNodeInfo. WifiBle reports 0.0 in
  this inventory; do not silently replace it with a guessed hardware revision.
- Performed one vendor-style local service challenge-response authentication.
  The mower requested key ID 2, accepted the response and reported service
  level 2. Read FOTA host `fota.husqvarna.net`, port 443. Logged out this link
  and verified level 0 afterward. No advanced login or PIN guess was attempted.
  This local service authentication grants no dealer-cloud credentials.
- A bounded HTTPS HEAD at the reported FOTA host timed out without response.
  That does not establish its wire protocol or whether mower connections work.

The channel-open timeouts were traced to channel IDs with bit 31 set. Every
captured failure had an ID above int.MaxValue; lower IDs succeeded. The tool
now matches the vendor's positive signed-32-bit ID range. It also decodes the
SetProtocol result as the selected payload type, matching the vendor code,
and closes its temporary link when finished. Captured packet checks verify
CRC, lengths, fragmented/coalesced delivery and the channel-ID bound.

The concrete programming route under investigation is now: authenticated BLE
transport to Main, file transfer to the main filesystem, then the package's
installer entry point. The exact schema includes FileSystem.Open/Write/Close
and Firmware.ExtractInstallerFile (family 4842, command 1, filename length 196).
These write/install operations have **not** been run. A correct signed payload,
its layout and recovery behavior are still required; the package index alone
is insufficient. There is no verified custom-image flashing procedure yet.

New tools: ble_status.py, ble_files.py, ble_discover.py, ble_node_versions.py,
ble_service_read.py. Their reports, downloaded models and copied mower files
are in firmware-research/private/. The service tool reads proprietary key
material only from the locally extracted vendor source and does not include
that material in its own source or report. Bluetooth pairing is retained;
temporary service login was ended. No firmware write, reset, motion command,
map deletion or safety-sensor bypass occurred.

### Authorized package lookup and operator-access dependency

The user explicitly approved sending the serial number and board inventory to
the specified consumer backend. The earlier automatic-review approval blocker
is resolved. The approved request returned HTTP 404 with application status 502,
"Failed to find matching bundle for device."

Inspection of MowerG4.GetMowerBoardCollectionWithNativeAttributes then identified
an inventory-filter difference: the vendor skips records without a serial and
zero-type/zero-serial placeholders. A fresh local inventory read confirmed that
WifiBle has type 0.0 and an **empty** serial, not a verified numeric-zero serial.
The request tool now follows that vendor filter rather than inventing a board
type. A verified preview contains 10 distinct board types. The corrected,
authorized request returned HTTP 404, application status 501: missing blob
3197bcc1-4309-49d8-9c92-966e5490c6d1.zip. Thus this consumer route identifies a
blob but cannot supply it. This is not proof that the mower's separate FOTA
service or dealer service lacks the firmware.

Private responses: 440iq-approved-package-response.json and
440iq-vendor-filter-package-response.json. The complete local board evidence is
ble-board-inventory-refreshed.json. An initial inventory read failed because
the cached node count was empty; the next read found all 12 nodes. A later
service session explicitly refreshed an empty SystemNodeInfo cache and read
12 nodes successfully; no firmware programming was involved.

One normal FOTA check was attempted using the working service session after
reading both automatic-install flags as false. Fota.CheckForUpdate returned
protocol result 5, Not allowed. The exact schema permits operator or advanced
access for that method, not service level. The service session was logged out
and level zero verified afterward. No download was triggered by that rejected
command, and no install or settings-change command was sent.

Prepared ble_operator_check.py and open_operator_pin_prompt.ps1 for local masked
PIN entry. They provide one owner-PIN attempt and one download check, with no
PIN in command-line arguments, report or packet log. They refuse a PIN attempt
when its remaining-attempt counter is zero, refuse the download check if either
automatic-install flag is set, and log out afterward. The Python helper compiles;
the PowerShell prompt parses; an offline fake-transport test verified PIN packet
redaction and response decoding. The owner authorized opening the prompt.
The first Windows PowerShell launch was blocked by its script execution policy
before the form opened. A process-only execution-policy override passed a
preflight that constructs and disposes the form without asking for or sending
a PIN. The corrected launch reached `awaiting_local_input` at 14:15 local time,
but the user could not see the dialog; the process had no visible main-window
handle. That phase did not prove a visible window. The exact unused process
was stopped after checking its PID, name and start time.

Replaced the entry surface with local_pin_form.py, a loopback-only web form.
The server binds 127.0.0.1 on an allocated port, requires a random URL token
and matching Host plus a separate hidden form token for POST, uses a masked four-digit field, accepts
only one submission, and passes the PIN through the helper's stdin pipe.
HTTP request logging is disabled; PINs are not written to files or process
arguments. Verified HTTP 200, password input and no-store response header.
The user saw the first browser form, but submission was rejected before any
helper launch. The original exact-Origin check was replaced with a separate
unguessable hidden form token to support embedded-browser form submissions.
Offline HTTP tests with hardware execution stubbed out verified missing/wrong
tokens and foreign Host rejection, opaque-Origin acceptance with the correct
token, and duplicate-submission rejection. The unused original server was
stopped after verifying its listener owner, process path, parent and start time.
The corrected browser panel opening was queued; a direct local link is also provided.
PIN-based operator access subsequently succeeded as recorded below.
The launcher now writes only non-secret lifecycle phases and exception types
to private/operator-prompt-*.json, distinguishing cancellation, launch failure
and helper completion. It does not record PIN values or exception messages.

### Successful owner login and completed download check

The owner submitted the PIN through the corrected loopback browser form.
operator-check-20260912T192434710731Z.json records one PIN submission, operator
level 1, both automatic-install flags false, and an accepted Fota.CheckForUpdate.
All six ten-second observations reported Idle, an empty downloaded version,
and connection status Connected. The helper logged out and verified level 0.
The verified one-use web server was then stopped. The tool saved no PIN.

ble-status-after-operator-check.json subsequently reported enabled/ready=true,
Idle, no downloaded version, serviceRequested=false, transfer progress zero,
and no bundle-not-found or invalid-hardware flag. Last-check timestamp changed
from zero to 1789223923. Its UTC interpretation is 2026-09-12T14:38:43Z; the
mower clock is not calibrated to the PC observation clock, so do not present
that value as a verified wall-clock completion time. The unchanged successful
installation record still refers to the earlier installation, not a new one.

The new main filesystem listing returned 419 entries. Changes relative to the
earlier listing were diagnostic logs and telemetry, with no new firmware image
or package file. One 4,111-byte gzip diagnostic log was copied read-only; its
contents do not establish a package-download failure reason. A search of public
package/component names found no usable download; the existing release-note
page describes older 112.2, not an available payload for installed 112.3.

Direct application readback remains gated by advanced authentication. Exact
models expose WifiBle Flash.Read/GetAppStart/GetAppStop and Main SpiFlash.Read
only at advanced level. New ble_access_probe.py requested one unanswered
advanced challenge on each node. Both returned key ID 3. The vendor's offline
service key is ID 2; key ID 3 uses its authenticated backend-signing route.
No incorrect signature, credential guess, flash read/write or installation
operation was attempted. Logout of an unauthenticated challenge returned 1;
the temporary links were closed. A separate read in
ble-auth-state-after-metadata.json verified level 0 and all four remaining
attempt counters equal to 5.

**Still missing:** an executable firmware package or application dump, and a
validated installation/rollback procedure. The next independent extraction
route requires identifying the actual 440 iQ service/debug connection and
board markings. No pinout or electrical voltage has been verified. The operator
manual's page 44 describes the removable top cover and warns that the body is
wired to the chassis; identifying visible connectors does not require guessing
connections or removing the wired body. Physical readout may also be protected;
photos and board identification are prerequisites, not proof it will succeed.

### Earlier hardware session

The phone was reconnected and authorized over ADB. A PC BLE scan found AM440 iQ,
and an unpaired GATT identity read succeeded: device name AM440 iQ, protocol
descriptor Automower. This generic descriptor is not a firmware fingerprint.
The app's mower details identify the owner's mower and show:

- Mower: `5470181-06B_P21NA-SwPkg_112.3`.
- Charging station: `5312252-07A_CS-NERA-SwPkg_68.3`.
- Dashboard: Paused, 94% battery at observation time.

These live app values supersede the earlier unknown installed-version state.
No firmware package has been acquired. The older public 112.2 release-note
reference below is not this mower's installed version.

Added `firmware-research/ble_status.py` with a fixed allowlist: node version,
software-package version, FOTA availability/state/offered version, and login
level. The transport establishes a temporary linked channel and selects its
protocol. It has no PIN input, firmware action, filesystem write or motor
command. Optional normal OS pairing requires --pair. The status request IDs
and zero-argument definitions match across the extracted Android schemas.
CRC comparison against the inspected reference passed for 300 input vectors;
the standard CRC check vector, malformed-checksum rejection and compilation
also passed. The official model service returned LinkManager_v5_rc1.json,
which was used to check link-response layouts. This JSON is protocol metadata,
not firmware.

Live status probing stopped at notification subscription with GATT Insufficient
Authentication, before any linked protocol request was sent. A subsequent
normal Windows pairing attempt returned FAILED. The owner has been asked to
enter their PIN locally if prompted and enable Bluetooth pairing through the
mower's Connect menu. Status decoding and all service/file access remain
unverified on this hardware.

One app UI correction: the label "Check for Firmware updates" is a switch for
automatic checks, not a check-now button. It was briefly changed from on to off
and immediately restored; a fresh UI hierarchy confirms checked=true. No
installation action was taken. Earlier statements below about no setting
changes describe the earlier offline stage, before this corrected UI action.

Private evidence: ble-nearby-20260912.json, ble-identity-20260912.json,
phone-details.xml, phone-updates-restored.xml, ble-status-20260912.json,
ble-status-paired-20260912.json and linkmanager-full.json under
firmware-research/private/. No PIN was requested over chat or submitted.

| Item | Verified result |
| --- | --- |
| Official consumer updater | Downloaded Robotic Mower Upgrade 2.1.3, 72,406,688 bytes; Windows Authenticode status Valid, signer Husqvarna AB |
| Static extraction | Recovered embedded MSI and CAB without launching installer; CAB integrity test passed for 967 files |
| Relevant programming library | Extracted TifBase.dll; contains G4 firmware/filesystem methods and explicit MowerP21NA support |
| Owner's Android app | Copied installed com.husqvarna.automowerconnect, version 2026.6.1 / code 2600601; 73,948,485 bytes |
| App protocol data | Extracted 164 TIF JSON definitions; found Fota and CSFota commands, numeric IDs and parameter types |
| App firmware payload | No files with .bin, .hex, .srec, .swpkg or .zip suffixes found; this does not rule out differently named embedded data |
| Model identity | App enum maps 440 iQ to deviceType 42, deviceVariant 3; 410 iQ and 420 iQ are variants 1 and 2 |
| Consumer model catalog | Read-only GET succeeded; 112 entries, none for Husqvarna 440 iQ |
| Owner-specific package request | HTTP 404, application statusCode 501: missing blob 3197bcc1-4309-49d8-9c92-966e5490c6d1.zip |
| Service blob request | Exact blob URL returned HTTP 401: subscription key required |

The package request used this mower's serial from the existing private backup,
device type/variant from the installed app, and isClassic=false. Board types
were omitted because no board inventory has been read. Therefore the returned
blob ID is a lead, **not proof of a compatible package, a firmware version, or
the cause of the mower's fault**. The consumer service may have different
coverage from the mower's FOTA service. No other product identity was submitted.

## Package acquisition mechanisms recovered

The consumer updater's BundleService requests:

```text
GET https://consumer-backend-api.azurewebsites.net/bundles/link
    ?serialNumber=<owner serial>
    &deviceType=<type>
    &deviceVariant=<variant>
    &isClassic=<boolean>
    &boardTypes=<board type> ...
```

It uses a client header implemented by the publicly distributed consumer app.
The expected response includes DownloadUri. It downloads that URI and saves a
ZIP named from serial/type/variant. The client value is intentionally omitted
here. The live catalog and package replies are saved privately.

TifBase also contains a service bundle API:

```text
https://hqvrobotics.azure-api.net/bundles/
    blob/<blob filename>
    indexes/blobid/<blob id>
    index/softwarepackage/version/<version>
```

The library uses user credentials for service calls. An unauthenticated GET of
the exact blob returned by the consumer backend was rejected with HTTP 401.
No dealer credentials were obtained, and no access restriction was bypassed.

Husqvarna's release-note page identifies
`5470181-06A_P21NA-Swpkg_112.2`. There is no evidence linking the missing blob
above to that release. The mower's currently installed version is still needed.

## What we know about loading firmware

There are two distinct mechanisms; neither is yet a working custom-image loader.

**App-managed FOTA:** the Android app has POST methods for
`app/v1/mowers/{mowerid}/fota/apply` and
`app/v1/mowers/{mowerid}/csfota/apply`. These methods take a mower ID, with no
firmware-file parameter. They request installation of an update managed by the
mower/backend; they do not upload a chosen image. These are private app routes,
not methods in the public developer OpenAPI. No such POST was sent.

The bundled TIF definitions include these Fota methods:

| Method | Message type | Subcommand | Purpose |
| --- | ---: | ---: | --- |
| GetState | 5296 | 6 | Read update state |
| CheckForUpdate | 5296 | 8 | Request an update check; changes state |
| GetUpdateVersion | 5296 | 9 | Read offered package version |
| ApplyUpdate | 5296 | 10 | Request installation; changes state |
| GetTransferProgress | 5296 | 36 | Read transfer progress where supported |

These values occur in bundled definitions for multiple firmware models. The
correct model fingerprint, addressing, framing and login state must be matched
to the actual mower before use. Empty loginLevels arrays do not establish that
authentication is unnecessary. No raw mower commands were sent.

**Wired service programming:** TifBase has serial-transport initialization,
device/board inventory, bundle execution, file transfer and installer state
handling. G4 FileSystem implements listing and reading, as well as separate
write/remove operations. Firmware exposes `Firmware.ExtractInstaller()` and
`Installer.GetState()`, and treats states 14 as done and 15/16 as errors.
Those names are internal protocol operations, not shell commands.

The P21NA class identifies separate MainInstaller, MotorControl, BMS, ComBoard,
WifiBle, RTKMower and sensor nodes. A package can involve several components;
it must not be treated as a single interchangeable controller binary.

The remaining unknowns are the 440 iQ service connector and electrical interface,
its actual board inventory, service authentication, the exact bundle's scripts
and component images, signature enforcement, rollback rules and configuration
effects. Finding a file-write method does not prove a modified image will boot.

## Next experiment

1. Record the current mower and charging-station software versions from the
   owner app. Capture read-only Bluetooth status and the active TIF fingerprint
   if possible; the Android copy is already available, so copying it again is
   unnecessary.
2. Identify the actual 440 iQ service connector from model-specific evidence
   before connecting a PC or probe. Read device/board inventory and determine
   whether the G4 filesystem exposes a cached update package. Prefer a cached
   package read over an initial flash experiment. Accessibility remains unproven.
3. For any acquired package, preserve the original and its hash; inspect its
   manifest, scripts, component targets and signatures offline. Establish a
   recovery/readback route and test the transport before preparing a write.
4. Present a concrete first-write procedure only after identifying the package,
   target and restoration limits. Keep the machine immobilized and cutter power
   isolated for service experiments; retain lift/STOP/collision protections.

The existing API backup preserves geometry and settings as evidence; it is not
a complete flash or restorable EPOS backup. No factory reset, map deletion,
pairing reset, firmware action, motor command or sensor bypass occurred here.

## Follow-up: local service access and physical connection

Further static inspection found a concrete candidate for **local service
authentication**, but no new firmware package. G4.Security.LoginServiceAsync
requests a service-level challenge and uses an offline response implementation
for specific key IDs. It has not been run against this mower. The accepted key
ID, protocol availability and authentication requirements remain unknown.
Proprietary key material is not reproduced here. This local login does not
establish access to dealer downloads or permission to boot unsigned firmware.

The service API's HttpAuthorizer uses both Ocp-Apim-Subscription-Key from an
authenticated user profile and a token header containing its access token,
plus an optional x-api-key. The download service also checks the profile's
bundles/read permission. The initial HTTP 401 is not evidence that an arbitrary
subscription key alone would grant access. No dealer credentials were obtained.

The official 410iQ/420iQ/440iQ operator manual, document 2455-007 dated
2026-06-16, page 40 section 5.11, confirms that the mower itself downloads
firmware over cellular or Wi-Fi; the app offers the installation action. Page
40 was rendered and visually checked. This supports looking for a cache on the
mower, but does not establish that one exists or can be read. The manual does
not identify a USB service port. Older 440 documentation is not evidence for
the 440 iQ connector.

The recovered G4.FileSystem.Read implementation opens a path with read=1,
write=0 and create=0, reads blocks into a stream and closes the handle. No
cached package path has been identified. Listing and readback are distinct
from programming. The updater uses serial defaults of 115200 baud, 8 data
bits, no parity, one stop bit and RTS disabled. These values do not establish
the connector's voltage or pinout. Its automatic discovery over all serial
ports was not executed. The firmware wrapper calls SoftwareUpdate.Execute
with a filename and software type; the missing package's scripts, targets and
programming order are still needed. ExtractInstaller alone is not a complete
installation procedure.

Added `firmware-research/ble_inventory.py`. It scans for the Husqvarna company
ID or known service UUID. It connects only if an explicit address is supplied
and rediscovered in that scan, then reads only the device-name and protocol-
descriptor characteristics. It performs no automatic pairing, notification
subscription or GATT writes. Reports include local identifiers and belong in
private/. Existing reports are not overwritten.

From the firmware-research directory:

```powershell
& .\tools\ble-venv\Scripts\python.exe .\ble_inventory.py `
  --output .\private\new-ble-scan.json
# After identifying the owner's advertised address in that report:
& .\tools\ble-venv\Scripts\python.exe .\ble_inventory.py `
  --address '<owner mower address>' --output .\private\new-ble-identity.json
```

Validation: Python compilation and help invocation passed; a live 15-second
scan completed with zero candidates. An earlier independent scanner also found
none. The optional identity read is untested on hardware. ADB currently lists
no phone. The next dependency is physical access: reconnect the authorized
Android phone, obtain its displayed mower firmware version if available, and
establish whether the mower is within PC Bluetooth range. No PIN request has
occurred. No service login, filesystem access, raw protocol write, configuration
change or firmware operation was attempted against the mower.

Sources: [440 iQ support](https://www.husqvarna.com/us/support/automower-440-iq/)
and the [operator manual, section 5.11](https://www-static-nw.husqvarna.com/hbd/tdrdownload/v2/pub000104398/doc000258616/OM/7XCxrMRUh66jBVklx73c05gOPes).
The service findings come from the locally recovered TifBase library.

## Reproduction and evidence

Working directory: `F:\repos\RoboMower\firmware-research`.

`extract_updater.py` accepts only the downloaded updater's SHA-256. It finds the
embedded MSI/CAB, reverses the first 512 bytes' XOR-FF wrapping, checks lengths
and writes a manifest. This concerns the Windows installer container; it is not
decryption of mower firmware or defeat of firmware signing.

```powershell
python .\firmware-research\extract_updater.py `
  .\firmware-research\downloads\RoboticMowerUpgrade.exe `
  .\firmware-research\extracted\another-verification
& 'C:\Program Files\7-Zip\7z.exe' t `
  .\firmware-research\extracted\another-verification\payload.cab
```

Use a new output directory. Do not run the extracted updater or bundle scripts
against the mower during offline inspection.

Source pointers under `firmware-research/analysis`:

- BundleService.cs: consumer download request and ZIP handling.
- CatalogService.cs: supported-product catalog checks.
- TifDeviceService.cs: inventory and serial transport.
- G4Firmware.cs and G4FileSystem.cs: installer and file operations.
- MowerP21NA.cs: P21NA component topology.
- BundleStorageService.cs: service blob routes and credential handling.
- android-update-methods.json: definitions extracted directly from APK assets.

Private Android decompilation pointers:

- `sources/com/husqvarna/mowerplatform/domain/objects/System$Model.java`
- `sources/o40/i.java`: app FOTA POST declarations.
- `sources/com/husqvarna/mowerplatform/domain/repositories/FotaRepository.java`

ILSpy 9.1.0.7988 decompiled the selected .NET classes. JADX 1.5.6 processed
14,345 classes but reported 321 decompilation errors; its output is partial and
must not be treated as rebuildable source. TIF JSON findings come directly from
the APK and are independent of those Java decompilation errors.

SHA-256 values:

| File | SHA-256 |
| --- | --- |
| RoboticMowerUpgrade.exe | c2b27593e01fd832ea7d375d3320748d1866bbf3cd8713be621bbedc7264690c |
| TifBase.dll | cf6edf3a9a5922f7b2895e3d3d8980ae48443eee4c6c7d9b6c63e890c5efb90c |
| RoboticMowerUpgrade.dll | 663cca90ca3f9a03b29d63ef24fa2485276ee9a455956a1cbe5a707ebedf0033 |
| Owner APK base.apk | eef10f3b757ba8730d02befcd1cc1765adc714ff796b784ac254f21defe7273a |

Downloaded binaries, decompiled proprietary code and phone material are ignored
by the research folder's .gitignore. Do not publish these artifacts or client
credentials with the report. The original recovery report was left untouched.

## Public sources

- [GARDENA official updater page](https://www.gardena.com/int/c/support/planning-advice/robotic-lawnmowers/maintenance/software-update)
- [Official updater download](https://consumerstorageaccountv2.blob.core.windows.net/installers/Robotic%20Mower%20Upgrade.exe)
- [440 iQ family release notes](https://www.husqvarna.com/au/support/husqvarna-self-service/what-s-new-in-the-latest-firmware-update-for-automower-410iq420iq-and-440iq-ka-70411/)
- [AutoMower-BLE source](https://github.com/alistair23/AutoMower-BLE/tree/4bf4b00959f9ef712b5e1beebd725b0c75c80637): downloaded and inspected; no firmware loader found.
- [Author's Android/BLE reverse-engineering account](https://www.alistair23.me/2024/01/06/reverse-engineering-automower-ble/)
- [ILSpy](https://github.com/icsharpcode/ILSpy)
- [JADX release](https://github.com/skylot/jadx/releases/tag/v1.5.6)
