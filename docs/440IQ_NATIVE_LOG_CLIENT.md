# Complete native framed onboard log client

Status:FB8 is installed and all128 blocks plus a stable minute are verified.
The PC recording-segment fix completed a real64-file batch. Recurrent transport
still fails while mowing:the client waits for a close reply after a peer-close
notification and native idle state. All five full field criteria remain unpassed.
A [receipt-based reconnect correction](440IQ_NATIVE_LOG_RECONNECT.md) is fully
qualified offline with its exact restore; hardware acceptance remains unrun.

## Behavior

The native collector keeps the existing channel8 profile, roughly5-second sample
cadence,64-file rotating configuration and saved gzip/CBOR files. The client opens
the existing native TCP endpoint only when a closed saved packet is ready. It
uses no HTTP engine, RAW protocol registration or extra root/receive callback.
The PC opens its own native Main link, checks identity and all128 image blocks,
then copies the fixed saved-file envelope. File HMAC, profile validation, strict
decode and one durable SQLite transaction precede its authenticated ACK.

The original files are not deleted by delivery. The newest file stays withheld
until the next rotation. A pending packet remains byte-identical through a lost
ACK. Mower restarts can replay retained files; PC file and boot/cycle identities
prevent duplicate imports. Recording and saved packets are independent of PC
availability. The configured64-file window is not a measured hardware storage
bound. There is no promise of recovery after that window has overwritten data.

A failed open or peer-close callback is positive terminal evidence. If the socket
is idle with no other command outstanding, the client restores the original
callback/target/timer and removes only its lease. A bare idle observation never
substitutes for that evidence. An accepted OPEN is not overlapped with CLOSE;
an accepted CLOSE is not replayed. Late callbacks into the retired client are
not forwarded into a later native user's handler. Original clients retain their
normal retry behavior; their demand makes this client yield. Failed/no-progress
sessions back off from5 to60 seconds. A session has15 seconds connection allowance
plus the PC's120-second budget. A driver that never answers an outstanding command
remains an explicit hardware/driver limitation; ownership is not silently released
into an uncertain operation.

The same fixed64-byte diagnostic now uses version2. In order, its16 u32 fields
are magic,version,phase,owned,error,last native event,pending operation,socket
state,source phase,attempts,ACK cursor,source error,close acknowledgment,yielded,
backend state and collector cycle. It is a sequential observation,not an atomic
sensor snapshot. There is no address parameter or general memory access.

## PC activation

The receiver accepts only the exact known candidate,alongside the previous
known image. It retains identity,128-block,HMAC and quota gates. Its version2
local plan references an immutable content-addressed image. The previous image
and plan remain available. A temporary file and one atomic JSON replacement
make interruption before the switch leave the old plan usable.

Activation requires an independent data-only readback of every candidate block,
matching Main version/serial,the version2 diagnostic and confirmed link closure.
It changes no credentials,receiver key,network address or mower setting. Repeating
an already completed local activation is idempotent; it sends no mower command.
The local service must then restart to load the new plan. The explicit experimental
hold remains in force until the owner renews live readiness; local plan activation
does not silently revoke that pause. Its release is part of the future consolidated
owner-authorized installation/acceptance session.

## Installation and recovery

The pair changes only sectors7 and23 of the exact B934 preimage. It includes a
complete1BA baseline restore. Source seals,pinned inputs,normal owner login,
existing installed RSA identity and both signatures remain mandatory. No cipher,
key generation,PIN bypass,motion operation or vendor registration is added.

The complete owner's installer preserves either typed Require PIN preference.
It still requires normal fresh owner authentication before file/stage/restart
operations. Public preflight cannot write or log in. Battery,stationary state,
driver ownership,error,FOTA,identity and full-image gates remain intact. This
corrects only the legacy host's additional PIN-off requirement; it does not write
a security setting or treat a local operator session as remote authentication.

Offline release checks:

```powershell
.\firmware-research\tools\ble-venv\Scripts\python.exe -B firmware-research/native_log_client_release.py check
```

The existing one-use owner form and exact update/restore flows are exposed by
`native_log_client_host.py`. They are offline by default. Its `--read` path makes
one independently gated diagnostic. Its `--activate-plan --readback <receipt>`
path changes only PC configuration after that proof. No live form has been opened.

The private release contains the exact image,payloads,signatures,source seal and
qualified recovery controller. It is specific to this owner-key bootstrap and
Main112.3. It is not an installer for untouched stock mowers. Private firmware,
keys,location logs and device IDs remain excluded from the public repository.

## Verification limits

The integrated offline run uses the compiled client and preserved source/ACK
adapter with the actual PC receiver and archive. A30-minute saved-log stream
contains360 synthetic samples and tests separate5-minute PC/Wi-Fi outages,
mower restart,PC restart and duplicate-safe replay. Native terminal-handler
instructions are also executed from unchanged firmware. Sensor production,
radio replies,RTOS scheduling and peripheral timing remain explicit fixture
boundaries. These tests do not establish physical mowing or radio behavior.

The full release must pass the real ARM update/loader,15-case recovery,
ordinary-owner fake transport,PC activation and actual signed-package native
RSA/staging checks. The signed firmware is unchanged by the host PIN-policy
correction; exact signed-byte/native-verifier proof can be reused only with
recorded matching input hashes. Current source sealing is checked separately.

All five complete field acceptance criteria remain unpassed until one integrated
hardware qualification. Absolute sample time,terrain calibration,collision/slip
coverage and cutting credit retain their existing separate limits. The current
EPOS132 cause is not established by this offline implementation.

[Exact offline evidence and remaining limits](verification/native-log-client-offline-2026-12-01.json).

## First consolidated hardware attempt, December 1

Normal cloud Pause changed native Operating/driver-owned to Paused/no driver;
no physical STOP was required. Public preflight matched all128 B934 blocks at
81% battery with Require PIN enabled. One ordinary owner login succeeded.
The uploader stopped before file creation:logical free space was3,879,564 bytes,
but only two erased free blocks remained;the established minimum is four.
Logout and link closure were confirmed. No firmware was staged or restarted.

`native_log_client_storage.py` adapts the existing fixed-file cleanup engine
for four obsolete diagnostic pairs. All eight files are signed by the existing
owner key and have hash-verified backups on both PC drives. The fixed scope
protects current/new packages and every restore;it permits no maps,logs,settings,
format,manual garbage collection or restart. Fresh identity,image,state,remote
size/hash checks and one-shot deletion/absence proofs remain mandatory. Six
offline scope,hash,state and uncertain-reply guards passed.

The first cleanup connection timed out opening Main before identity or deletion.
It was not replayed. No cleanup is accepted yet;the owner was asked to wake
the display without entering the local PIN or restarting. Capacity must meet
the unchanged gate before another one-use owner installation. All five full
field criteria remain unpassed.

[Consolidated attempt receipt](verification/native-log-client-consolidated-2026-12-01.json).

## Storage prerequisite completed, December 2

After the owner woke the display,all128 B934 blocks and fresh native Stopped/
no-driver/no-error state passed with PIN enabled. Each of the eight fixed files
matched its archived size and SHA256 before any removal. Every removal and
absence check passed;the link closed normally. Used bytes fell1,078,389.

The erased-block count initially remained2. A separate public read confirmed
automatic GC was already enabled and observed3 blocks. A bounded read-only
follow-up observed4 blocks and4,932,096 logical free bytes,meeting the unchanged
installation reserve. No manual GC,authentication,firmware,setting,restart or
motion command was sent during cleanup or these reads.

The fresh owner installation form is prepared. A reported submission has not
reached that form yet;no installation helper has started. Firmware remains
B934 and all five full field criteria remain unpassed.

[Cleanup and native-GC evidence](verification/native-log-client-storage-2026-12-02.json).

## Bounded PIN-wait handoff, December 2

The prior submitted helper received an acknowledged Main link-open,but its
protocol handshake timed out. Link closure passed;no PIN was sent to the
mower,no files were created and no stage/restart was sent. The discarded PIN
was never retried. A later fresh public readiness check matched all128 blocks.

`native_log_client_form_keepalive.py` now performs exact identity,image,state
and storage preflight before exposing the existing one-use form. Only the
public readiness/hash/capacity getters and temporary KeepAlive are allowed.
Waiting is bounded to20 minutes. The form cannot launch the unchanged owner
helper until link closure and native-lease release are both confirmed. Failure
or uncertain closure discards the PIN without a login. No setting,cipher,key,
firmware image or role permission changes.

Seven keeper guard checks and the three existing real local form/child-launch
checks passed offline. The live keeper matched128 blocks at58% battery,Paused
with no driver/error,with six erased free blocks. Twelve keepalives preserved
readiness during the PIN wait. Closure and lease release passed;the new helper
matched128 blocks,authenticated normally as Operator,and began the exact signed
package transfer. This qualifies the handoff and upload start only. Cold-wake
recovery,the installation and all five full field criteria remain unqualified.

[Handoff evidence and limits](verification/native-log-client-handoff-2026-12-02.json).

The owner requested a more reliable deployment workflow as a separate ongoing
improvement. The new keeper resolves the observed gap between completed
preflight and a later PIN submission. Remaining hardening includes cold-Main
handshake readiness,phase-specific failure reporting,and carefully verified
partial-transfer continuation. None permits blind write/restart replay or
relaxes the existing installation/owner-authentication gates.

## Installed image and PC recording segments, December 2

The bounded owner handoff completed the signed update and exact restore upload,
all byte readbacks,the single stage/restart,128 postboot hashes,12 stability
checks and owned installer retirement. The independent128-block/v2 read passed;
the PC plan was activated and its explicit hold released. PIN remained enabled.
The first authenticated Wi-Fi delivery imported58 files/654 samples,including
backlog. It stopped at a genuine source-ID collision in file4901.

The same reported boot/reset counters identified two different recording periods.
The prior period reached cycle155/ms790534;the later file began at cycle1/ms43077
with a later raw st counter. The importer now creates a separate recording segment
only when later file order,cycle rewind,millisecond rewind and later raw st all
agree. It does not treat raw st as UTC. Same-segment conflicts still fail without
an ACK. Raw files and all prior readings remain unchanged. The explicit SQLite
DDL/data transaction preserves old session IDs;history labels each segment.

Replay of the exact captured authenticated file preserved8529 prior samples and
all raw files,accepted its11 distinct readings,and deduplicated a lost-ACK retry.
All102 PC,19 compiled client,11 ARM worker,13 owner and3 form checks passed;the UI
type-check/build passed. A live64-file batch then completed:34 new files/370
samples and30 duplicate files,with no import error. Existing signature bytes,
firmware payloads and native RSA fixture inputs are unchanged. Their current PC
source binding is release03;all earlier receipts remain preserved.

The mower accepted one normal45-minute Start through the PC app and reported
Mowing without error. No pause or reset was sent for the subsequent read-only
status capture. Wi-Fi ping remained reachable,but no second delivery session
started. The fixed diagnostic showed Closing6,owned1,pendingClose2,socketIdle0,
lastPeerClose5,ACK4934,cycle141. Recurrent transport remains failed;it must not be
reported as accepted from the completed batch. A coherent terminal/state-ordering
correction is being investigated offline while normal mowing continues.

[Installed image and transport limit](verification/native-log-client-installed-2026-12-02.json),
[PC segment migration and live batch](verification/native-log-recording-segments-2026-12-02.json).
