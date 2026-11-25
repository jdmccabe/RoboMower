# Onboard observation protocol v1

## Read-only connection diagnosis, November22

The prepared `1b130be7` owner image adds one fixed diagnostic handle to
FileSystem.Read (`4826/4`): `0x4c474e38`, followed by a little-endian requested
length of64. It accepts no address, offset, command or write operation. The
installed `1ba82722` image does not contain this extension; no diagnostic result
from it may be claimed before the exact new image is independently verified.

The reply is a u32 byte count64 followed by16 u32 fields:

| Index | Field |
|---:|---|
| 0..1 | Magic `0x314e4d52` (`RMN1`), version1 |
| 2 | Native backend1 state |
| 3..4 | Native socket1 and socket4 state |
| 5..7 | Power mode, native network-ready value, automatic-FOTA value |
| 8..9 | Socket1 available value and existing TLS flag |
| 10..11 | Our lease count and other lease count; identifiers are not exposed |
| 12 | Socket1 host/port matches the already configured PC target |
| 13 | Callback:0 native,1 our connection helper,2 other,3 context missing |
| 14 | Idle/open prerequisite blocker mask |
| 15 | Existing external-availability value |

Blocker bits0..9 mean foreign lease, our lease, backend not idle, socket1 not
idle, socket4 not idle, power not active, native network not ready, auto-FOTA
enabled, socket1 unavailable, and TLS on/unknown. The mask explains the existing
helper's open prerequisites; it does not authorize clearing a flag or lease.
TLS/external flags use `0xffffffff` for a missing context. Values are sequential
reads, not an atomic sensor snapshot. In particular, an owned active socket
normally blocks opening a second connection.

The558-byte extension changes only the read dispatch pointer, an erased annex
and the image checksum/footer. Other reads delegate to the existing installed
log handler; writes, recorded telemetry, keys and connection code remain byte
exact. It changes no network, encryption, authentication, timer or lease state.
The PC reader verifies identity and all128 image blocks before its one fixed
read. It sends no PIN, ACK, restart, settings or motion command. New installation
still uses a normal owner PIN in a local one-use form and the existing signed
update gates; this diagnostic does not bypass vendor permissions.

### Firmware-hash storage deadline

The first diagnostic form attempt stopped at its first `5826/1` firmware hash,
before using the PIN or opening/writing a package. Its12-second request budget
was too short. A changed public read used the existing60-second storage budget
and completed all128 hashes without retries: two replies took24.137 and30.151
seconds. The current owner host therefore classifies only its128 already
allowed fingerprint requests as storage reads for deadline selection. Ordinary
status requests retain12 seconds. No wire request, authorization or firmware
byte changes. The older failed receipt and host sources are preserved; the
firmware/worker/signature evidence is reused only for identical bytes.

### Normal owner login uses the same paced transport

The private PIN request previously bypassed the common BLE fragment pacing.
The corrected host sends that ordinary `4664/4` request through the same
discovered characteristic flow control:17-byte fragments, ATT responses where
supported, otherwise5ms between fragments. It retains the fresh attempt counter,
one-use arm, transaction matching and redaction, and discards the PIN on every
exit. An uncertain reply stops the attempt without replay. This changes PC
transport only; it changes no mower authentication or firmware bytes.

Four fixture cases cover the original fragment-drop failure, both characteristic
write modes, rejection and uncertain-reply cleanup. A live normal owner login
then verified Operator access and public logout. That attempt stopped before
file open/write because native storage reported only three erased free blocks.
The existing four-block and25% battery install guards remain in force. Logical
free bytes alone do not establish flash allocation headroom. Cleanup must first
match exact obsolete owner package files to verified local signed backups;
maps, settings, pending saved logs and current recovery files are excluded.

The fixed cleanup is `firmware-research/owner_logging_storage_cleanup.py`.
Default execution verifies only the local archives and public-API contract.
`--prepare` seals its exact sources/archive; `--check --run <new-private-run>`
verifies the live owner, all128 current-image hashes and every selected file
without deleting anything. `--apply --run <new-private-run>` repeats those
checks, requires a fresh25%+/stationary/public state before each deletion,
durably claims each exact name once, and verifies absence with a known listing
handle. Any existing removal claim blocks replay. No shared Service login,
manual GC, format, settings write or log deletion is part of this tool. Its
eight selected obsolete pairs occupy2,157,312 bytes. The November23 live cleanup
passed every size/hash, acknowledgement and absence check; erased free blocks
rose from2 to4. Recheck headroom before a later upload.

The November23 correction allows the native PIN preference to be on or off for
this file-only cleanup. It sends no security setter, authenticates nobody and
cannot restart/install firmware. The firmware installer's PIN-off gate remains
unchanged. Ten offline cases include the framed stat/hash/delete/absence path,
bad hashes, low battery, unarmed/repeated deletes, uncertain replies and proof
that PIN-on is permitted only for cleanup while installation still refuses it.

## Current native-file delivery path, November 21

This is the selected implementation path for the existing channel8 collector.
It adds **no encryption** to mower memory, firmware, files or transport. The
native gzip file remains byte-for-byte readable in the packet. A unique
owner-provisioned 32-byte authentication key authenticates the file envelope and durable
acknowledgement with HMAC-SHA256; this authenticates bytes without encrypting
them. It never uses a shared/extracted vendor credential. The optional extra
TLS/PSK client experiment was discarded before installation. The older RMLG
certificate/TLS design below remains historical/separate from this path.

All integers are little-endian. `RMCF` v1 has a 116-byte header, the unchanged
gzip file (1..32768 bytes), then a 32-byte HMAC over header plus file:

| Offset | Bytes | Field |
|---|---:|---|
| 0 | 4 | `RMCF` |
| 4 | 1 each | Version1; flags0 |
| 6 | 2 | Header length116 |
| 8 | 16 | Provisioned device identifier |
| 24 | 4 each | Account-verified serial; fixed channel8 |
| 32 | 8 | Native file number |
| 40 | 32 | Exact collector configuration SHA256 |
| 72 | 32 | Gzip SHA256 |
| 104 | 4 each | Gzip length; reserved0; CRC32 of header bytes0..111 |

The maximum packet is 32916 bytes. The 140-byte `RMCA` acknowledgement contains
an authenticated 108-byte header: magic, version1, flags0, total length140,
device, serial, channel, file number, gzip SHA256, full packet SHA256 and header
CRC32, followed by a 32-byte HMAC. An ACK matches one exact pending packet.
The sender advances its volatile cursor only after verifying that ACK. Repeated
ACKs cannot retire a different file. Restarting loses this cursor and safely
resends retained files; no original log is removed by this protocol.

### Main112.3 native connection and file access

The selected hardware path uses the existing outbound native TCP connection,
not the separate HTTP receiver harness. The installed connection owner targets
the PC on port59747 and attempts a connection every12 collector cycles while
its existing readiness/resource guards pass. The protocol adds no cipher or
TLS layer and never authenticates with a shared vendor Service credential.

The PC negotiates native link protocol1, reads Main version and serial, confirms
public login, then compares all128 16KiB firmware fingerprints with its exact
commissioned owner image before requesting custom data. Wrong firmware or
identity closes the connection before any collector selector. Only fixed public
identity/hash requests and the two owner-defined data selectors are available:

The TCP connection has **two separate link roles**. The PC opens Main explicitly
with control opcode`0x14`, a fresh nonzero low31-bit link ID, node type40 and
`Main\0`; opcode`0x15` echoes that ID. Main protocol selection uses`08 01` and
requires`09 01 01`. A mower-announced PC endpoint (`00` plus its link ID) is
accepted with`01 01` plus that ID. Its own protocol selection is answered on
that endpoint; Main RPCs remain on the separately opened Main ID. Leaving this
endpoint unaccepted coincided with Connecting and a later close. Acceptance
alone is insufficient: a later live header capture showed a separate `4098/0`
server-side BackendRegistration request on that endpoint. This PC does not
implement that vendor authentication service. Returning result1 caused a live
close after11 public requests. The selected data-only client instead leaves one
well-formed `4098/0`,4-byte request unanswered and closes its socket within25s.
It sends no challenge, credential or authentication success and changes no login
level. Other unsupported requests still fail; repeated deferred requests close
the session. All Main identity/image/data checks remain enforced. A complete
live image read took5.84s. The app then imported and acknowledged one actual
12-sample saved log automatically. This is not a confirmed vendor defect.

Control requests can arrive **during RPCs**, including the firmware hash sweep.
For an owned link, answer maximum-packet request`1c`+ID with`1d`+ID+u32`2048`.
The common reader services these bounded controls before matching the exact
RPC channel, transaction, operation and length. It does not accept a foreign
RPC reply as completion. Close opcode`02`+ID requires response`03 01`+ID;
the success field is1. These corrections apply to both the provisioning helper
and the automatic log receiver. The receiver now delivers at most one saved file
per short connection. The owner context retains its authenticated cursor for the
next callback; an ordinary application restart may resend retained files safely.
Continuous field logging, outage recovery and delivery latency remain unqualified.
One actual saved-file import and PC-service persistence passed. Repeated native
callbacks have not yet been established; a reachable mower Wi-Fi radio alone
does not prove that the outbound native session is being scheduled.

`collector_listener.py` retains the sealed image/plan contract. The companion
loads its evolving receive loop from `collector_runtime.py`, preserving firmware
release/source verification when only PC session handling changes.

Provisioning can use public BLE FileSystem calls independently of that backend.
The fixed-file completion helper discovers characteristic write properties;
when only write-without-response is available, it paces each17-byte fragment by
5ms and sends240-byte file-write chunks. Reads retain the native1000-byte limit.
Storage requests have a60-second deadline, including transmission. Identity,
all128 current-image hashes and fresh stationary/battery gates precede file
access. A retained prefix needs current Stat, full native SHA256 and matching
second Stat before append. All four signed files must match through EOF with
known handles closed. No ambiguous request is replayed, and no package is staged
or activated by file completion. These are owner file operations, not an
authentication bypass; native metadata declares public/Operator permission.

| Operation | Exact request | Reply |
|---|---|---|
| FileSystem.Read `4826/4` | Two little-endian u32: virtual handle`0x4c474338`, `offset \| (maximum << 16)`; maximum1..240 | u32 payload length, eight u32 status values, echoed u32 offset, then up to240 packet bytes |
| FileSystem.Write `4826/5` | Handle`0x4c474338`, u32 length140, exact140-byte `RMCA` | u32 written length140 only after authenticating the ACK; follow with Read to confirm the acknowledged cursor |

Status fields are phase, error, native file number, gzip bytes, loaded bytes,
last acknowledged number, packet bytes, and whether an ACK has been accepted.
Phases1..5 mean select, load, ready, empty and failed. Only ready supplies data.
Other handles and requests delegate to the existing file handlers unchanged.
The virtual handle needs no Open/Close and exposes only this owner's saved log
envelopes and authenticated cursor. It cannot write files, settings or firmware.
It exists only in this owner-installed adapter; it is not a stock vendor handle.
The selected FileSystem methods explicitly permit public/Operator access in
the retained metadata. All real Settings handlers and permissions remain intact.

The earlier Settings portal is superseded: its first request also exceeded
Settings.Get's fixed12-byte native input contract, and both Settings methods
are Advanced-only. Those private candidates are retained but must not be installed.

The adapter reads only positive-numbered files under
`GenericDataCollector/Channel8/Configs/RoboMowerTelemetry1_*.cbor.gzip`, after
matching the exact active channel8 profile. Each native read is at most512
bytes, uses read-only open flags, and closes its owned handle. A failed close
must resolve before another handle opens. It conservatively holds back the
newest native number by one rotation; ongoing recording makes that file eligible
when the next number appears. Native rotation/durability still need field checks.

One approximately33KiB context and one never-started native timer descriptor
hold state until ordinary application restart. The existing RPC task performs
bounded work; no new periodic task, firmware writer, settings change or motion
operation is part of data delivery. Original logs remain under native retention.

Private provisioning occupies64 plaintext bytes at`0x081f0400`: magic`RMD1`,
version1, serial, device16, authentication key32, and CRC32 of the first60 bytes.
Compiled code occupies`0x081f0800..0x081fe000`. SDK record addresses are
`0x08024eb0` and`0x08024ebc`; their function-pointer fields are **four bytes
later**, at`0x08024eb4` and`0x08024ec0`. The candidate changes only those pointer
fields, the new annex/provisioning bytes and native footer length/checksums.
Its fixed flash worker and exact restore cover sectors5 and23.

On the PC, explicit commissioning binds the saved protected profile, private
image digest and mower IPv4 address. App startup then launches one bounded
inbound connection at a time. Each received file commits to the shared inbox
before the PC sends its ACK. A lost receipt is resolved by duplicate-safe import
on a later connection. Stopping/restarting the PC listener preserves the inbox.
This PC's matching owner plan is saved; its listener has not been started during
this preparation, and no new image has been installed yet.

The PC verifies the tag, provisioned serial/profile, digest and bounded gzip/CBOR
before importing. Original gzip, normalized readings and boot/cycle identities
commit in **one FULL-synchronous SQLite transaction before any ACK**. Conflicting
source identities or exhausted quotas roll back the whole file and produce no
ACK. Duplicate delivery preserves the first import date and creates no new
samples. The default inbox limits are 10000 files, 1000000 identified samples
and 256MiB of stored raw/decoded data. It does not silently delete history to
make space. The native collector's separate 64-file retention still needs live
duration/size and cleanup qualification.

The data-only PC endpoint is `POST /upload/native-v1`, content type
`application/vnd.robomower.collector-v1`. Its explicit `native-file` profile
adds no TLS and cannot enable the old `/upload/v1` route in cleartext. Settings,
motion, PIN and firmware endpoints are absent. New profiles are exclusive and
use the PC's existing Windows credential protection. Nothing is provisioned to
the mower by starting the receiver.

History's **Onboard Wi-Fi runs** view reads the same inbox without a second
database import. It joins only recorded native boot/cycle identities, breaks
lines for gaps, keeps PC receipt dates separate from source ticks and retains
missing/untrusted sensor readings. No absolute time, terrain registration or
cutting credit is inferred. The fixed decoder needs no vendor metadata file.

Current result: PC and compiled-ARM interoperability are offline-only. Native
filesystem/RPC binding, unattended delivery, field mowing, outages and all five
complete acceptance criteria remain unqualified.

### Normal owner installation and exact restore

The fixed installer is [native_delivery_install.py](../firmware-research/native_delivery_install.py).
It defaults to an offline contract check; hardware requires an explicit preflight
or execution option. [native_delivery_bundle.py](../firmware-research/native_delivery_bundle.py)
binds the exact image, two-sector payloads, receiver profile, source hashes and
offline recovery result before reusing the already installed owner signing key.
There is no new key, cipher or permission change in this installation route.

1. Acquire the app's native-operation lease. Verify Main version, serial, all128
   firmware fingerprints, battery at least25%, Stopped2 or qualified Paused5,
   no driver/error, Active power, idle FOTA and Require PIN off. A public preflight
   stops here without a login or file request.
2. A one-use masked loopback form sends the PIN through stdin for one normal
   `Authentication.EnterPinCode` (`4664/4`) owner login. Require Operator1.
   No PIN is written to a command line, file or saved transport report.
3. Use the ordinary FileSystem API to check volume0 availability, capacity and
   payload limit. Require all four exact reserved `cxu-16hex.bin/.sig` paths absent.
   Create each once, write fixed bytes, close, read every byte through EOF and
   close again. Both the update and restore must be verified before staging.
   Restore mode reads the retained pair without creating or writing files.
4. Refresh all128 firmware fingerprints and native readiness. Require the actual
   FOTA transport Disconnected0 before staging or activation. A file copy may
   observe Connecting1/Connected2 while FOTA remains idle; it never controls
   that connection or weakens the programming gate.
5. Send `Firmware.ExtractInstallerFile` (`4842/1`) once with the exact filename
   padded to196 ASCII bytes. The installed owner namespace still requires the
   real RSA2048/SHA256 signature. No unsigned extraction is offered.
6. After an acknowledged stage and another fresh readiness snapshot, send one
   ordinary Operator `SystemPower.PowerCycle` (`5130/8`), raw uint8 value3.
   Persist an exclusive operation claim before each side effect. Never replay
   a timed-out open, write, close, stage or restart.
7. Reconnect once, verify all128 target fingerprints and a stable minute, then
   request `Firmware.InvalidateInstaller` (`4842/2`) once for that owned stage.
   Its acknowledgement alone is not independent SPI-header erase proof, and
   periodic version reads cannot exclude a brief extra reboot. Screen/startup
   review and the five field criteria remain separate acceptance gates.

On failure, preserve partial files, claims and the original result. Close only
known handles; do not guess handles, delete existing files or silently rerun
the installer. An uncertain restart requires a separate read-only observation.
The exact baseline restore is prepared before the first update, but is not
automatically activated after an uncertain outcome.

The first normal-owner BLE upload stopped after136000 acknowledged bytes, before
staging or restarting; file close and logout passed. An independent public stat,
whole-file SHA256 and second stat matched that exact local prefix. Its final
readiness check saw Connecting and stopped; the original failed result is retained.
[native_delivery_wifi_upload.py](../firmware-research/native_delivery_wifi_upload.py)
uses the ordinary public FileSystem API to complete only these four signed
files over the existing owner-device TCP callback. Each new connection verifies
the complete current image and stationary state, then compares the current
prefix size/hash twice against the immutable local package before appending.
Append is write-mode0/create0; the retained file is never truncated. Remaining
paths must be absent before creation. Every complete file is read back through
EOF and closed. No PIN, vendor credential, staging, restart, map or setting
operation is offered. Unknown handles are never guessed after a lost close.

## Earlier RMLG record protocol

November 4, 2026. Pre-release component format; **no deployed mower client**.
Integers are little-endian. CRC is zlib/IEEE CRC-32. HMAC is SHA-256 with a unique
32-byte device key; it is unrelated to the mower PIN, cloud application secret
or firmware-signing key. Public test keys are synthetic and must not be used
for a device. The [implementation status](440IQ_ONBOARD_LOGGING.md) defines the
remaining native integration and qualification.

Schema ID is SHA-256 of the exact ASCII concatenation:

```text
RMLG1|raw-le96|<QQ16siiii8hiiHHIBBBBIII|frame-independent-of-map-revision|counters-uncertain-bit0|no-cutting-credit
```

Current digest: `4e8b99cc8225a2262dbe375aeb85936a2e525e56d111f5fce793f5ce61d8a7d9`.
Any semantic/layout change requires a reviewed version/schema change.

## Raw record: 96 bytes

| Offset | Field | Encoding |
| --- | --- | --- |
| 0 | Sequence within boot/session | u64 |
| 8 | Monotonic acquisition time, ms | u64 |
| 16 | Coordinate-frame ID | 16 bytes; all-zero unknown |
| 32, 36, 40 | Native mower-reference local x/y/z, mm | i32 each; not a cutting-disc-centre claim |
| 44 | Reported position accuracy, mm | i32; preserve native invalid/sentinel values |
| 48, 50 | Heading and reported heading accuracy, 0.1 degree | i16 each |
| 52, 54, 56, 58 | Roll/pitch/yaw/slope, 0.1 degree | i16 each; mounting/terrain calibration unqualified |
| 60, 62 | Right/left reported wheel speed, mm/s | i16 each |
| 64, 68 | Right/left rotation counters | i32 each; retain raw native units |
| 72 | Measured blade RPM | u16; zero stays zero |
| 74 | Sequential acquisition span, ms | u16; not an atomic snapshot claim |
| 76 | Raw source flags | u32, upper 16 bits reserved zero; lower-bit acquisition validity mapping still to be bound |
| 80, 81, 82 | Raw blade state / mower state / activity | u8 each |
| 83 | Reserved | u8 zero |
| 84 | Raw IMU clock | u32; wrap/synchronization semantics not qualified |
| 88 | Reserved | u32 zero |
| 92 | CRC of bytes 0–91 | u32 |

Flags zero and measurement zero are not proof of a valid sample. Firmware must
populate and qualify its validity mapping before consumers can interpret it.
The current receiver archives raw bytes and assigns no map/cutting credit.
Frame IDs must identify a verified origin/transform independent of area edits.
For Main 112.3 local east/north millimetres, take the first 16 bytes of
`SHA256(b'RMLF1\x00east-north-mm\x00' + LE_i32(latitude_e7) + LE_i32(longitude_e7))`.
Use the signed native origin in 0.1 microdegrees. Leave the ID zero when the
origin is unavailable. A change to the origin changes the ID. A change to a
polygon alone leaves it intact. This rule uses the existing 16-byte frame field.
Deriving a cutting footprint also requires the qualified cutter offset,
orientation and time alignment; a mower-reference trace alone is insufficient.

## Upload

The eventual client makes an outbound HTTPS POST to a separately provisioned PC
receiver, path `/upload/v1`, media type
`application/vnd.robomower.onboard-v1`. No redirects, command requests, arbitrary
paths or chunked bodies are needed. Exact Content-Length is required. Maximum
body is **12,432 bytes**: 112-byte header + 128 records + 32-byte HMAC. Smaller
nonempty batches are valid. Loopback-only HTTP exists for tests.

The native client must authenticate/pin the intended PC. The server requires TLS
before binding a private LAN address; this does not prove native TLS/pinning
interoperability. Four workers and three-second socket/handshake timeouts bound
the PC endpoint. No service is currently enabled by the companion app.

| Offset | Upload header | Encoding |
| --- | --- | --- |
| 0 | Magic | ASCII `RMLG` |
| 4, 5, 6 | Version / flags / header size | u8 1 / u8 / u16 112 |
| 8, 24 | Device ID / boot-session ID | 16 bytes each, nonzero |
| 40 | Schema ID | 32 bytes |
| 72, 80, 88 | First sequence / producer next sequence / total lost | u64 each |
| 96, 98 | Record count / record size | u16 1–128 / u16 96 |
| 100, 104 | Body byte count / reserved | u32 count×96 / u32 zero |
| 108 | Header CRC | u32, bytes 0–107 |

Records follow immediately, then HMAC-SHA256 of header+records. Header flag bit
0 is **COUNTERS_UNCERTAIN**; all other bits must be zero. It marks reboot recovery
without a valid closing seal. In that case next-sequence and lost-total are
lower bounds, not complete producer totals. Do not turn an unknown loss count
into a claimed loss of zero. Even a clean segment reports counters at its seal,
not a promise that the boot/session has ended.

The authenticated record sequences must be contiguous, starting at first.
Acquisition times must not move backward within the session. First+count must
not exceed reported next sequence; total lost must not exceed it. Different
boots must use different session IDs, even when the monotonic clock restarts.
Session-ID generation/provisioning is a native integration requirement.

The device-to-selected-mower association belongs to the trusted PC profile,
not a mower ID supplied over the wire. Authentication failure, conflicts,
storage failure or a full quota return **no success ACK**. No automatic deletion
of accepted history is implemented. The initial library quota is 1,000,000
records across its dedicated database; it is configurable by the caller.

## Commit and acknowledgement

SQLite validates source identity/bytes/chronology in a transaction with
`synchronous=FULL`. Only after its commit exits successfully does it generate a
200 response containing the 160-byte authenticated ACK. Exact duplicates
receive another valid ACK without inserting records. Reusing a sequence with
different bytes rejects the whole transaction. Late batches can fill earlier
gaps, but cannot contradict neighboring acquisition clocks.

| Offset | ACK | Encoding |
| --- | --- | --- |
| 0 | Magic | ASCII `RMAK` |
| 4, 5, 6 | Version / echoed flags / header size | u8 1 / u8 / u16 128 |
| 8, 24, 40 | Device / session / schema | 16 / 16 / 32 bytes |
| 72 | Accepted exclusive sequence end | u64 first+count |
| 80 | Echoed lost-total | u64 |
| 88 | SHA-256 of the complete upload, including its HMAC | 32 bytes |
| 120 | Reserved | u32 zero |
| 124 | ACK CRC | u32, bytes 0–123 |
| 128 | HMAC-SHA256 of ACK bytes 0–127 | 32 bytes |

The client verifies length, HMAC, CRC and every echoed field against the exact
pending packet before retiring records. A response from another boot or an old
packet cannot acknowledge newer data. On a lost response, retain and resend.
The [C sender](../firmware-research/onboard_logger/upload.c) precomputes the
expected authenticated ACK from the exact encoded request. It compares all 160
reply bytes and returns the accepted exclusive sequence end on a match. A
pending request retains the original bytes. The caller owns durable source
retirement and clears the pending request after that commit. The native TLS
and file-system bindings still need qualification.

Store counters are fixed-width 16-digit hexadecimal text, avoiding SQLite signed
integer limits and JavaScript precision loss. Export keeps raw 96-byte records,
boot-relative acquisition clocks, first UTC receipt time and conservative
session-counter uncertainty. Leading/internal gaps between received sequences
are reported separately from producer loss; attribution is not inferred.
Summaries cap displayed gaps at 200 while retaining the complete gap count.
The companion reports frame matches only when its saved registration verifies
both the selected mower and the current EPOS export. After a map edit, a new
registration at the same origin restores those matches without altering the
history. Frame agreement alone confers no pose, terrain or cutting credit.

## Persistent source segment

A segment contains a 96-byte header, at most 256 raw records, and an optional
verified 48-byte closing seal. Maximum file size is **24,720 bytes**. A C
scanner processes one record at a time; no full-segment RAM allocation is
required. These are byte-format/scanner functions, not a native durable writer.

| Offset | Segment header | Encoding |
| --- | --- | --- |
| 0, 4, 5, 6 | Magic / version / flags / size | `RMSJ` / u8 1 / u8 0 / u16 96 |
| 8, 24, 40 | Device / session / schema | 16 / 16 / 32 bytes |
| 72, 74 | Record size / reserved | u16 96 / u16 zero |
| 76 | Segment number within session | u32 |
| 80 | First sequence | u64 |
| 88 | Maximum reserved records | u32 1–256 |
| 92 | Header CRC | u32, bytes 0–91 |

| Offset | Closing seal | Encoding |
| --- | --- | --- |
| 0, 4, 5, 6 | Magic / version / flags / size | `RMSF` / u8 1 / u8 0 / u16 48 |
| 8, 12 | Record count / reserved | u32 / u32 zero |
| 16, 24, 32 | Next sequence / total lost / last acquisition ms | u64 each |
| 40 | CRC of complete header+records | u32 |
| 44 | Seal CRC | u32, seal bytes 0–43 |

Header corruption prevents trustworthy attribution and rejects the segment.
Recovery stops at the first partial, corrupt, out-of-order or backward-clock
record. It never scans past corruption to recover a seemingly good later row.
A missing/torn/invalid seal preserves the complete prefix with authenticated
COUNTERS_UNCERTAIN. Preserve/quarantine the original file; never append to it.
Begin a fresh segment, and a fresh session after boot. Maximum sequence is an
exclusive-end sentinel and cannot itself identify a new record.

The storage driver must reserve capacity, append with bounded writes and obtain
an actual durable commit before releasing RAM records. Header/record CRCs alone
do not prove flush completion. Persistent file deletion requires acknowledged
acceptance of every valid record, not only the first upload batch. Losing a
local retirement checkpoint must cause resend after reboot. None of these
native storage lifecycle bindings has been qualified on the mower yet.

## Native collector experiment, November 19

This is a separate existing-firmware CBOR path. It is not the portable RMLG1,
CRC/HMAC record and upload protocol described above. Four real stationary
samples have been copied; autonomous native Wi-Fi delivery remains unqualified.

The `27ceaa` Main image uses non-internal channel 8 and the ordinary file
`Configs/RoboMowerTelemetry1.jbor`. Its 84-byte settings record is group `0x292`,
offset `0x2A8`: enabled, autostart, five-second interval, unlimited cycles and
a proposed 64-file oldest-first bound. Only this record is changed by a native
mutex-protected compare-and-swap against all 12 recorded preimages. Padding
bytes 1–3 and 83 are ignored for field comparison and preserved during writes.
The file is created only after an absence check and verified before enabling
the record. Disable/rollback requires an idle channel and the owned record;
restore the record before removing its controller firmware.

The fixed control overload is Main `Settings.Set` (`4804/3`) with exactly two
little-endian u32 values: ASCII bytes `LGC8` interpreted little-endian, then
one selector. This shortened private shape applies only to the matching custom
image, not to the stock settings setter.

| Selector | Meaning and boundary |
| --- | --- |
| 1 | Service-only fixed record apply; Active, Stopped/Paused, no error/driver owner, unused non-internal idle channel |
| 2 | Service-only exact record rollback; same stationary gates and idle owned channel |
| 3 | Bounded maintenance receipt, admitted only for the exact running channel-8 profile in native state 6/7; no settings or networking operation |

Selector 3 returns four little-endian u32 values: native application-restart
counter 40, its raw reset time, collector cycle, then flags. Flags 0/1 mean
flush requested/API accepted, bits 8–15 retain native request login level,
and bits 16–23 retain collector state. A flush acknowledgement does not prove
persistence. Require a stable listing, complete gzip/CBOR consumption and exact
closed-file bytes. The current cycle reference is wrong (`0xBF0`); the native
total is `0xE30`. All four captured cycle values were zero, so periodic-flush
and continuity claims are refused pending correction.

The profile includes coordinate/accuracy, origin, readiness/reliability/trust,
orientation/slope/sensor health, signed speed, measured blade RPM and running
state, mower state/error and the receipt. Preserve native `st`/`ms` and the
receipt raw; absolute time and terrain/cutting interpretation are unqualified.
The actual collector request login level was Advanced (3). This observation
supports a separately bounded native-network experiment, not a claim that a
TCP listener, reconnect loop or unattended delivery already works.

The bounded raw socket experiment uses native `Network.ConnectToHost` (5092/1)
with little-endian socket u32, port u16 and a 100-byte zero-padded ASCII host.
Socket 1 reaches the PC without writing `Backend.SetHost`. A PC-initiated
`LinkManager.Connect` selects Main/type 40 and protocol 1 before checking the
exact version, serial and Service challenge. Only read-only file operations
4826/2,3,4 run on this research link. One 325-byte reference copy matched its
independent hash and durable PC readback. Its lifetime/cleanup is unqualified:
the public-only trace closed after 1.525 seconds with a native disconnect log.
Do not deploy a loop around this raw call or count it as autonomous delivery.
The native challenge authenticates the PC to the mower; this path is neither
TLS-encrypted nor mutually device-authenticated. It does not satisfy or replace
the RMLG receiver's TLS/HMAC requirements above.

### Current owner-authorization boundary, November 21

The raw Service-key experiments above are historical. Shared/extracted vendor
credentials are no longer used. A public-only read on the corrected `96456a`
image verified the LAN link, device identity, login state, attempt counters and
closure; it copied no file and establishes no authenticated delivery.

The installed custom verifier already trusts this mower owner's unique signing
key for the reserved owner-package names. Offline checks on that exact image
preserve real signature validation and reject a changed signature before
staging I/O. This is an owner-installed trust root from the prior physical SWD
bootstrap, not a way to install code on another or stock mower.

Future management must use that key and ordinary owner authorization. Signed
staging is separate from activation: the documented restart/apply operations
still require authorized access, or an ordinary owner power cycle. A live
owner-key-only update and encrypted/authenticated log delivery remain unqualified.

The normal Operator route under preparation is `SystemPower.PowerCycle`
(`5130/8`), with a single uint8 argument of `3`, as used by the pinned native
configuration-cycle callers. This uses the owner's ordinary PIN authorization,
without a Service key or permission change. It is distinct from Service-only
`SystemRestart.NormalRestart` and the ready-state-only `Fota.ApplyUpdate`.
The PC helper first checks identity, all 128 firmware blocks, battery at least
25%, Stopped/qualified Paused, no driver/error and idle FOTA. It permits one
cycle request only, including when its acknowledgement is lost. Its companion
observer cannot send a PIN, cycle, installer, setting or motion request.
No live PowerCycle or owner-signed activation through it is qualified yet.
