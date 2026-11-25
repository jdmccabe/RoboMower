# Reusing the native onboard collector

November 4, 2026. **Five native configurations and one saved log were copied and
decoded from the owner mower.** This establishes an existing onboard recording
format and public read-only retrieval. Custom channel setup, uninterrupted
sampling, map qualification and unattended Wi-Fi upload are separate gates.
The November 5 trials verified that an owned channel 8 settings change and
its rollback survive restart. The corrected profile saved 12 complete
stationary samples, and the saved file was verified again after restore.

The checked [portable logger and receiver](440IQ_ONBOARD_LOGGING.md) remain a
fallback and possible interchange format. Native collection could avoid a new
logging task and storage writer.

## Accepted physical read

The owner confirmed the mower awake/stopped near this PC, phone Bluetooth off,
and Pico disconnected. Three distinct file captures verified the exact owner
serial and Main `40.16_Main-App-P21NA_112.3` before copying their fixed files.
Every file passed its byte/hash checks and complete CBOR consumption. The saved
log passed complete gzip/CRC validation with no extra member or trailing data.
All known file/listing handles and temporary links closed normally.

| Copied source | Bytes | Decoded content |
| --- | --- | --- |
| `Configs/LonaTimerData_emb.jbor` | 1,153 | One node, nine commands |
| `Configs/MowerCyclePositionData_emb.jbor` | 826 | One node, seven commands |
| `Configs/MowerCycleSlowPositionData_emb.jbor` | 4,922 | Four nodes, 52 commands |
| `Configs/MowerCyclePeriodicData_emb.jbor` | 12,256 | Six nodes, 105 commands |
| `Configs/MowerCycleMowerStateData_emb.jbor` | 18,400 | Two nodes, 162 commands |
| `GenericDataCollector/Channel4/multiChannel_20194.cbor.gzip` | 4,110 | 15,694 expanded bytes; one CBOR document, 32 recordings |

No authentication, configuration, recording trigger, file creation/deletion,
firmware, restart or movement request was sent to the mower. Local copies and
precise location data remain in ignored private storage. The public
[read/decoder verification](verification/native-collector-read-2026-11-04.json)
contains hashes and counts, not the owner's coordinates or authentication data.
The earlier [preparation record](verification/native-collector-preparation-2026-11-04.json)
is preserved as historical offline evidence.

## What the saved log contains

| Main command | Recorded responses |
| --- | --- |
| Local 2D position and accuracy | 32 |
| Altitude and heading/accuracy | 32 each |
| Roll/pitch/yaw and slope | 14 each |
| Driver speed and steering | 18 each |
| Mower mode/state/activity/error | 21 each |
| GPS position and RTK solution | 21 each |
| Battery, Wi-Fi and reference-signal information | Present |
| Measured blade speed `5318/7` | Absent in this file |
| Wheel-rotation counter `4338/14` | Absent in this file |
| Local origin `5242/11` | Absent in this file; requested by the periodic config |

The recording's raw millisecond field spans 368,496 ms, with a largest step of
231,085 ms. Its 32 sequence values are consecutive. Consecutive sequence numbers
do not establish uniform sampling or a continuous motion trace. Omitted values
remain absent; the decoder does not forward-fill or interpolate.

`st`, `ms` and `sc` are retained as raw source fields. Single-chain files with
the native sequence counter disabled omit `sc` in every row. The decoder
keeps that field absent as `sc_raw: null` and rejects mixed formats within
one file. Absolute wall-clock/timezone
calibration, exact acquisition windows, boot identity across files and sensor
lag remain unqualified. File receipt time is separate from acquisition time.
The selected saved file is historical, not a live reading of the current pose.

The Main decoder resolves the RPC names for all 839 Main response entries and
fully types 773. Sixty indexed results have a width different from their full
RPC schema; six contain the unsupported `tUnixTime` pseudo-type. Those entries
remain raw. Another 472 responses from RTKMower, MotorControl and BMS remain raw
because the exact Main schema cannot decode other nodes. Some config RTK version
labels also differ from the version recorded in the log; they are not silently
substituted for that node's schema.

These observations earn **no calibrated terrain or cutting credit**. Tilt still
needs mounting/motion calibration. Cutting needs measured blade feedback,
qualified cutter position/footprint, quality and timing. Driver motion or a
mowing state alone does not establish that grass was cut.

## Native configuration format

All five copied files contain one CBOR map with `fileType: GenericDataCollector`.
The shared header has `articleNumber`, `deviceGroup`, `deviceType`,
`deviceVariant`, `revision`, `version` and `nodes`. Each node declares `name`,
`type`, `tifDefinitionFile` and `commands`.

Each command has these five fields:

| Field | Copied encoding |
| --- | --- |
| `desc` | Human-readable command description |
| `msgType` | Decimal string for the RPC family |
| `subCmd` | Decimal string for the RPC command |
| `payload` | Hexadecimal input bytes |
| `expectedRsp` | Hexadecimal response template; its complete runtime semantics remain unqualified |

For example, `Orientation.GetOrientation()` is declared as family `4958`,
command `5`, empty payload and a six-byte zero response template. This is format
evidence, not an uploadable or qualified acquisition plan. Repeat interval,
repeat cycles, retention and autostart belong to separate channel settings;
these files alone do not establish their active values.

**Do not replay a vendor file as a sensor-only plan.** The position and state
configs contain `Obstacle.StackPop`, which the model explicitly describes as
removing an obstacle-stack entry. It was copied as data, never executed by this
work. A future observation plan must use an exact audited operation/argument
allowlist; a command name that looks like a getter is insufficient.

## Log envelope and IDs

The gzip payload is one CBOR map with `swPkgVersion`, `cfgPkgVersion`, `nodes`
and `recordings`. Node indices are explicit `ni` values, not array positions.
Each recording has raw `sc`, `st`, `ms` and an `rsp` array. A response identifies
its node and carries the `a` response groups.

The observed `s` group maps a composite **RPC command ID** to bytes:

```text
commandId = (msgType << 16) | subCmd
```

The observed `fl` group maps that ID to indexed response bytes. Selector and raw
bytes are preserved. The decoder uses the exact RPC response schema only when
the node/version, shape, widths and any echoed index match. Attribute IDs must
not be substituted for command IDs, even when some numeric values coincide.
Unknown schemas/encodings stay opaque. Repeated identical getters must not be
assumed to preserve distinct before/after snapshots inside a map keyed by the
same command/selector.

## Initial access refusal

A separate identity-verified, unauthenticated getter probe requested only
`GenericDataCollector.GetAvailable` (`5412/0`). It returned result **5** without
payload; the probe stopped there and closed normally. Metadata marks it as
**Advanced** access. Enabled state, free/internal channels, locking and runtime
configuration were therefore not read. Refusal is not evidence that the
collector is disabled or that generic channels are unavailable.

The exact archive has ten maximum channels, with 0–3 named LONA, 4–7 MowerCycle
and 8–9 Generic. Logger handles 4/5 are named for the generic channels. These
names do not prove that 8/9 are currently free. UI channel mapping uses runtime
internal-channel flags. No login, PIN attempt, signature/lock change or global
security relaxation was attempted to get past the management restriction.

### Authenticated status extension

Follow-up on November 4 traced the exact native admission routine at
`0x08032978`. It searches 1,541 eight-byte records at `0x08032C50`. None names
the collector families `5412`, `5612` or `7108`; their access falls back to the
Advanced bit. Isolated ARM execution reproduced result 5 for public, operator
and service sessions. This is the access refusal's cause, not a disabled logger.
The exact metadata exposes no NativeAttributes protocol alias for these settings.
The recovered service key cannot authenticate as Advanced; no Advanced login
or backend credential guess was attempted.

A fixed [read-only extension](../firmware-research/prepare_collector_diagnostics.py)
runs the original admission decision first. It can change only a denied result,
for an already authenticated **service-level 2** link, with these exact inputs:

| Added service read | Scope |
| --- | --- |
| Available, Enabled, NumberOfChannels, MaxNumberOfChannels | No arguments |
| InternalChannelSignatureCheckEnabled, InternalChannelLocked | No arguments; existing controls are preserved |
| ChannelCfg, ChannelIsInternal, ChannelIsUsed, State, DbgInfo | Exact four-byte channel selector, only 8 or 9 |

It grants no settings, acquisition, clear, flush, deletion, subscription or
motion command. It does not grant Advanced login or change authentication
state, keys, fallback flags, internal locks or signature checks. Ordinary
native grants remain intact. All 1,541 existing table records, at all six login
levels, kept their original decisions in the isolated ARM comparison.

The image changes only sectors **5 and 23**: one branch in the access routine,
an annex at `0x081EF400` with its original-prologue trampoline at `0x081EF600`,
and native application/footer checksums. The code adds no task, global RAM,
logging cadence or storage allocation. It is distinct from the earlier
sector-6/23 diagnostic. Those older physical tests do **not** qualify this new
patch or geometry.

[Fixed unsigned preparation](../firmware-research/prepare_collector_read_workers.py),
[matching recovery fixtures](../firmware-research/collector_read_recovery.py),
[the signed trial host](../firmware-research/collector_read_trial.py) and
[the status reader](../firmware-research/read_collector_management.py) are checked
offline. The exact diagnostic and restore have been signed locally with the
already installed owner key. Private keys, signatures and full images remain
excluded from Git. The reader requires the complete diagnostic fingerprint
and its owned installation proof before a collector request; it cannot repeat
the refused getter on the unchanged mower.

**45 offline checks passed:** nine native-policy cases, eight fresh worker/MMIO
cases, fifteen native Jim Tcl recovery cases, ten host protocol/admission cases
and three reader checks. Native cryptography, BLE, actual erase timing and real
resource/cadence behavior are separate physical qualifications. Tests reproduced
both the original access refusal and a later preflight-reporting defect before
their respective fixes.

The owner confirmed an assembled safe-space trial with the Pico detached. The
first live preflight read Main identity/status and reported **Paused (5), no
active error, no driver owner, Require PIN off, active power and 25% battery**.
Paused did not satisfy the required Stopped (2) gate. A failed unauthenticated
Logout then masked that rejection; the host now preserves primary errors and
checks login level before cleanup. The failed result, exact executed source
and its source seal are preserved privately. No image fingerprint, service
authentication, file upload, staging, restart or firmware write was reached.
This was not a failed firmware installation.

The owner then selected a 25% minimum and pressed physical STOP. A second fresh
preflight verified **Stopped (2)**, no active error and a native **24%** battery
reading. It stopped before fingerprints, authentication or file access. This
time the corrected helper retained the actual battery rejection and verified
final login level 0. Both results and their exact source and plan are preserved.

On November 5, the mower returned from charging at **84%** and reported
**Paused (5)** again. The preflight ended before image fingerprints,
authentication or file transfer and confirmed final login level 0. The host
now permits one new preflight after the owner confirms physical STOP, bound to
the archived result. All 11 host checks passed. The signed packages and native
code were reused in the physical trial below.

A reviewed one-shot fresh preflight requires at least **25%**, as subsequently
requested by the owner, and native Stopped with the physical STOP control.
Both recorded battery readings and the latest reading within 30 seconds of
staging must meet that limit. The trial verifies all 128 image fingerprints,
reads back the signed sources, installs once, verifies startup and the full
image, reads status and restores the exact owner-enabled baseline. The prepared
Pico recovery remains an explicit fallback for wireless failure.
The [access verification record](verification/native-collector-access-2026-11-04.json)
separates offline passes, the preflight results and unrun physical phases.

### Physical status read on November 5

After physical STOP the mower reported 83% battery. Bluetooth verified the
owner-enabled baseline and transferred both signed packages. All four files
closed after exact readback, for a total of 532,992 bytes. The diagnostic used
one stage and one restart with the mower assembled and Pico disconnected.

The startup log recorded the known automatic-configuration power cycle and a
stable minute afterward. The owner saw Paused, pressed STOP and entered the
PIN locally. The original post-boot check stopped on the local-operator flag.
An independent public read verified all 128 diagnostic fingerprints and found
local operator 1, Require PIN off, safety-PIN trust 0 and session login 0.

The [post-boot continuation](../firmware-research/finish_collector_read_trial.py)
rechecked the full image and retired the acknowledged stage using service
authentication. It used the recorded local-operator state only for this
completion and the separately claimed exact restore. The diagnostic stage and
restart occurred before the keypad entry. The host sent no PIN command.

One service session read 12 collector getters and the volume counters. Each
request succeeded and the session logged out.

| Item | Live value |
| --- | --- |
| Collector | Available and enabled |
| Channel count | 2 reported, maximum 10 |
| Generic channels 8 and 9 | Both idle, unused and non-internal |
| Internal signature checking and lock | Both enabled |
| Volume | 14,246,193 total bytes, 3,442,023 used bytes, 277 free blocks |

This qualifies status access on the exact owner-enabled image with the temporary
extension. The volume figures are a snapshot. Sampling, memory budget,
retention and unattended Wi-Fi upload need separate tests.

The restore used one stage and one restart, followed by the logged
automatic-configuration cycle and a stable minute. All 128 fingerprints matched
the owner-enabled baseline. The mower reported Stopped with no active error,
and the restore stage was retired. The restore checks saw local operator 0 and
safety-PIN trust 0 throughout. The four signed source files remain in the
filesystem. See the [live verification record](verification/native-collector-live-2026-11-05.json).

## Tools and repeatability

[read_collector_files.py](../firmware-research/read_collector_files.py) reuses
existing BLE framing and non-creating read-only filesystem operations. It
verifies version/serial before file access. Default mode audits offline.
Fixed config sets are:

- `lona`: the original timer config, maximum 16 KiB.
- `mower-position`: the two position configs, maximum 16 KiB each.
- `mower-details`: periodic/state configs, maximum 24 KiB each.

Optional log selection uses a fresh Channel4-only listing, maximum 64 entries,
and chooses the second-highest matching file number, maximum 32 KiB. This avoids
the newest file without proving immutability. Reads are at most 128 bytes and
must reach explicit EOF. Acquisition has a 75-second timeout; best-effort
handle/link cleanup can finish afterward. Failures stop the attempt.

[decode_collector_capture.py](../firmware-research/decode_collector_capture.py)
is offline only. It rechecks identity, metadata, paths, byte counts and hashes,
limits gzip expansion/CBOR structure, rejects duplicate keys/trailing data and
keeps sparse/raw readings. Its output filename includes the decoder source hash
so earlier inspections are preserved. It uses the existing `cbor2 6.1.4` package;
no dependency was installed. Neither tool imports data into the app yet.

From the repository root, offline checks are:

```powershell
.\firmware-research\tools\ble-venv\Scripts\python.exe -m unittest discover -s firmware-research -p 'test_*collector*.py' -v
.\firmware-research\tools\ble-venv\Scripts\python.exe firmware-research/read_collector_files.py --config-set mower-position
.\firmware-research\tools\ble-venv\Scripts\python.exe firmware-research/decode_collector_capture.py --capture <private-capture-directory> --serial <expected-serial>
.\firmware-research\tools\ble-venv\Scripts\python.exe firmware-research/prepare_collector_channel8.py
.\firmware-research\tools\ble-venv\Scripts\python.exe firmware-research/prepare_collector_channel8_native.py
```

Windows asyncio needs the normal desktop context for its internal loopback
socket, including fake-file tests. The existing BLE environment contains the
needed Bleak/CBOR packages. This is separate from the app/server environment.

## Channel 8 profile and rollback

The compiled `SetChannelCfg` and `ClearChannel` handlers each submitted all 12
records in settings group `0x292` to the modeled store. Clear set channel 8's
used flag to zero and left its new timing and base path in the saved record.
The routine also replaced the fixture's two reserved records. Those records
contained synthetic canaries. The later live snapshot keeps the real records
private.

The alternative uses native cache read/write at `0x08037FB0` and `0x08037FCC`
for exactly 84 bytes at group `0x292` offset `0x2A8`. In the fixture, applying
the profile changed only that range. Restoring the prior record recovered the
complete cache and validity bitmap byte for byte. An invalid prior byte
prevented the snapshot. The native startup loader at `0x080B6E08` loaded the
profile and the restored record without a save when all 12 records were valid.
The nine other runtime channel contexts matched in both cases.

The [fixed profile builder](../firmware-research/prepare_collector_channel8.py)
selects eight exact zero-argument getters from the verified position and state
configs. The 885-byte command file requests pose and accuracy, position trust,
orientation, slope, mower state and activity. Its record requests 12 cycles
at five-second intervals, one log file, manual start and retention of existing
logs. The native file check resolves `Configs/RoboMowerProbe.jbor` on volume 0,
with internal signature checking enabled. The modeled check accepted a present
nonempty file and rejected a missing or empty one.

These four checks execute the compiled handlers, cache logic, channel loader
and file path against synthetic state. They model scheduler, mutex, flush,
file operations and compiler memory helpers. See the
[channel 8 verification](verification/native-collector-channel8-2026-11-05.json).

The [version 2 builder](../firmware-research/prepare_collector_channel8_native.py)
puts `fileType` first and preserves the decoded 885-byte profile and the
84-byte settings record. The compiled type loader refused the first ordering
in the fixture. The full parser accepted version 2 using a modeled read-only
file. The compiled getter returned all eight exact zero-argument Main RPCs
and their expected response widths. The file handle closed and the allocated
link could be released and reused. The link pool has 11 static slots. Actual
parser timing and heap use still need a mower measurement.
The native counter reached Stopping on the twelfth completed cycle in the
fixture. A zero count uses the unlimited sentinel. The fixture leaves actual
sample timing, log flush and the return to Idle for the physical trial.

## Read-only settings snapshot trial

The owner-enabled baseline refuses `Settings.Get` and `Scheduler.GetHeapStats`
for service level 2. The temporary snapshot image preserves the earlier
collector status reads. Its only additional grants are 36 exact settings
requests and a zero-argument heap getter for an authenticated service link.
The settings requests cover 12 records in group `0x292`, in slices of 40,
40 and 4 bytes. The original wrapper returns 40 bytes. The reader checks the
zero padding on the short slices and stops at the first refused or invalid
slice. It requires two identical sweeps and stable collector flags, with
channel 8 unused, idle and non-internal.

Both signed packages passed the [offline checks](verification/native-collector-settings-snapshot-2026-11-05.json).
The physical trial installed the read-only image, read 72 successful slices,
and restored the owner-enabled baseline. All 128 firmware fingerprints matched
after each install, and both installer stages were retired. No settings or
acquisition commands were sent. The final native state was Stopped with no
active error. The physical screen was not independently checked after restore.

Channel 8 remained unused, idle and non-internal. All 12 cached records were
valid and matched across two sweeps. The native scheduler reported 83,968
total bytes and 744 free during the authenticated Bluetooth session. External
heap and actual link occupancy were not measured. The cached slot 8 record is
a candidate rollback preimage. Durability needs a separate restart check.
See the [live snapshot and parser record](verification/native-collector-settings-live-2026-11-05.json).

## Capacity diagnostic

The [capacity extension](../firmware-research/prepare_collector_capacity.py)
adds two zero-argument reads for an authenticated service link. `4512/9`
returns the original 12-byte scheduler reply. `5776/0` returns the original
29-byte external heap reply followed by version byte `1` and a little-endian
16-bit bitmap of the 11 occupied command-file links. The original Advanced
response is preserved. The service reply requires initialized heap and link
subsystems. The bitmap is a sample and reserves no slot.

The [trial host](../firmware-research/collector_capacity_trial.py) checks the
exact image and owned stage retirement before reading two resource samples,
collector status and volume capacity. It uses one signed diagnostic and one
exact restore. The mower must be stationary in the owner's confirmed safe space
with the Pico detached and at least 25% battery immediately before staging.
The [capacity record](verification/native-collector-capacity-2026-11-05.json)
identifies the signed pair, offline checks and live results.

Bluetooth verified the four signed source files. The first activation
preflight stopped before authentication or staging. A separate public read
showed an active local operator session, a public Bluetooth link and safety-PIN
trust off. The [reviewed continuation](../firmware-research/continue_collector_capacity_trial.py)
admits that local flag. It still requires a stopped, error-free mower, PIN
protection off, safety-PIN trust off, a fresh battery reading, the exact source
image and a service-authenticated link at staging.

The diagnostic and restore each used one acknowledged stage and one restart
command. Both boot sequences logged the known automatic-configuration power
cycle, then stayed connected through a minute of version checks. All 128
firmware blocks matched after each operation, and both stages were retired.
After restore the mower reported Stopped with no active error. Four signed
source files totaling 532,992 bytes remain in mower storage.

| Capacity | Live result |
| --- | --- |
| Scheduler heap | 83,968 total bytes, 744 free, 744 minimum ever free |
| External heap | 8,712,192 total bytes, 3,640,904 free, 22 free chunks |
| Command-file links | Slots 0–3 occupied, seven free |
| Volume 0 | 14,246,193 total bytes, 4,543,734 used, 197 free blocks |

Both resource samples matched during the stopped, authenticated Bluetooth
session. These counters describe available resources at that point. Native
parser timing and the recording's resource cost still need measurement.

## Channel 8 durability trial

The [guarded writer](../firmware-research/prepare_collector_record_cas.py)
compares all 12 records and their validity while holding the native settings
mutex. It uses the original writer's locked code to update the 84-byte record
in slot 8 and schedule the save. The fixture restored the complete cache and
validity bitmap using the mower's recorded preimage. A busy mutex, stale or
invalid record, or repeated operation refused the change.

The [trial image](../firmware-research/prepare_collector_record_trial.py)
admits two exact service requests to `4804/3`. They select the fixed apply
or rollback. The handler requires active power, Stopped state, zero active
error, no driver owner and an idle non-internal channel. The original Advanced
handler and the `Settings/` file ACL are preserved.

The [host](../firmware-research/collector_record_trial.py) verifies the
installed image and requires the owned command file to be absent. It checks
the cache, requests one change, checks the cache again, and allows the native
save timer to run. After one ordinary restart it reads all 12 records and
checks the idle channel configuration. The same sequence restores the prior
record. If the apply response is lost, rollback first identifies which of the
two exact states is present. The baseline firmware restore requires a durable
rollback receipt if apply may have changed the cache.

Both packages were signed. Native, recovery and simulated host checks passed.
The first physical apply stopped on an unexpected write reply. The host had
verified all 12 original records and retained the stop but discarded the raw
response code. An isolated run of the compiled initializer showed a 17,449-byte
cache extent. The original writer guard expected the 17,302-byte descriptor
sum and omitted 147 alignment bytes.

Recovery read all original bytes before an ordinary restart. After restart,
all 12 records differed only at offsets 1–3. The compiled loader ignores
these bytes, and the compiled saver copies them from its stack buffer. Two
matching live sweeps verified the original record fields and unused channel 8.
The [reviewed restore](../firmware-research/restore_collector_record_preflight.py)
then restored all 128 baseline firmware blocks and retired its installer stage.
See the [first physical verification](verification/native-collector-channel8-durability-2026-11-05.json).

The [corrected image](../firmware-research/prepare_collector_record_v2.py)
checks the compiled initializer's 17,449-byte extent. It checks validity for
every byte and compares all record fields under the same settings lock.
The writer preserves the three padding bytes in slot 8. The
[corrected host](../firmware-research/collector_record_v2_trial.py) verifies
unchanged padding within each cache operation, compares the remaining bytes
after restart, and records the exact write result and response size. The
native fixture reproduces the first guard's refusal with the initialized
layout and verifies the corrected apply and rollback on that layout.

The corrected image acknowledged the channel 8 write. All 12 cache records
matched immediately, including the preserved padding. After one ordinary
restart the host stopped on byte 83 of the new record. An independent read
verified all 12 records in two sweeps. Only the trailing byte differed from
the intended settings in slot 8, apart from the already identified padding
at offsets 1–3. The firmware reported the intended 12-cycle profile loaded
and idle, with autostart off.

The native loader also ignores byte 83. Its saver copies that byte from its
stack buffer for the ten ordinary channel records. The
[recovery-only image](../firmware-research/prepare_collector_record_recovery.py)
accepts only the owned rollback and preserves all four padding bytes. The
[recovery host](../firmware-research/collector_record_recovery_trial.py)
requires the exact active image and the acknowledged write and restart
observation. It verifies the original fields after an ordinary restart before
allowing the exact firmware restore.

The mower responded to a Bluetooth keep-awake request and reported Stopped
with 67% battery before the corrected trial. The recovery image and exact
baseline restore each matched all 128 firmware blocks after startup and
retired their own installer stages. Both signed-worker startups logged the
previously classified automatic-configuration power cycle, then passed 12
version checks.

The rollback was acknowledged once. All 12 original settings records matched
in the same boot, with all four padding bytes preserved. After one ordinary
restart, the 12 records still matched in every settings field, and channel 8
was unused and idle. The test ran without a PIN entry or Pico connection.
Eight signed source files totaling 1,065,984 bytes remain from the corrected
and recovery transfers. The original command-file path stayed absent during
the settings operations. See the
[apply and rollback verification](verification/native-collector-channel8-durability-2026-11-05.json).

## Next gates

The stock firmware requires Advanced access for `5612/1` (StartAcquisition)
and `5612/2` (StopAcquisition). The isolated native wrappers pass the
requested channel to scheduler event 0 or 9. They can return success even
when the scheduler rejects the post. Confirm a state change after Start,
and preserve an ambiguous attempt for read-only diagnosis. The native file
path check also accepts the probe path at public and service access levels.
The new route must verify the exact profile the collector consumes.
See the [offline route checks](../firmware-research/test_collector_acquisition_route.py).

## Finite recording test

The [recording image](../firmware-research/prepare_collector_recording.py)
adds a service-only Start and Stop for channel 8. Start checks the stopped
state, active power, lack of errors or a driver owner, and the exact runtime
profile. That profile uses one chain, a five-second interval, 12 cycles and
one log. Autostart and deletion of older logs are disabled. The other
collector channels retain their original command and file paths.

The file-type reader and command loader use the stock CBOR parser with its
native memory input mode for the one owned path. They consume the exact
885 bytes built into the signed image. The corresponding file in mower storage
serves the stock existence check. The host requires that path absent before
creating it, verifies every byte, and removes the owned file after the
collector is idle.

The installer changes sectors 5, 7 and 23. The 274,688-byte worker carries
two full sectors plus the occupied ranges of sector 23. It reconstructs
sector 23 in the first buffer after verifying sectors 5 and 7, then writes
and verifies the full last sector. Both workers passed the native load,
flash-model and exact-restore checks. The matching Pico recovery controller
passed its offline fault checks. See the
[recording verification](verification/native-collector-recording-2026-11-05.json).

The [host](../firmware-research/collector_recording_trial.py) requires
an observed Active-to-Idle transition and one closed log with 12 consecutive
samples of all eight reads. It preserves the compressed file privately,
records the raw sample intervals, and verifies settings rollback and firmware
restore separately. An ambiguous Start is never replayed.

The first run returned to Idle with no error and produced **11 complete
stopped-state samples**. Each contained all eight reads. The native sample
clock advanced by 5,015–5,016 ms per sample. The first active tick had zero
reads. The final count was 12 ticks and 88 successful reads.

The first host expected the vendor multi-channel filename. The actual
single-chain filename includes the configured base path. A read-only
follow-up copied the 394-byte file after rollback and baseline restore.
Its rows have `st`, `ms` and `rsp`. The channel's native sequence counter
ID was zero, so the writer omitted `sc`. The [single-chain verifier](../firmware-research/collector_single_chain_log.py)
checks every response and the raw clock without assigning a sequence number.
Both the settings rollback and the exact firmware restore passed.

The [revised test](../firmware-research/collector_twelve_sample_trial.py)
requests 13 native ticks for 12 saved samples. It uses a separate
`Configs/RoboMowerProbe12` base path so the first log stays available.
The host checks the single-chain filename and requires all 12 samples to
report Stopped with all eight responses.

The revised run reached Idle without error at 13 native ticks and 96
successful reads. Its 417-byte compressed file had all 12 complete samples
with 5,015–5,017 ms between samples and a 55,174 ms span. The host removed the
owned profile file, verified all 12 original settings records after restart,
then restored and verified all 128 baseline firmware blocks. A separate
Bluetooth read matched the saved log byte for byte after firmware restore.
Both recordings remained listed. Neither trial required a PIN entry or
Pico connection. [Physical verification](verification/native-collector-recording-2026-11-05.json)

## Continuous recording and Wi-Fi

The stock `FlushAcquisition` path for an active channel can swap a nonempty
buffer with a free alternate buffer and queue a file-write event without
changing collector state. The isolated fixture also covered an empty buffer,
a busy alternate, an idle channel and a refused mutex. The file-write helper
calls close once but can report success when close fails. Use a stable listing
and a complete gzip readback as the saved-file gate.
[Native flush checks](../firmware-research/test_collector_flush_boundary.py)

The November 5 [two-file trial](../firmware-research/collector_split_trial.py)
used one Start and one active flush on channel 8. The first file closed while
recording continued. The PC logged out and fully disconnected Bluetooth for
30.014 seconds, then reconnected while the collector was still Active. The
native response counters, with margins for closing and reopening the link,
prove at least five complete samples were taken during that interval.

The first file contains five samples and the second contains 19. Each sample
has all eight requested native responses and reports Stopped. The recorder
returned to Idle after 25 ticks and 192 successful reads. The interval across
the file boundary was 5,015 ms, within the measured 5,014–5,020 ms cadence.
Scheduler heap free stayed at 744 bytes and storage reported seven free blocks
before, during and after the run. These snapshots cover the short stationary
test. Sustained retention, wear and sensor quality during mowing need separate
measurements.

All 12 original collector settings records matched after restart. All 128
firmware blocks matched the pre-test image and the staged installer was
retired. A separate Bluetooth read matched both files byte for byte after
the restore. The two earlier files were still listed.
[Two-file verification](verification/native-collector-split-2026-11-05.json)

The first segment passed a one-file Wi-Fi transfer after the firmware restore.
The test used an owner-initiated update connection and a native service login,
and verified a durable copy on the PC. Unattended delivery needs a separate
data connection, reconnect handling and resending after a lost acknowledgement.
Both Main and Wi-Fi/BLE metadata assign their listed sockets to vendor roles.
[Transport evidence](440IQ_TELEMETRY_TRANSPORT.md#saved-log-over-a-native-wi-fi-login)

## Review a saved Wi-Fi log in the app

The PC importer validates the archived transfer receipt, the mower identity
and Main version, the file length and SHA-256, and the native sample count.
Run it with the existing collector tools environment and the expected mower
serial. Omit `--save-to-app` to check the file before saving.

```powershell
.\firmware-research\tools\ble-venv\Scripts\python.exe -B firmware-research/import_saved_collector_log.py --capture '<verified Wi-Fi capture folder>' --serial '<mower serial>' --save-to-app
```

**Terrain & incidents** and **Cutting coverage** show the saved roll, pitch,
reported slope, and native clock intervals for the account-selected mower.
Importing the same file twice keeps a single archive entry. The PC import date
and native ticks use separate clocks. The source file and its receipts remain
in the private capture folder.

The owner's verified Wi-Fi file reopened from the PC database with all five
samples and a 20,063 ms native clock span. The 19-sample second segment also
decoded locally. The PC viewer uses the first segment's archived Wi-Fi copy.
The browser check displayed it at desktop and phone widths, including with
the EPOS map unavailable.
EPOS placement, calibrated slopes, blade coverage and sustained Wi-Fi upload
remain separate qualifications.
[Offline archive and viewer verification](verification/saved-collector-app-2026-11-10.json)
