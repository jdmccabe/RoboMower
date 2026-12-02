# Onboard telemetry and Wi-Fi upload

**December1 - complete framed-client replacement qualified offline;not installed.**
The replacement removes the unused HTTP/raw-root handshake and fixes the
captured failed-open lease hold using actual native terminal-event semantics.
A30-minute saved-log simulation delivered360 synthetic samples through compiled
firmware/source ACK handling and the real PC receiver across separate5-minute
PC/Wi-Fi outages,restarts and lost ACKs. Normal native demand yields correctly.
The PC switch is atomic and requires independent128-block readback. The normal
owner installer now accepts enabled PIN preference without changing it;fresh
owner authentication and all other power/state/image/signature gates remain.

The exact update and1BA restore are signed with the existing owner identity.
All required native,PC,installer,form,ARM worker/loader,15-case recovery and real
signed-package native RSA/staging checks passed. The candidate was not installed
or tested on the mower;no key generation,encryption or security-setting change
was made. Existing PC firewall allowances were observed without changing
policy. The experimental receiver is held while the owner charges the mower.
No return trip or live PIN form is requested now. The radio/RTOS/sensor boundary
and all five full field criteria still require one consolidated hardware
acceptance;EPOS132 is not claimed fixed.
[Complete design and operation](440IQ_NATIVE_LOG_CLIENT.md) |
[Checks and limits](verification/native-log-client-offline-2026-12-01.json).

**December1 recovery result - EPOS132 prevents the field run.**
The owner's local Start cleared software STOP but reached Error132, EPOS accessory
missing. The normal PC error-confirmation action succeeded and the mower reported
Paused/error0. One owner-authorized timed Start then reproduced132. One normal
Park request was accepted and selected Home, but132 still prevented confirmed
travel or charging. No mowing was verified; the30-minute test and maintenance
return were not performed. These three ordinary API actions were not replayed.

Public EPOS reads show enabled but unavailable,24-25 GPS satellites/3D fix,
unreliable local position,no RTK fix and unavailable reference station. Prior
readings had EPOS/reference availability with cloud EPOS disabled; prior no-RTK
readings also had EPOS available. Poor reception is plausible for no fix but
does not establish the cause of132 or a disconnected accessory.

The independently image-gated logger read matched128 blocks and found CLOSING,
owned1,network state0,error20 and close_ack0. That identifies an unresolved
cleanup condition in our transport; causation of the EPOS error is unproved.
No firmware,setting,PIN preference,key or protection was changed. No owner PIN
is saved for an unattended authenticated restart/restore,and active132 also
fails its current qualified admission. The next discriminating checks are
clear-sky/reference status and,when eligible,a normal authenticated restart or
exact retained baseline comparison. Root cleanup needs terminal-event and
ownership-release qualification before another firmware candidate.
[Actions and limits](verification/epos-missing-recovery-2026-12-01.json).

**December1 field-test start blocked by native STOP state.**
The owner attempted timed Start twice in the PC app. Both60-minute requests
received202 acceptance, but neither verified mowing. A separate exact-version,
identity-checked public Bluetooth capture found Main Stopped, software STOP and
release block active, local operator authenticated, and no driver owner. Wheel
and blade gates reported `stopButtonActive` and `noLoopSignal`; blade also
reported warning sound required and standstill timeout. The physical STOP-switch
getter was unavailable. The generic loop flag does not prove a missing boundary
wire on this EPOS model. No extra Start, PIN, reset, setting or firmware operation
was sent. The owner was asked for one normal outdoor Mow/START attempt; the
30-minute mowing qualification has not started. Wi-Fi logs continued arriving
before these requests. No logger-caused or vendor-defect conclusion is drawn.
[Captured conditions](verification/remote-start-blocked-2026-12-01.json).

**December1 - real Wi-Fi logs reach the PC app; field qualification remains open.**
The PC receiver now handles interleaved native events and the already documented
slow firmware-hash replies. A live64-file batch passed all128 image checks,
imported52 new files/574 samples and acknowledged12 duplicates. The durable inbox
contains119 files/1,332 samples; every raw-file digest matches. Saved tilt readings
are visible in History and survive the PC service restarting. These are stationary
delivery results after the owner unlocked the mower locally, with no PC PIN login,
Bluetooth session, Pico, firmware update or settings change. Some retained files
contain older motion; the inbox is not a single continuous stationary run.

The dedicated receiver drains up to64 files per connection within the existing
120-second,2048-request and1MiB directional byte limits. Each durable file is
reported immediately even if a later batch member fails. The complete83-case
PC suite passes. Application-start identities still change while stopped; their
cause and any gaps are not classified. Absolute sample time and terrain/cutting
map credit remain unqualified. After318 seconds with the PC service offline,
the mower reconnected automatically:11 new files/112 samples and53 duplicates
passed without a PIN submission, Bluetooth, Pico or requested mower action. All
prior saved bytes and History survived. Exact recording throughout the outage
interval is not yet established. All five complete field criteria remain
**UNPASSED**.
[Current evidence](verification/logging-wifi-delivery-live-2026-12-01.json).


The working native path validates an exact-length linked kind2 event only on
known channels, bounded by32 events/session and12 receive-loop iterations.
Only the128 admitted hash requests have a60-second receive budget; ordinary
RPCs remain5 seconds, with a120-second global cap. Unsupported vendor backend
registration receives an explicit failure, never fabricated success. After the
full image matches, existing file HMAC/profile checks and one atomic SQLite
commit precede the existing authenticated cursor ACK. The source cursor is
volatile and can replay files across application starts; ACK does not delete
native originals. The newest native file is withheld until closed. Reaching the
64-file cap alone does not prove that the source is empty. The original legacy
receiver and frozen recovery sources remain unchanged.

**November30 - PC event handling fixed; Main identity passes over Wi-Fi.**
The trace identified a valid one-way kind2 event arriving before the version
reply. Our PC receiver treated it as the reply and aborted. The exact decoder
layout and a failing loopback regression confirmed the bug; bounded event
handling now passes. A real automatic connection then verified Main version,
serial and public role without a PIN. The first image hash timed out after the
PC's five-second wait; no custom log read or ACK was allowed.

Earlier verified hashes took24.137/30.151 seconds. The dedicated PC path now
uses the existing60-second storage budget only for its admitted hash calls,
within a120-second total session. Ordinary reads stay at five seconds. The long
session refuses unsupported vendor registration rather than deferring it or
inventing authentication success. All128 hashes, file HMAC and durable-ACK rules
remain intact. The final79-case PC suite passes; no firmware changed.

No new connection has yet exercised the extended deadline. Full image proof,
actual log delivery and all five field criteria remain pending. The mower's
cold/sluggish wheel report is recorded separately, without an asserted cause.
[Evidence and limits](verification/logging-event-storage-receiver-2026-11-30.json).

**November29 later - PC framed receiver prepared; live testing held for charging.**
The submitted restart stopped before Bluetooth connected: no PIN, restart,
firmware, settings or motion request reached the mower. Two public read attempts
also timed out; the owner later reported the battery completely empty.

The passive receiver had captured a checksum-valid17-byte native endpoint
announcement (opcode0), not an HTTP request. A PC-only path now reuses the existing
native data receiver on the dedicated port: exact serial/version/public role and
all128 firmware hashes precede custom reads; file HMAC and durable commit precede
an authenticated cursor ACK. No vendor registration success or login is supplied.

One real connection exchanged four controls, then failed during Main link setup,
before version/hash/log requests. No new file arrived. Payload-free bounded
control diagnostics are ready for the next attempt. The exact-image mode is
held locally until the owner reports the mower charged and ready. The normal
app remains running. No new firmware candidate was produced and all five field
criteria remain unpassed. [Evidence and limits](verification/logging-framed-pc-2026-11-29.json).

**November 29 - native framing observed; transport mismatch found offline.**
One ordinary owner restart was acknowledged without firmware, settings or motion
operations. The PC saw a fresh native-frame prefix, not HTTP; no file arrived.
Independent readback again matched all128 firmware blocks. The logger still held
its lease in CLOSING with no close acknowledgment.

Unchanged native SDK execution shows that the stock network path uses a raw
root, while our client uses an ordinary root. Raw links also use different
success/failure callbacks. The expanded native constructor/ACK tests pass, but
radio routing and terminal cleanup remain unqualified. This is our integration
gap, not a vendor vulnerability. No third firmware candidate is prepared.

The deployed PC-only observer records checksum-checked control metadata, with
no packet contents, endpoint identifiers, credentials or native replies. A fresh
one-use ordinary restart form is pending for that capture. All five field
criteria remain unpassed. [Evidence and limits](verification/logging-http-native-contract-2026-11-29.json).

**November 28 later result - corrected firmware verified; Wi-Fi delivery still fails during link setup.**
The corrective signed package and the identical retained7/23 restore passed
complete readback. One stage and one restart were acknowledged. The first
postboot connection timed out before any image block was read; that failed
receipt was preserved without replaying either command. A separate public read
then matched all128 corrected blocks. A further independent observation matched
the full image again, completed12 startup checks over a minute, acknowledged
owned staging retirement and closed its link. Native state was Stopped, no error,
no driver ownership. This resolves the image/startup uncertainty, not field
acceptance. Owner screen detail and all five field criteria remain pending.

The PC saw five inbound mower connections but committed no HTTP files. The
native diagnostic observed CLOSING/owned, root hello sent but not acknowledged,
network state0, no received bytes, one attempt and no completed file. The
current code waits for a disconnect callback before releasing the lease; its
actual idle/failure callback contract and root negotiation remain unresolved.
We do not attribute this to Wi-Fi settings or a vendor vulnerability.

After two unsuccessful changed integrations, the next step is a discriminating
wire observation rather than another firmware patch. The PC now passively peeks
at the first incoming bytes and records only an enum: HTTP/native-frame/other,
empty/no-data or a TLS-looking prefix. It stores no packet body or credential,
negotiates nothing, and changes no authentication or encryption. Real loopback
HMAC/duplicate/deadline/history tests still pass, including the compiled actual
maintenance caller. A current-image ordinary-owner restart adapter is offline
qualified and public-preflight verified; it supplies no package, file write,
settings or motion command. One fresh PIN entry is required for that restart,
because prior one-use PINs were discarded. It will let us observe a fresh attempt.
The original v2 release sources remain frozen and verified for exact recovery.

[Verified corrected image and current runtime limits](verification/logging-http-runtime-2026-11-28.json).

**November 28 live installation - image verified, delivery blocked by our entrypoint error.**
The first HTTP image installed with one ordinary owner login, one signed stage
and one acknowledged PowerCycle. All four signed files passed complete readback;
the full128-block preimage was checked twice. After boot, all128 candidate blocks
matched and Main responded through12 checks over a minute. Owned staging cleanup
and link close were acknowledged; native state was Stopped with no error. This
is image/startup verification, not functional logging acceptance. The owner
screen check remains pending, and no new HTTP file reached the app.

A separate public read, after another complete image check, returned no HTTP
context, cycle or attempts. Offline disassembly proved that our hook used the
helper blob base081EA800 while the native maintenance shim calls081EA948. The
old state helper was replaced; the intended maintenance entry was not. Earlier
tests called `rmlt_tick` directly and missed the actual caller. This is our
implementation/test error, not a Husqvarna vulnerability.

The real-caller regression failed before the correction and passes afterward.
Every emulated maintenance tick now executes the actual native shim, including
counter-argument forwarding and non-maintenance behavior. The corrected native,
real loopback app, worker and recovery tests pass offline. The corrective image
is signed but not installed. It upgrades only the exact verified first image
and reuses the identical7/23 baseline restore already on the mower, verifying
every byte without rewriting it. Old artifacts and qualified recovery sources
remain preserved privately. The corrected PC plan uses separate v2 files; the
wrong-hook plan cannot activate it. No PIN/default change, encryption, vendor
credential or motion operation was added. All five field criteria remain unpassed.

[Live result and correction limits](verification/logging-http-entrypoint-2026-11-28.json).

**November 28 continuation - integrated socket ownership and PC delivery pass offline; mower installation pending.**
The new compiled client reserves Internal socket2 before opening it, blocks
competing backend admission and queued backend dispatch only while it owns that
role, and yields to native clients. It waits for an acknowledged disconnect and
an idle socket before restoring the prior volatile endpoint, callback and timer.
Other backend roles, EPOS geometry, security settings and owner credentials are
unchanged. No vendor registration emulation or shared Service credential is used.

A stopped timer can still have an already queued callback. Actual native timer
execution confirmed this, so timer-stop alone is not treated as exclusive socket
ownership. The new fixed image includes admission/event hooks and an in-flight
receive guard. It uses the existing collector maintenance task; it creates no
new RTOS task. File/HMAC work remains outside receive callbacks. The raw send
front takes the encoder mutex with zero wait; lower-driver execution time,
buffer lifetime and radio scheduling still require physical qualification.

The compiled lifecycle and the real loopback PC HTTP/SQLite receiver passed a
combined test with a five-minute simulated PC outage and a lost acknowledgment.
Two saved files arrived as 24 unique samples; the exact retry was acknowledged
without importing duplicate samples. After receiver restart, the actual PC app
History and collector APIs returned both files without cloud or Bluetooth reads.
The source filesystem, radio/driver, task scheduling and timer queue remain
explicit mocks. These results do not establish field behavior.

The new signed update and matching restore cover sectors7/23. Native worker
fixtures verify programming, failure guards, exact restoration and entry
trampolines. The recovery controller passes15 offline fault cases with OpenOCD
`noinit` and synthetic target mocks. The older5/23 restore cannot remove sector7
hooks and must never be substituted. The complete new recovery set is privately
backed up with hash verification on two drives.

The app has a separate, explicitly commissioned data-only HTTP receiver, using
the existing protected receiver profile and HMAC key. It rejects other peer
addresses, authenticates complete files and acknowledges only durable commits.
The endpoint is `/upload/native-v1`; its independent port does not replace the
legacy native RPC receiver. Legacy receiver/image files remain intact. New
progress counters expose connections, committed samples, duplicates and bounded
failure reasons without exposing credentials or raw uploads. Upload HMAC proves
the provisioned sender identity, not the running firmware image.

The owner's real read-only Bluetooth preflight passed all128 firmware blocks,
with86% battery, native Stopped and no driver ownership. The live PC receiver
started and its app API reports waiting. Existing effective Windows Python TCP
permission matched; no firewall policy was changed. No firmware, stage, restart,
settings or motion request was sent by that preflight. A fresh one-use owner-PIN
form is prepared for the installation; installation and radio acceptance remain
pending. All five complete field criteria remain unpassed.

[Protocol, lifecycle and commissioning](440IQ_NATIVE_HTTP_DELIVERY.md),
[offline integration evidence](verification/logging-http-native-offline-2026-11-28.json),
[earlier component evidence](verification/logging-http-offline-2026-11-28.json).

**Current November 28 checkpoint - diagnostic captured; baseline restore verified:**
The workspace moved from the failed drive. All 23 C: recovery-backup files
matched the moved copies, and the unchanged installer passed its offline audit.
The exact suspended November 25 helper was identified by creation time and
script, then terminated without resuming it. Its uncertain stage was not replayed.

A public read reached the mower at 92%, native Stopped2/error0/driver0. Closed
logs contained the new socket inventory. A complete public image check matched
all 128 `fe4eebf9` diagnostic blocks. These observations show that the diagnostic
ran between the interrupted attempt and this observation; they do not establish
when it activated or confirm the old missing stage/restart acknowledgements.
The first image preflight contacted no hardware: migrated ReadOnly attributes
blocked the runtime lock. Clearing only that attribute on 193 private runtime
files allowed the existing gate to work. The companion service was also still
running with the missing old workspace as its working directory and returned
HTTP 500 for the collector endpoint. Restarting this identified service from the
moved workspace restored HTTP 200. No source or security rule was changed.

Sixteen decoded markers cover all 8 socket roles before and after retry cycle 24:

| Role | Available | Reported/raw socket state | Requested/reported TLS | Foreign leases |
| --- | --- | --- | --- | --- |
| AMC Wi-Fi | 1 | 2/2 | 1/1 | 1 |
| Robotics Wi-Fi | 1 | 0/0 | 0/1 | 0 |
| Internal Wi-Fi | 1 | 0/0 | 0/0 | 0 |
| ERIC Wi-Fi | 1 | 0/0 | 0/0 | 0 |
| All four cellular roles | 0 | 0/0 | 0/0 | AMC1; others0 |

All snapshots had active power/network readiness and the default callback;
none had a logger lease or PC target. They are non-atomic observations, not an
exclusive-channel qualification. The Robotics reported TLS guard remains an
observed blocker even though its requested byte is 0. Neither byte was changed.

The apparently idle ERIC channel is used by EPOS: unchanged native
`EposService.c` calls backend 3 with client 0x53D at `0x080A1C4E`, and releases it
at `0x080A1C62`. It must not be treated as a spare telemetry channel. A pinned
CPU fixture also verified 8 socket-to-backend lookups, 4 rejected IDs and 16 native
client-admission cases using real descriptor tables and synthetic SDRAM. State
dispatch/logging boundaries were mocked. These checks establish neither radio
behavior nor exclusive ownership. The Internal role remains unqualified;
An idle snapshot does not qualify a new management or data route.
The next transport work must preserve AMC, FOTA, EPOS, native TLS and permissions,
and qualify data-only ownership and contention handling before another install.

The owner then submitted a fresh normal PIN for the exact restore. All four
signed files and 128 fresh diagnostic blocks verified. Stage and one PowerCycle
were acknowledged. The initial post-restart connection timed out before any
image block; no activation was replayed. A separate public status/log read found
Stopped2/error0/driver0 at90%. A separately claimed observation then matched all
128 baseline `1ba82722` blocks, passed 12 checks over the normal stable minute,
acknowledged owned-installer retirement, and closed its link. Final battery89%,
state Stopped2/error0/driver0, PIN preference0. There is no independent raw SPI
header readback or new field qualification. Owner screen acceptance is now recorded above.
After restore, the strict PC receiver completed two authenticated uploads with
24 complete saved samples: consecutive cycles828-851, the same native boot,
115893ms total raw span and a5031ms step across the file boundary. The earlier
saved history remains present. These are saved-file delivery observations, not
proof of fresh post-restart acquisition, a new field run or controlled outages.
Absolute time, terrain and cutting credit remain unqualified.
All five full logging/delivery criteria remain unpassed.

[Live inventory, recovery and limits](verification/logging-socket-inventory-live-2026-11-28.json).

**Earlier November25 checkpoint â€” exact baseline restored; inventory ready:**
the ordinary owner restore read all four retained package files through EOF,
matched128 fresh diagnostic blocks, staged once and acknowledged one restart.
Its initial verification disconnected after7 blocks. No write/restart was
replayed. A separate public read found Paused5/error0/driver0 at73%; a separately
claimed observation then matched all128 `1ba82722` baseline blocks, passed12
stable-minute checks, retired this restore's installer header and closed its
link. The owner reports a responsive screen. Exact external-header contents
were not independently read, and normal field operation is not newly qualified.

After restore, the unchanged strict PC receiver accepted2 authenticated files
containing23 complete samples. Both passed all128 expected baseline hashes and
durable, duplicate-safe import/ACK. They belong to different boot identities:
one contains cycles24â€“35, the other1â€“11. They cannot be combined into a continuous
run. No further upload had arrived at the saved follow-up; all five complete
field criteria remain unpassed.

A batched **read-only network-slot inventory** is prepared, offline-qualified
and owner-signed but uninstalled. Target `fe4eebf9` adds485 bytes and88 bytes of
compiler-reported entry stack, plus existing native call frames. It logs all8
declared Wi-Fi/cellular roles at collector cycles12,24,60 and multiples of120,
before/after the unchanged existing retry. It observes availability, reported
and raw state, requested/reported TLS, certificate validation, backend state,
leases, callback class, port ID and whether the target matches the PC. It never
labels an idle or unavailable role usable. Reported state can be zero for an
unavailable role even when the stored state differs; both are preserved.

The payload adds no RPC, task, mutable static storage, setter, encryption,
connection logic or motion behavior. Only the existing trace shim/erased annex
and footer differ; the5/23 worker skips unchanged sector5. The exact restore is
the already retained `b02c43fd` pair.24 host/ARM/decoder/retained-transfer cases,
15 worker/loader/data cases,3 loopback form cases and15 simulated recovery cases
passed. Earlier compile timeouts, mismatched test expectations, incomplete
package adapters and skipped-without-artifact worker runs remain preserved;
the final worker run had no skipped cases. These are not RTOS/radio/field proofs.

Fresh public preflight matched all128 baseline blocks at71%, Paused5/error0,
driver0, active power, PIN preference0 and idle/disconnected FOTA. The separate
public capacity check also matched128 baseline blocks and closed normally:
volume0 reports14,246,193 total bytes,9,458,085 used and4 erased free blocks.
No cleanup was needed. The one-use inventory PIN form is open, awaiting input;
the exact restore form is prepared but unopened. No new inventory package had
been uploaded, staged or activated at this checkpoint.

**Earlier November25 observed TLS gate:**
a fresh public capture reached the mower at78%, Paused5/error0/driver0, Active,
without a keypad action or reset. Four newest closed logs completed. One file
contains adjacent before/after retry markers for cycles12 and24. All four
snapshots report backend1, both sockets0, active power, network ready, Wi-Fi
available, automatic FOTA0, no logger/foreign leases, TLS1, non-PC target and
default callback. The only reported blocker bit is512 (TLS enabled/unknown).
External availability is1, a separate byte with a separate meaning.

The actual current baseline and diagnostic helpers both load context+D9 at
`0x081EA8C6` and `0x081EA9C8`; the archived C source still shows the earlier DB
operand and must not be mistaken for the patched installed bytes. Four offline
ARM cases on the exact two images reproduced no open/claim with the observed
TLS1 state. The TLS0 counterfactual opened in the mocked fixture; no live TLS
setting was changed, and disabling TLS is not the proposed fix. I/O, timers and
backend transitions are mocked, so this is not transport/RTOS qualification.

The PC still has only the three earlier diagnostic connections. These new
snapshots establish a current admission blocker, not when/why the shared socket
configuration changed or the cause of every earlier failed upload. Do not remove
the guard, seize an active lease, alter the vendor endpoint or downgrade TLS.
The firmware metadata defines four Wi-Fi socket roles, but neither metadata nor
its static pointer table proves another role is unused or independently usable
on this mower. Those Network getters require Advanced in native metadata; do not
use borrowed vendor credentials or weaken RPC permissions to inspect them.
Further work must qualify isolated logging ownership/configuration first.

The exact restore form remains open and unused, awaiting the owner's fresh PIN
and responsive-screen check. Restore baseline, verify it, then examine the newly
closed logs and receiver behavior. All five full field criteria remain unpassed.
[Observed gate and verification limits](verification/logging-retry-gate-live-2026-11-25.json).

**Earlier November25 diagnostic installation:**
the retained-restore host adapter passed17 in-memory/fake-BLE checks and3
loopback form checks. Both existing restore files were independently confirmed
by stable stat/SHA256 reads, with128 current-image fingerprints per connection.
The subsequent normal owner-PIN transaction read both retained files through
EOF, uploaded only the new diagnostic pair, and read all four files back exactly.
It then matched128 fresh baseline blocks, staged once and acknowledged one
ordinary PowerCycle. The initial post-restart BLE connection timed out before
opening a link; neither staging nor restart was replayed.

A separate public capture reached Main at82%, Paused5, error0, driver0, Active,
with HMI PIN-entry view1244. A separately claimed observation then matched all128
diagnostic blocks, completed12 stability checks over the normal minute, and
acknowledged retirement of this owned installer header. Public link closure
passed. There is no independent external-header readback or owner screen
acceptance yet; a PIN prompt alone is not a new fault.

The PC receiver saw3 mower connections, reaching123 hash replies before its
strict expected-baseline check rejected the changed diagnostic sector. This is
expected admission behavior and proves the current connection path reaches the
PC; it is not log-delivery acceptance or proof of sustained reconnect. No peer,
image, TLS, key or security rule was relaxed. The16-log then4-newest-log public
captures completed but contain no `RoboMowerNet.c` markers. The current active
log may not be compressed/closed yet; absence is not proof of a missing retry.

The unused `restore-retained-01` form is open, awaiting a fresh normal owner PIN
and responsive-screen check. It reads all four retained files again and restores
exact baseline `1ba82722`; no further diagnostic install is planned in this cycle.
After restore, inspect newly closed logs and strict baseline Wi-Fi delivery.
All five full field criteria remain unpassed, and reconnect cause is unproven.

**Earlier November25 preflight and transfer correction:** owner returned the
mower charged. Public Bluetooth identified the expected Main112.3 and serial;
battery89%, no error, but Operating6/driver1. One normal cloud Pause was accepted
and subsequently verified over Bluetooth as Paused5/driver0. All128 baseline
fingerprints matched, public link closure passed, and no physical STOP was needed.

The first owner-PIN transaction then passed authentication and the capacity
guard, but stopped during absence checks because the protected restore path
`cxu-b02c43fd088db45b.bin` already exists. No files were created or written; no
staging or restart was sent. Normal owner logout and link closure passed.
Do not replay that form or overwrite/delete the retained restore. The next host
adapter reads both retained restore files through exact byte comparison, EOF and
close before creating only the two absent diagnostic files. Firmware artifacts,
owner signatures and all installation/state/security gates remain unchanged.
Seventeen offline transfer/installer checks and three loopback form checks passed.
Fresh public stat/hash reads independently confirmed both complete retained
restore files against the local signed pair, with128 current-image blocks and
verified link closure on each read. The revised host preflight again matched
all128 blocks at88%, Paused5/driver0. A replacement one-use form is open; a
fresh owner PIN is required. The firmware diagnostic has still not been installed.
All five field acceptance criteria remain unpassed; reconnect cause is unknown.
[Host reuse verification](verification/logging-retained-host-2026-11-25.json).

**November24 background:** root cause of reconnect
failure is still unproven. The ten public connectivity getters completed:
Wi-Fi available/enabled/connected, signalâˆ’68dBm, Automower Connect connected.
These are association/status observations, not proof of a TCP upload path.
Earlier passive PC checks found the expected receiver address/listener and a
matching cached mower neighbor. No network or security setting was changed.

Offline analysis of the preserved553 samples found maintenance role3 and
collector state6 throughout, with all44 scheduled flush requests accepted.
The actual current-image maintenance shim also opened once in an ARM fixture
with free/ready simulated resources. This rules out a missing maintenance call
in that saved interval; it does not identify the live connection gate or prove
native scheduling, socket callbacks and PC delivery as a complete system.

One batched diagnostic is prepared and signed with the existing owner key.
Target `f8175b00` adds a bounded debug-log snapshot before and after each native
retry period. Existing connection code, SDK dispatch, owner/data keys,
authentication, PIN preference, TLS configuration and all motion/safety code
remain byte-identical. It exposes no new RPC. No firmware was installed.
The exact `1ba82722` restore is prepared too. Both one-use PIN form targets
are prepared but unopened. All five field acceptance criteria remain unpassed.

The latest public state read returned18% battery and error93 (no valid
high-resolution position), rather than an admitted installation state. Owner
has been asked to recharge and return the mower nearby. Keep the25% install
minimum; about40% is requested only as operating margin. On return, try the
ordinary Bluetooth readiness/preflight first and request a physical action
only for an unmet prerequisite. No automatic Start, reset or error clear ran.

The PC receiver now counts rejected-peer connections and records their time,
without storing the rejected address or relaxing its peer restriction. Seven
loopback checks passed. One ownership-checked PC service restart deployed this;
the configured listener returned to Waiting with zero accepted/rejected
connections in its new session. Earlier persisted uploads remain present.
[Prepared diagnostic and verification limits](verification/logging-retry-probe-preparation-2026-11-24.json).

### Retry diagnostic protocol, not yet tested on the mower

The fixed package is specific to the current owner-enabled Main112.3 image.
The unchanged5/23 RAM worker carries both sectors, but sector5 is identical and
is skipped; the actual diagnostic changes only sector23. Its bytes are confined
to the existing maintenance-call shim, an erased annex and the native footer.
The old connection helper is not rewritten. The additional ARM stack usage is
bounded by the compiler reports (32-byte entry,96-byte snapshot,48-byte logging
callback, plus existing native calls). Real debug-log output remains unrun.

Markers use source `RoboMowerNet.c`, line1, with seven unsigned values:

| Value | Meaning |
| --- | --- |
| 1 | Native collector cycle; nonzero multiple of12 |
| 2 | Phase0 before retry,1 after retry |
| 3 | Bytes: backend state, Wi-Fi socket state, cellular socket state, power mode |
| 4 | Bytes: network ready, automatic FOTA, Wi-Fi socket available, TLS flag |
| 5 | Bytes: logger leases, foreign leases, PC-target match, callback kind |
| 6 | Existing ten-bit connection blocker mask |
| 7 | External availability, or `0xffffffff` for unknown |

These are non-atomic observations, not instructions to clear any gate. The
probe reads the same existing status getters/fields as the previously tested
status diagnostic. It adds two markers per retry period, no mutable static
storage and no separate task. Existing log retention remains bounded.
`decode_logging_retry_probe.py` decodes saved debug text without contacting
hardware, changing clocks or pairing records across unknown boot boundaries.

Fresh checks passed: six native trace/cadence/ABI checks within a15-case fake
owner-installer run;15 worker/loader/data-delivery checks;15 recovery-fault
cases; three loopback one-use form checks; three marker-decoder checks. These
use modeled I/O/flash or loopback dummy data, and do not qualify physical
installation, live markers or Wi-Fi delivery. The first recovery/worker fixture
assumed both sectors differ. Its failed results are preserved. A new fixture
canonicalizes sector5's identical bytes and expects its erase to be skipped;
all failure assertions and the physical recovery controller are unchanged.
No unrelated old fixture/test was modified.

The next live cycle should verify/upload both signed files and exact restore,
install once through the ordinary owner route, verify the full target/startup,
read several native retry periods, then restore/verify `1ba82722`. No new PIN
policy or encryption operation is part of this cycle. The PC receiver still
expects its exact commissioned baseline image. A diagnostic connection may
therefore be refused at image verification; that is a deliberate preserved
security check, not evidence of a new field delivery failure. Do not count
diagnostic handshakes as authenticated saved-log delivery. Do not loosen the
expected-image check to obtain a pass. Once the reconnect cause is identified,
a separate corrected target and matching receiver plan must be qualified.

**Latest November24 checkpoint:** the owner's later local Mow-plus-START
attempt succeeded. Public reads confirm In Operation/searching for satellites,
error0, software STOP and both two-action latches cleared, and wheel/height
gates open. It is not a cutting pass or a fix for the intermittent bug.
Failed-state evidence is preserved; no firmware or control command was sent
by the PC. The app Recovery cache now holds the successful snapshot.

The receiver is waiting with zero connections in its current session. Earlier
durable uploads are separate from these session counters. Resume the single
onboard-logging/Wi-Fi delivery target without interrupting this accepted start.
Reconnect cause remains unknown; no speculative update is selected. Battery28%
does not request or qualify an installation while the mower is operating.
Passive PC checks confirm its fixed receiver address is present and the
listener is bound to the expected address/port. The cached mower neighbor
matches the configured peer; this is not a fresh Wi-Fi or firewall-path test.
No packets, firewall changes or mower controls were sent for these PC checks.
All five full field acceptance criteria remain unpassed.
[Successful Start comparison](verification/manual-start-success-2026-11-24.json).

**November24 failed-start capture:** the owner reported a natural recurrence of
the original unrecoverable Manual action required condition after a Lifted
error. Preserving that failure takes priority over reconnect experiments.
No update, reset, PIN login, acknowledgement, keep-awake or motion command was
sent. Read-only public getters and files succeeded; firmware matched baseline
`1ba82722` in128/128 checks, and selected file listings were unchanged.

The48-file backup now passed live:553 complete samples include290 consecutive
In Operation samples across24min16s, with tilt, speed, position and blade
feedback. A Lifted15 error then clears; three Pending Start4 â†’ Stopped2
transitions follow without an active error. The present native state is
Stopped, with STOP/two-action gates closed and the HMI in PIN entry despite
Require PIN off. The cause is not proven. The saved report is in the app's
Recovery cache; private raw data and debug logs are retained.

`read_owner_closed_logs.py --preserve-state` omits KeepAlive and rejects power
requests at the frame guard. Nine offline scope/EOF/cleanup/hash cases passed;
the successful live128-block proof and48-file read used this mode with zero
power requests. This is a Bluetooth backup, not Wi-Fi delivery or a30-minute
field pass. All five full field criteria remain unpassed. Resume reconnect
work after the owner's screen/handling clarification and preserved-fault
diagnosis; no speculative firmware change is selected. The owner subsequently
confirmed STOP/carrying followed the failure and physical START was pressed
during failed attempts. Sixteen older debug logs resolve four ten-second
wait-for-STOP-release failures with the Press Start view. Local PIN entry
authenticated the operator but left the STOP/two-action gates active; a later
local start succeeded as recorded above. These findings are in the recovery
investigation below and do not qualify logging or Wi-Fi delivery.
[Incident evidence](verification/manual-start-failure-2026-11-24.json) and
[recovery investigation](440IQ_MANUAL_ACTION_AND_RECOVERY.md#natural-failed-start-incident-november24).

**November24 mowing attempt:** owner started mowing locally after both apps
failed to start it remotely (REC-START-03). Fresh cloud reads at08:04 and08:27
Central report Mowing/error0; latest battery55%. A303-second PC-service outage
was exercised and the app restarted normally. No current-run upload connection
has arrived. A single ping to the known mower IP succeeded; existing Python TCP
allowances are present. No firewall, PIN, firmware or motion setting changed.

One public saved-packet read verified128/128 image blocks but encountered a source
failure. Its reader now preserves bounded source fields before raising; five
offline cases passed, including the actual compiled adapter. A fresh read selected
file1851 with cursor1787 and returned a complete older stopped-state segment.
This does not verify the current run. The sender cursor is behind its selected
retained data; older unacknowledged files may already have rotated out.

A public read-only backup of up to48 closed files in the fixed channel8 namespace
was prepared; its first live connection timed out before file access. The later
state-preserving capture above completed all48 files. The earlier failed attempt
and its seven original scope/EOF/cleanup checks remain preserved. The owner
returned the mower with its case closed and Pico disconnected, without a power
cycle. The current retained moving segment is shorter than30minutes.
[Field attempt and exact limits](verification/logging-mowing-attempt-2026-11-24.json).

**Current November24 checkpoint:** exact baseline `1ba82722` restored. Independent
reads matched128/128 blocks; twelve version observations verified stable startup.
The confirmed external installer was retired once and the public link closed.
Final state76%, Stopped2, no error/driver, native PIN preference0 as requested.
The immediate restart observer failed at link-open; the failed records were
preserved and neither activation nor retirement was replayed.

Two actual Wi-Fi uploads imported24 stopped-state samples automatically. Both
files survived PC app restarts. The next received connection can now report its
phase, last operation, frame/byte counters and exception class without packet
bodies or error-message contents. Six fresh PC loopback/failure tests passed.
The baseline and saved log data are unchanged by this PC diagnostics change.

The cleanup blocker was our host's use of update transport admission for a
file-only header erase. Native code inspection and the SDK retirement fixture
confirmed the external-header operation; five admission cases passed for a
separate cleanup-only gate. All identity/image/causal ownership, idle-updater,
battery/stationary/power/PIN/role checks remain; staging/restart policy is unchanged.
FOTA transport states1/2 can persist independently of an accepted PC connection.
Stopping the receiver did not clear state1. The overall reconnect cause remains
unresolved: two deliveries do not establish continuous field operation.

The PC receiver is restarted and waiting. Owner has been asked to start a normal
30-minute outdoor run; then measure recurrence, PC/Wi-Fi interruptions and normal
charging. All five full field criteria remain unpassed.
[Restore and receiver evidence](verification/logging-restore-and-receiver-2026-11-24.json).

**Earlier November23 checkpoint:** the unchanged signed network-status diagnostic
is installed and independently verified128/128. Both signed package pairs were
uploaded/read back completely before one acknowledged stage/restart. The first
post-restart link-open timed out; no install/restart was replayed. A separate
public read then verified the target and captured its network state. A causal
postcheck reverified128/128, observed a stable minute and retired the owned
installer. Final state:85%, Stopped2, error0/driver0, PIN preference0 as chosen
by the owner. No security setting or motion command was sent.

The snapshot reports idle backend/Wi-Fi/cellular sockets, available Wi-Fi,
network ready, TLS off, automatic FOTA off and no owned/foreign leases; its
blocker mask is zero. The PC target is absent and the normal callback is still
selected. This narrows investigation to maintenance scheduling/collector
execution and timing; one non-atomic snapshot does not establish a root cause.
The known TLS-load sites in this image already read D9 correctly. Do not apply
the archived DB-to-D9 correction again.

The exact baseline restore form is open, awaiting one fresh normal owner PIN.
Its files are already verified on the mower; the first PIN was discarded.
Release03 with its original PIN-off gate remains the current host; temporary
release04 PIN-on work is historical. Next: exact restore/readback, then inspect
the saved collector profile/state and maintenance receipts to explain why a
connection is not initiated. All five full field criteria remain unpassed.
[Diagnostic result and limits](verification/logging-network-status-live-2026-11-23.json).

**Earlier November23 protected-host checkpoint:** the owner wanted PIN protection retained.
The read-only network-status diagnostic and exact restore bytes are unchanged.
The diagnostic's PC host now requires native PIN protection enabled throughout
the transaction; its ordinary owner login and all other admission checks remain.
Release04 passed18 queue-only host/deadline/login and3 loopback form tests;
existing payload signatures verified without signing-key access. A fresh public
preflight reached the mower at90%, Stopped2/error0/driver0, but stopped because
the native preference is still off. It closed normally without login, file
access, staging or restart. Await the owner saving protection on, then verify
the full image and proceed to the one-use ordinary owner installation form.
See [offline review](verification/logging-protected-install-review-2026-11-23.md).
The earlier PIN-off requirement below is historical and no longer the intended
path for this diagnostic. Continuous logging/delivery is still the sole target;
all five full field criteria remain unpassed.

**November23:** after charging, public Bluetooth reached Main without a local
wake/STOP/PIN action. Fresh state showed95% battery, Stopped, no error/driver
and Require PIN enabled again. The owner also reports maintenance-point commands
failing in Automower Connect and repeated PIN screens; their cause is unverified.
The cleanup had unnecessarily inherited the install-only PIN-off condition.
Its corrected file-only gate permits either canonical PIN preference while
retaining all battery/state/power/FOTA/public-role checks; ten offline cases pass.
The firmware installer's PIN-off gate is unchanged.

The fixed cleanup then verified all128 installed `1ba82722` image blocks and
all16 archived package sizes/hashes. Every deletion was acknowledged and absence
verified. Free erased blocks rose from2 to4; final battery93%, Stopped and no
error/driver. No firmware, PIN or security setting changed. The unchanged
diagnostic remains uninstalled, pending the owner saving Require PIN off again.
[Live cleanup and limits](verification/logging-storage-cleanup-live-2026-11-23.json),
[reported control/PIN case](440IQ_MANUAL_ACTION_AND_RECOVERY.md#reported-november-23-maintenance-point-command-blocked-by-pin-screen).

**Prior installation attempt, November22:** the corrected paced Bluetooth
transport completed one normal owner PIN login, verified Operator access and
then verified logout to public access. The previous uncertain login was not
replayed. All128 installed-image hashes matched before this attempt. Upload
stopped at its capacity check before opening any package: volume0 had only
three erased free blocks, below the existing four-block guard, despite about
3.2MiB of logical free space. Automatic garbage collection is already enabled;
it was not changed. No package was created or written, no installer was staged
and no restart was sent. The prepared read-only diagnostic remains uninstalled.

At that checkpoint the native battery read was23%, below the owner-selected25% installation
minimum. One ordinary Park command was accepted by Husqvarna; its fresh result
still reports Stopped rather than charging. Read-only inventory is identifying
obsolete owner-signed test packages for backup-verified cleanup. Preserve current
update/restore files, maps, settings and saved logs. Do not lower the storage
guard or run manual garbage collection. All five field criteria remain
**UNPASSED**. The next prerequisite then was recharging and the prepared fixed
cleanup, followed by the unchanged connection diagnostic.
The public read-only inventory completed and closed normally. Eight obsolete
November4-5 test pairs,2,157,312 bytes, have verified local backups and existing
owner signatures. The cleanup's nine offline guard/reply cases passed. No
removal has been attempted; fresh remote size/hash checks are still required.

**Installed logging image, November22:** target `1ba82722` is installed. The original
post-restart BLE check timed out and remains a failed receipt. After the owner
woke the responsive PIN screen without entering the PIN, an independent check
matched all128 target blocks, observed a stable minute and retired the confirmed
owned installer. Battery28%, Stopped2, no error/driver, PIN-off and FOTA idle.
The app then received an actual saved12-sample log automatically over Wi-Fi,
authenticated/imported it and confirmed its native ACK. Those bytes and their
source label survived a PC service restart. This is saved stationary data,
not the required30-minute mowing run; all five complete field criteria remain
**UNPASSED**. The owner started outdoor mowing, but a fresh cloud read showed
24%/Going home and then34%/Charging before a30-minute run was qualified. No new
connection arrived during that short attempt; a single matching Wi-Fi IP/MAC
ping succeeded. The listener and approved firewall rule were still active. The
repeat-connection cause is unresolved. Public BLE attempts could not reach Main
at the charger or during resumed outdoor operation. The owner reports an automatic
charge/resume; a fresh11:26a.m. Central cloud report confirmed95%/Mowing/error0.
The five-minute Wi-Fi outage was **not started**. Its control and instructions
must be verified before asking the owner to operate it. A three-hour PC receiver
rule was active from11:27a.m. to2:27p.m. Central and removed itself afterward.
Do not interpret a missing callback after expiry as a mower failure.

**Latest read,2:09p.m. Central:** after the owner returned the mower to Bluetooth
range, all128 installed-image hashes matched. One existing saved packet contains
12 real mowing samples spanning55.396 seconds, with at most5.042 seconds between
samples, complete sensor fields, nonzero speed and approximately2500 blade RPM.
The source is explicitly a Bluetooth diagnostic: no app import or ACK was sent.
This verifies that recording continued during a saved mowing segment, not the
30-minute delivery criterion. A separate public connection report showed Wi-Fi
enabled/connected at-66dBm. At2:19p.m., the matching mower IP/MAC, PC listener and
active firewall rule were also verified; no new upload connection had arrived.
The remaining blocker is inside the logger's connection lifecycle, not yet
identified. No PIN, restart, firmware write or manual mower control was needed
for these reads. No Pico or chassis opening is needed.
Batch the remaining software work; avoid isolated setup/PIN experiments.

**Owner constraint:** add no encryption where the firmware did not already use
it. The new adapter changes code and adds an owner authentication key, but
does not encrypt memory, firmware or saved logs. Gzip contents stay byte exact.
The proposed extra TLS/PSK layer was discarded before installation;
its offline experiments are retained privately. The new native-file protocol
uses integrity/authentication tags and durable acknowledgements, not encryption.
The earlier certificate-based RMLG receiver is a separate, existing path.

The PC native-file inbox and History projection now pass offline delivery,
duplicate/lost-ACK, quota/conflict, source-gap and service-reopen checks.
The compact ARM sender also passes local receiver interoperability, reconnect,
reboot, bad-ACK, failed-read and maximum-size checks. Its native filesystem/RPC
adapter and automatic PC listener now pass offline interoperability checks;
their filesystem, radio and timing behavior still need hardware qualification.
The current signed complete image and exact restore pass fresh worker/loader
and recovery simulations. The app starts its listener only with an explicitly
commissioned matching image/profile. This PC's plan is now saved for `1ba82722`;
the service/listener has not been started during this preparation.
This is **not** continuous mowing
or automatic hardware delivery acceptance; all five full criteria remain unpassed.

**November22 integration correction:** use a reserved virtual file on the
public FileSystem.Read/Write API for log delivery. The prototype's Settings
portal was incompatible with the native request width and Advanced-only access.
The replacement preserves the original Settings handlers and permissions. The
current private candidate is `pair-03`/`bridge-build-06`, target `1ba82722`;
`pair-01` and `pair-02` are superseded and must not be installed. The exact
restore remains `96456a`. Fresh compiled interface, worker/loader and recovery
checks passed. The new normal owner installer uploads/verifies both signed
pairs before staging, then uses one ordinary Operator PowerCycle. Its complete
fake-BLE flow and local form passed. Both actual signed release packages also
passed the real native SDK/RSA and header-last staging in emulation; storage
and settings boundaries remain modeled. No new firmware is installed yet.

A fresh public Bluetooth preflight matched all128 `96456a` blocks at54% battery,
Stopped2, no error/driver, Active power, idle/disconnected FOTA and Require PIN
off. It sent no PIN, file, stage, cycle, settings or motion request and closed
normally. No manual wake or STOP was needed. The install helper will check the
complete state again after the one-use PC PIN form is submitted.

The prepared temporary PC firewall rule names the actual socket-owner executable,
`C:\Python314\python.exe`, verified against a loopback listener's PID. The venv's
launcher is a different executable. The rule is restricted to this mower's IP,
the receiver IP/port and120 minutes, with explicit early cleanup; preview created
no rule. The mower IP/MAC was freshly confirmed. Windows approval was granted
and the owner submitted one PC PIN; that upload's stopped result is recorded below.
[Exact offline release and live-readiness limits](verification/native-file-delivery-owner-release-2026-11-22.json)

**November22 live upload:** normal owner login worked. BLE file transfer stopped
after136000 acknowledged package bytes, before any staging/restart. File close,
logout and link close passed. Independent public size/hash checks matched the
retained prefix and unchanged full `96456a` image. The partial file is preserved.

Wi-Fi testing exposed defects in our common PC link handling: it selected the
wrong mower-announced endpoint as Main, rejected a delayed control message
during the hash sweep, and left the separate PC endpoint unacknowledged. The
explicit Main connection then verified all128 blocks and appended52000 further
acknowledged bytes before the still-Connecting backend closed. That append's
last write/close remain uncertain; the next completion must remeasure the whole
current prefix and never guess the old handle. The bidirectional endpoint and
packet-limit corrections now pass offline tests. Further live header-only
capture found a distinct server-side `BackendRegistration` request (`4098/0`)
interleaved on the PC endpoint. Main RPC replies must not consume that request.
The PC does not implement vendor backend authentication: it returns an ordinary
unsupported-service failure, never authentication success or a made-up challenge.
That refusal passes fixtures but has not yet been exercised on the mower; the
next callback timed out. Fresh BLE still reached awake Main with native
connection status2, so another wake request was not justified. Package
provisioning moved to paced BLE rather than depending on that backend session.
No new firmware has been installed; no maps/settings/motion command was sent.

The BLE completion helper is `firmware-research/native_delivery_ble_complete.py`.
Default execution is offline; `--preflight` reads only identity/state/image.
`--execute` can append only a freshly size/SHA/stat-verified reserved package,
create the other three paths only if absent, then read every file through EOF
and close known handles. It performs no login, stage or restart. A lost reply
stops the transfer without replay. Six new flow/prefix/guard tests and the six
existing completion tests passed offline. A coherent30-check run also covered
the PC listener, compiled ARM adapter interoperability and retained-file
activation; three final form checks include the actual Windows qualification
and live byte-verification receipt. Their scope is PC/fixture behavior, not
continuous recording, Wi-Fi delivery or field acceptance.

`native_delivery_retained_install.py` reuses the unchanged qualified installation
sequence with read-only verification of the saved files instead of creating
them again. It preserves the25% threshold, actual idle/disconnected FOTA gate,
ordinary Operator PIN login, fresh image checks, one signed stage/restart,
post-image/stable-minute observation and one retirement. Its separate form binds
the release, completed transfer receipt and exact helper sources. A lost stage
or restart reply is never replayed. The one-use form is consumed. Its observer
failure is preserved separately from the successful independent wake/readback
and retirement. No stage, restart or owner login was replayed.

**November22 Wi-Fi lifetime fix:** returning a failure to the separate backend
registration request closed the native connection after11 public requests.
The data client now leaves that one `4098/0` request unanswered, makes no vendor
authentication response, and closes within25 seconds. Main's public identity,
login-state and128 image hashes passed live in5.84 seconds. The automatic
receiver processes at most one saved file per connection and advances only on
its existing authenticated native ACK. Seventeen current PC/compiled-ARM checks
cover this session, interrupted ACKs, reconnects and receiver restart. The first
actual automatic import contains12 complete stopped samples spanning55.345s;
that is transport evidence, not fresh continuous field-recording acceptance.
The local API now distinguishes accepted/completed connections, an empty source
and the last data-source status so standby can be separated from delivery failure.

The PC receiver runtime now lives in `app/server/collector_runtime.py`. The
original `collector_listener.py` image/plan module is byte-for-byte unchanged
from the sealed firmware release. This fixes the source-coupling issue that
made a PC receive-loop edit block a retained-installer preflight locally, before
hardware contact. Nineteen final receiver/compiled-ARM/release checks passed,
including verification that both unchanged signed packages and exact restore
remain qualified. The app was restarted on the separate runtime and retained
the actual saved log. No new firmware package was generated for this PC change.

Latest [live result and limits](verification/native-file-delivery-live-2026-11-22.json).

### Wi-Fi outage test: verify the control first

Give the owner concrete menu steps whenever requesting a manual action. Husqvarna
documents Bluetooth access to **More â†’ Settings â†’ Automower Connect**, then the
Wi-Fi section and network selection. The archived Android settings screen also
shows a network-selection row. A Wi-Fi-only off switch has not been confirmed on
the current phone. The separate Automower Connect master switch is a module
control; do not describe it as Wi-Fi-only or silently substitute it in the test.
Keep the saved network intact. The outage criterion remains unpassed until an
actual, measured interruption and recovery use a verified control.

Sources: [Husqvarna Wi-Fi setup](https://www.husqvarna.com/uk/support/how-to-connect-your-automower-robotic-lawn-mower-to-wi-fi-ka-70106/),
[Connect module control](https://www.husqvarna.com/uk/support/troubleshooting-mobile-connection-issues-in-automower-robotic-lawn-mowers-ka-70122/).

The next saved-log diagnostic is prepared in
`firmware-research/read_owner_saved_packet.py`. It verifies the exact owner and
all128 installed-image hashes, then reads one existing owner packet through the
same fixed virtual file. It checks the existing authentication tag, preserves
the original gzip, and labels the result as a Bluetooth diagnostic rather than
Wi-Fi delivery. It does not send an ACK, import into app History, authenticate,
change settings, restart or install firmware. Four offline checks, including
the exact compiled ARM adapter, and the default offline example passed. The
November22 physical read subsequently passed with12 complete real mowing
samples and a confirmed logical close. Packet533 was preserved without ACK or
History import. Its different boot identity does not by itself prove an
unexpected reboot. The missing native Wi-Fi reconnect is still unresolved.
Keep the PIN prompt untouched; no chassis opening or Pico is needed.

### Connection-lifecycle diagnostic

Public Wi-Fi status confirms association, but cannot read the backend/socket
state and lease guards that decide whether our upload helper runs. The prepared
`1b130be7` image adds a fixed read-only status structure for those values. The
existing logger, owner keys, TLS flags and network-control code remain unchanged.
The protocol is documented in[the diagnostic contract](440IQ_ONBOARD_LOGGING_PROTOCOL.md#read-only-connection-diagnosis-november22).
Its exact restore is the currently installed`1ba82722` logging image.

The first installation preflight stopped because native state was Operating6
with driver1, despite the mower being nearby. One ordinary cloud Pause command
then received a newer matching cloud report. The subsequent public Bluetooth
preflight independently confirmed Paused5, driver0, error0, Active power,
32% battery, idle/disconnected FOTA and PIN-off; all128 current-image blocks
matched. No physical STOP, wake or local PIN entry was needed. Use this
verified Paused-aware route when its fresh gates pass; it is not evidence that
the physical STOP latch can be bypassed or that every fault can be cleared.
The owner PIN for a new normal Operator installation is still entered only in
the PC's one-use form. No new firmware has been installed in this step.

The first submitted diagnostic form then stopped on the first firmware-hash
reply, before using its PIN, opening files, staging or restarting. A changed
public read measured two valid hash replies at24.137 and30.151 seconds and
matched all128 existing-image blocks with a60-second storage deadline. The
PC host now assigns that existing file deadline to only the fixed fingerprint
requests. Normal status requests, authorization and all firmware bytes remain
unchanged. The first form and failed receipt are consumed and preserved.
The corrected host passes10 owner-transaction/read-guard cases,3 one-use form
cases and2 deadline/scope cases. The unchanged558-byte firmware extension,
fixed worker/loader, exact restore, simulated recovery and actual signed-package
native RSA/staging evidence remain bound to identical bytes. No diagnostic
firmware has been installed yet.
[Prepared diagnostic, measured timeout and evidence limits](verification/logging-network-status-preparation-2026-11-22.json).
The corrected host's next public preflight reached the radio but timed out
opening Main, before identity or hashes. This is a different prerequisite from
the measured hash deadline. No PIN or write was sent. The owner was asked to
check/wake the display using normal controls and leave any PIN prompt untouched.
The replacement PC PIN form is prepared but has not been opened.

The latest ordinary PowerCycle attempt stopped on a public fingerprint timeout
before sending the PIN or restart. A later read-only 128-block sweep matched
the current image and normal stopped/error-free state. The old PIN form is
closed; no restart, firmware or settings write occurred in that attempt.

**Single active capability, November 19:** the owner selected onboard logging
and Wi-Fi delivery into the PC app, with all five field acceptance criteria in
the roadmap required. The current image is `96456a`, correcting two TLS-flag
reads in the earlier `0cf514` native connection-owner helper. Two independent
complete image reads, a stable minute, the unchanged native configuration and
standby classifier, and owned installer retirement passed. The owner confirmed
that the PIN prompt responds, leaving it untouched. Full feature acceptance
remains pending.
The earlier `27ceaa` result had the separate local record-preservation limitation
described below.
A PIN-free Wi-Fi version/identity callback passed earlier;
the owned transfer was then explicitly closed and disconnection verified.
The authenticated saved-log copy now passed without a PIN: 325 bytes from an
existing five-sample stationary file matched exactly. Its immediate cleanup
refused a Connecting state and remains uncertain in the original record. A
separate owned cleanup verified the full C1 image, StopTransfer acknowledgement,
Disconnected state and logout. That transport test started no recording or firmware.
See [saved-log transport evidence](verification/pin-free-saved-log-live-2026-11-19.json).
Continuous logging and automatic upload while mowing remain incomplete; all
five complete feature criteria are still unpassed.

**Owner security boundary, November 21:** continue through read-only diagnostics
and owner-authorized changes, without methods that compromise other software.
Extracted/shared vendor credential use is discontinued. Further management
must use normal owner authorization or this mower's unique owner keys.
The historical Service-key experiments below are evidence, not the current
deployment route. The confirmed wrong TLS-byte bug belongs to our helper.
No Husqvarna security vulnerability is confirmed. Notify the owner first and
then Husqvarna only for a confirmed defect in vendor code; fix our defects here.

The existing owner-signed staging path passed three offline checks on the exact
current `96456a` image: reject an altered signature without touching staging,
verify a complete signed inert package before committing its header, and leave
the header uncommitted after a modeled body-write failure. The embedded public
key matches the owner's key. No private key or vendor credential was loaded.
The native hash/RSA/staging code ran with storage/settings I/O modeled; this
does not establish a live RPC or power-loss result. Ordinary owner activation
is still required. No new package was staged or run.
[Offline route checker](../firmware-research/check_owner_signed_route.py)

**Superseded restart-only plan:** ordinary owner `SystemPower.PowerCycle`, using a PIN
entered only in the PC's masked local form. This standard Operator command
avoids the shared Service key. Its raw argument `3` matches the native
configuration-cycle callers; the field's duration unit is not declared by the
metadata. Ten offline checks passed for native argument/event handling, exact
image checks and one-shot host gates. Four form checks and three public
postcheck checks also passed. The first form fixture was incomplete; that failed
record is retained separately from its corrected fixture's pass.

A fresh public preflight matched all 128 current-image blocks at 62% battery,
Stopped, no error/driver owner, Active and idle FOTA. It sent no PIN or cycle,
and closed normally. The one-use form is prepared. After submission, the helper
will recheck everything, authenticate normally as Operator, and request at most
one PowerCycle. No firmware is supplied/staged and no settings or motion command
is offered. An acknowledgement is not proof of restart; public image/stability
and saved-log observations remain required. The app's `Fota.ApplyUpdate` is a
different command and only accepts the update manager's ready states.
[Preparation and limits](verification/owner-power-cycle-preparation-2026-11-21.json)

**November 21:** the TLS-byte correction is installed and independently verified.
The long package upload lost BLE during rollback readback. A fresh public read
verified native hashes of all three retained source files. A short, separately
claimed completion wrote only the missing 256-byte rollback signature, read it
back completely and verified all four source hashes. The original failed upload
was not relabeled or replayed.

The activation observer also lost BLE. Independent reads matched all 128 target
blocks twice and established a stable minute. Saved logs explain the native
configuration power cycle and a later logged standby/start, using the existing
strict classifier. One identical baseline entry older than the native startup
sequence was reconciled in a separate capture; conflicting or current-window
duplicates remain refused. The original raw listing and failed captures remain
intact. Fresh target verification then retired only the owned installer and
verified public logout/close. Exact `0cf514` rollback files are on the mower.

The next connection test stopped before authentication or any TLS/profile change:
the native Fota connection moved from Not connected to Connecting during its
public fingerprint read. The corrected helper subsequently reached the PC.
A public-only LAN trace verified version, serial, public login state, all four
attempt counters and normal link closure. It sent no credential, challenge,
file, settings, firmware or motion request. Bluetooth readiness was used, so
this is not autonomous field acceptance.

Earlier authenticated-copy attempts timed out before a signature or file copy.
The new trace establishes that the public counter request itself works; those
older failures remain unchanged. Their authentication route used a shared vendor
credential and is discontinued under the owner's new restriction. The next
route must use the mower's previously installed unique owner signing key and
ordinary owner authorization. No production TLS/HMAC, continuous field delivery
or app import is qualified.
[Correction installation and limits](verification/owner-tls-fix-live-2026-11-21.json)

**November 20 diagnostic:** the nearby mower had 82% battery but native
Operating/driver ownership, so the fixed read stopped before authentication.
The unchanged, previously qualified native Pause then returned success; three
snapshots showed Paused/driver 0 and public logout. No physical STOP was needed.

The separate paused-state read matched all 128 current-image blocks and observed
an active collector with no error. Two saved files passed complete double reads
and stable listings: 22 complete samples, with within-file intervals of
5,029â€“5,044 ms. Their source boot identities differ; this is not a continuous
field run. The reader stopped on a repeated path during the third final listing,
and its trace-metadata limit was reached. The third file is not accepted.
Public logout and close passed despite the partial result.

Socket 1 was disconnected with TLS enabled. A bounded test temporarily turned
TLS off through the native
collector and observed 28 recording cycles, but the 150-second listener still
received no accepted connection or file. TLS off was therefore insufficient;
there is another blocker. Cleanup verified socket disconnection, TLS on, the
exact original profile, all 12 record fields, unchanged vendor host, resumed
logging and public logout/close. No firmware, restart, PIN or motion was sent.
Trace metadata overflowed; this is not a complete packet trace.

A separate public read found Wi-Fi enabled, connected and owned by the operator,
with RSSI -49 dBm. Getter-only recordings then verified the expected IP,
socket availability/readiness and three independent TLS/external flag samples.
The full snapshot copied 15 records but exhausted its PC exchange budget during
cleanup. A separately claimed recovery verified the original profile, settings,
host, TLS, logging resume and public close. The narrower three-record flag test
also completed its own exact cleanup. The original failed result is preserved.

**Root cause found:** the helper reads context offset `0xDB` at two sites.
Native `Network.GetTlsEnabled` reads `0xD9`; `0xDB` instead belongs to
`Network.GetAvailableExternal`, which the live mower reports true. Thus our
helper refuses an externally available socket, independent of its TLS flag.
The earlier observation's claim that the live TLS getter explained the guard
was incorrect. The exact native getter/guard regression now reproduces that
mistake and checks a two-byte correction, with all other refusal and lease
cleanup behavior retained. The correction is **offline only, not installed**.
Its image transform is `prepare_logging_owner_tls.py`; the archived C helper
and old evidence stay intact. Raw LAN transport would still earn no TLS/HMAC
or full feature acceptance.
[Observed collector/TLS state](verification/native-collector-tls-observation-2026-11-20.json),
[temporary TLS trial and cleanup](verification/native-collector-tls-trial-live-2026-11-20.json),
[socket snapshot and corrected ABI](verification/native-socket-flag-diagnosis-2026-11-20.json).

**November 19 installation result:** the owner candidate and exact rollback were
uploaded and read back. The diagnostic was activated once. Bluetooth dropped
after the logged native configuration/power-cycle request. An independent public
capture verified all 128 target blocks, a stable minute and the unchanged native
two-start configuration-cycle classifier. A separate fresh 128-block verification
then cleared only its owned installer and verified public logout/close. The
original failed driver bytes remain unchanged.

The subsequent autonomous listener received no mower connection in 150 seconds.
No Wi-Fi authentication or file transfer occurred. Its cause is unresolved;
collector state, backend state and the socket's TLS flag need fresh readings.
The next guarded Service read stopped before authentication at 24% battery,
below the agreed 25% floor. The latest public state is Stopped, error 0, driver 0
and Require PIN off. The owner was asked to recharge. No new firmware change is
chosen before these observations, and the installed cycle correction has no
newly saved-log acceptance yet.
[Current image and connection evidence](verification/native-network-owner-live-2026-11-19.json)

**First native telemetry saved, November 19:** the fixed 1,483-byte profile and
channel-8 cache update passed. An ordinary restart passed a stable minute and
all 128 firmware fingerprints without PIN entry or Pico. All 12 persisted
collector records then matched the intended fields. A 385-byte gzip file
matched two readbacks and contained four complete samples of all 14 getters
plus the maintenance receipt, 5,030â€“5,031 ms apart.

The receipt's cycle counter stayed zero although native debug reported four
cycles. The helper reads the wrong context offset (`0xBF0`); the native total
cycle count is at `0xE30`. The decoder correctly reports repeated identities.
Periodic flushing and continuity are **not verified**. The recorded native
request role is Advanced (3), which permits a bounded native-network probe
before choosing the autonomous connection design. The intended 64-file limit
still needs measurement; this stopped-state file is not a field mowing test.
[Live evidence](verification/logging-collector-live-2026-11-19.json),
[earlier offline checks](verification/logging-collector-offline-2026-11-19.json).

**Native connection lifetime:** a fixed collector program connected socket 1
to the PC without changing the configured vendor host. The PC-initiated Main
handshake then read and durably saved the independently verified 325-byte
reference log under Service authentication. That connection closed before
cleanup finished. Another attempt closed during the file read, before logout.
A public-only trace also closed after 1.525 seconds and two status reads; it
logged an explicit native socket-disconnect request. Logout is not established
as the cause. Connection ownership and release remain unresolved.

The first trace stopped on a host enum-width mistake after replacing its own
profile, before enabling logs or connecting. The corrected trace checked the
declared one-byte enum, recovered that exact profile first, paired logging
enable/disable, and verified the original profile, resumed recording, all 12
record fields and public close afterward. No firmware or movement command ran.
The raw LAN link authenticates the PC to the mower; it has no TLS or mutual
device authentication. These stopped tests earn no full field/app acceptance.
[Connection and failure evidence](verification/native-network-lifetime-2026-11-19.json)

The installation's close wrapper overwrote the earlier startup-zero-battery
failure record. Its old digest, error, activation ownership and independent
image/startup observations remain; exact overwritten bytes are preserved.
No original bytes were reconstructed, and no stage/reset/clear was repeated.
Finalization records this limitation and requires a separate current full-image,
state, counters and public-close check. The later provisioning attempt stopped
before authentication on a missing host record field; its source and result
are preserved. The corrected entry point and separately claimed transaction
passed. These host failures earn no feature acceptance.

Before configuration, the native inventory captured 133 fixed reads and two identical sweeps
of all 12 collector settings records. Channels 8/9 are unused. The scheduler
heap has 800 bytes free and the external heap has 3,914,920 bytes free. All
four usable backends already have vendor hosts; the fifth backend did not
supply host/socket configuration. Ten unavailable/refused reads are retained.
No collector setting, acquisition or network configuration was changed.
[Support image and inventory](verification/logging-support-inventory-live-2026-11-19.json)

The next bounded step is to qualify native connection ownership and release,
then correct the cycle reference and integrate sustained recording/delivery.
An inactive vendor backend is not established as spare. The
radio model declares TCP auxiliary interfaces and a protected server toggle;
two connect-only checks of candidate ports 11032/11033 timed out. This does
not establish whether another listener exists. Other feature work stays on hold.
See the [completion review and proposed acceptance](440IQ_FEATURE_ROADMAP.md#completion-review-and-stopping-point-november-19)
and [connection evidence](verification/c1-wifi-identity-and-close-live-2026-11-19.json).
The dated entries below preserve earlier states; they are not the current task.

**Cache recovery verified, November19:**16 obsolete signed owner-upload files
were backed up, matched to fresh native hashes and removed once. Independent
root enumeration confirms all16 absent and all8 protected accepted/C1 files
present. Used space fell2,153,736 bytes to7,989,813; the fresh free-block count
is10. All128 baseline blocks matched before removal. No firmware, PIN,
authentication, settings, movement, format or manual GC command was sent.
The next install requires a new claim/source scope; earlier failed drivers
remain consumed. Ten blocks do not establish a future upload threshold.
[Verified cache recovery](verification/owner-cache-headroom-live-2026-11-19.json)

**Storage investigation, November19:** a public128-byte read captured its
complete matching reply after the host had timed out; the inter-notification
gap was14.69s. A separate512-byte read verified the complete266,240-byte cached
package, EOF and close, without authentication. No reply in that successful
run took more than one second, so it does not establish the delay's cause.
The separately claimed installer then stopped on a10s directory-listing wait,
before authentication/staging; public role0 was verified at close.

Fresh state is Active/Stopped, error0, driver0, PIN-off at54%, with4 free blocks
and10,128,846 used bytes. Installation attempts are held while a fixed16-file
obsolete owner-cache cleanup is checked against signed local backups. The
current accepted and C1 package pairs are excluded by fixed names.
[Reply/storage evidence](verification/storage-reply-delay-live-2026-11-19.json)

**Cached diagnostic stopped before staging, November19:** current PIN-off,
Stopped/error0/driver0 state and all128 baseline blocks passed. The cached
package readback then timed out after50,688 of266,240 bytes using512-byte reads.
The read handle closed and logout was sent; no installer or restart was sent.
The consumed driver will not replay. A separate public128-byte read is testing
transfer reliability and recording notification/decoder evidence. It uses no
authentication, firmware, settings or motion command.
[Prestage stop](verification/cached-c1-readback-stop-2026-11-19.json)

**PIN-off verified, November19:** the owner saved Require PIN code off. A new
normal restart preserved it without keypad input: one Main start,12 stable
checks,128 matching fingerprints before and after, current authentication
counters unchanged and all links closed. A local recording interruption was
corrected before this separate control; its original failed record is retained.
The next step is a new cached C1 diagnostic/exact-restore experiment. Continuous
logging and Wi-Fi upload remain unqualified.
[PIN-off startup evidence](verification/pin-off-startup-live-2026-11-19.json)

**Startup baseline, November19:** one ordinary restart passed with prompt
physical Bluetooth reconnection: one Main start, a fresh stable minute and128
matching before/after image fingerprints. The old connection is not reused
after reset. No PIN, firmware, settings or motion command was sent. This
observer is the basis for the next separate radio/collector installation test.

The qualified flash installer requires the native Require PIN setting off.
The owner has now saved that setting; the newer control above verifies its
persistence. Its official setter4736/2 requires Operator/Advanced access.
Service authentication itself needs no PIN.
Continuous telemetry and authenticated Wi-Fi upload remain unqualified.
[Startup evidence](verification/physical-reconnect-startup-live-2026-11-19.json)

**November19:** native Debug log saving passed after storage rescue. One
`SaveLog(0)` produced a newly nonempty closed gzip file, verified against a
fresh directory snapshot and read back completely:2,081 compressed bytes,
9,763 decoded bytes and140 lines. The captured file contains no storage-full
error. Native state stayed Active/Stopped, error0, driver0 at72%; PIN protection
and the current authentication counters remained unchanged. All128 baseline
blocks matched before the save. No PIN/authentication, firmware, reset, removal,
settings or motion request was used.

The helper now observes current counters rather than requiring yesterday's
value. It also takes a fresh directory baseline and gives no startup credit
from the earlier control's stable minute. The old failed records remain intact.
Continuous telemetry and Wi-Fi upload are still unqualified; a fresh ordinary
startup control is next.
[Verified native persistence](verification/native-log-persistence-live-2026-11-19.json)

**Current dependency, November18:** the post-cleanup log-save control has not
sent a SaveLog command. Its first attachment timed out; a read-only reconnect
then verified identity and an acknowledged KeepAlive, but Main still reported
Standby4 (79%, Stopped, error0, driver0, public role0, PIN enabled). The Active1
gate remains unchanged. The owner was asked to wake only the display and leave
any PIN prompt untouched. No reboot, firmware or removal is queued for retry.
[Standby observation](verification/post-cleanup-log-save-standby-2026-11-18.json)

**Storage rescue, November18:** the inventory found8.7MB of unique owner-uploaded
test packages/signatures. Eight obsolete files were matched to signed local
backups and removed. A fresh read-only inventory verified their absence;
used storage fell by953,160 bytes and free blocks increased from1 to4. No map,
settings, current recovery package, firmware, PIN or movement command was
changed. A distinct normal log-save control is testing whether writes recover.
Future upload tooling needs a storage/headroom check and verified cleanup of
obsolete owned packages; successful upload must not leave unlimited packages.
[Cleanup evidence](verification/owner-upload-storage-cleanup-live-2026-11-18.json)

**Storage blocker, November18:** native logs report `SPIFFS_ERR_FULL` during
log/settings/temp-file creation. Volume0 has only1 free flash block and6,882
deleted pages despite nominal unused capacity and enabled automatic GC. A
single normal public `SaveLog(0)` was queued but produced no fresh closed file.
Further installer/upload writes are deferred while storage is inventoried and
cleanup targets can be backed up and identified. No map, setting or file was
deleted; no format or manual GC ran. This is an observed storage failure,
not yet a proven explanation for the older startup/manual-action bugs.
[Storage evidence](verification/native-log-save-storage-full-live-2026-11-18.json)

**Ordinary restart control, November18:** management login, one ordinary restart
and a minute of live native logs worked without local PIN entry or Pico.
All128 firmware blocks matched before and afterward;335 log messages were
captured with no overflow and logging was disabled afterward. PIN protection
remained enabled. The saved file directory yielded no newer closed log, so
startup classification remains incomplete. Public file-logger buffer/save
behavior is the next check; no further restart or firmware installation is
admitted by this result. Continuous logging and Wi-Fi upload remain unqualified.
[Restart control evidence](verification/ordinary-restart-control-live-2026-11-18.json)

**Later November18:** fixed Service login/logout passed without local PIN entry,
Pico, firmware, reset or motion. The full baseline matched and the PIN preference
and remaining-attempt counters were unchanged. This qualifies management
authentication only. Ordinary-restart logging is the next control; continuous
onboard logging and Wi-Fi upload remain unqualified.
[Service login evidence](verification/service-login-live-2026-11-18.json)

**November18 update:** native Bluetooth is reachable and the exact baseline
matched all128 blocks. The public Service challenge returned36 bytes/key2 in
1.371 seconds without a PIN or signature. The strict diagnostic remains partial:
Logout returned result1 on this unsigned session, its logical close was
acknowledged, and the subsequent public state read timed out. Service
login/logout and startup observation remain the next management checks. No
firmware was installed or restarted. Continuous onboard logging and Wi-Fi upload
remain unqualified.
[Challenge evidence](verification/native-auth-challenge-live-2026-11-18.json)

**Current status, November15:** the exact baseline is restored and our pending
restore marker was cleared for recovery. The extra startup remains unexplained.
Fixed public logging reads and native Bluetooth log captures passed
without PIN, Pico or firmware changes. Fast logical Main attachment enabled
logging in314ms on an established Bluetooth transport. The chassis can remain
closed for this investigation. An ordinary restart capture stopped at a
Service challenge timeout before any restart or signature. Public closed-log
and power reads succeeded afterward. A direct-parser challenge-only comparison
is prepared; its preflight stopped at24% before any challenge, below the owner's
25% minimum. Recharge is the current dependency. Actual early-boot capture
remains unrun. See the [closed-chassis diagnostics](verification/closed-chassis-bluetooth-diagnostics-2026-11-15.json).
Continuous onboard logging and Wi-Fi upload remain unqualified. See the
[fast attachment result](verification/early-protocol-log-attach-live-2026-11-15.json),
[live log result](verification/native-protocol-log-capture-live-2026-11-15.json)
and [verified cleanup](verification/native-autofota-baseline-cleanup-live-2026-11-15.json).
The dated sections below preserve the earlier experiments and their limits.

November 4, 2026. **Offline components are implemented and checked. No logger is
installed on the mower.** It continued normal mowing during this work. No
Bluetooth connection, update check, host change, upload, restart or movement
command was sent. No LAN receiver was started; HTTP tests used temporary
loopback sockets and synthetic observations.

Existing native logs contain position, tilt and speed. The inspected file has
timing gaps and lacks measured blade and wheel feedback. See the
[native collector capture](440IQ_NATIVE_COLLECTOR.md).

On November 5, a temporary authenticated status extension confirmed that
generic channels 8 and 9 are unused and idle. The test ended with an exact
baseline restore. The channel 8 settings change and rollback then survived
their restarts. The corrected finite trial saved 12 complete stationary
samples using the existing native collector. The compressed file matched
byte for byte after the baseline firmware was restored. See the
[collector trial](440IQ_NATIVE_COLLECTOR.md#finite-recording-test).

## Intended behavior

Record measurements on the mower while it travels beyond PC Bluetooth or Wi-Fi
range. Keep a bounded local journal and upload complete records when the PC is
reachable. A PC outage, network retry or lost acknowledgement must not stall
mowing, create duplicate observations or hide missing records.

The collector is observational. Terrain calibration, cutting footprints,
navigation, recovery policy and dead reckoning are separate qualifications.
An edited work-area polygon must not erase history for the same ground.

## Implemented components and limits

| Component | Checked behavior | Remaining dependency |
| --- | --- | --- |
| Freestanding C ring | Caller-owned storage; sequence/session identity; bounded overflow; CRC; clock checks; offered-range retirement | Native scheduled task, sensor calls, RAM reservation and CPU budget |
| C segment scanner | Fixed header/record/footer layout; incremental CRC; ordered records; verified closing counters | Native file operations, durable flush/close, storage capacity and wear budget |
| Python segment recovery | Complete prefix only after a torn write; no skipping over corruption; uncertain final counters remain explicit | Physical storage power-loss qualification |
| Authenticated upload protocol | C encoder and ACK check match the PC's HMAC-SHA256 protocol on ARM; pending bytes survive a lost ACK | Native TLS client, network binding and provisioning |
| SQLite receiver | Durable transaction before ACK; duplicates idempotent; conflicting bytes rejected; selected-mower status and raw export in the app | Native client interoperability |
| EPOS frame matching | Selected-mower frame agreement with a verified map registration; same-origin history matches again after area edits and re-registration | Native origin capture, pose quality and calibrated map layers |
| HTTP server | Explicit Windows provisioning; data-only upload; fixed request size; four workers; loopback TLS with duplicate-safe restart | Mower TLS interoperability and LAN deployment |

Terrain and Coverage show saved onboard uploads separately from the Bluetooth
sensor reader. The companion reads the receiver database without write access
and exports raw records for the selected mower. The onboard database has its own
quota and export. Companion backup and cleanup flows cover their existing data
sources. The app reports which saved records match the latest verified EPOS
frame. Records stay intact if registration becomes stale or the origin moves.
[Frame verification](verification/onboard-frame-2026-11-06.json),
[Bluetooth sensor reader](440IQ_NATIVE_TELEMETRY.md)

In **History â†’ Sensor and health charts**, choose **Onboard Wi-Fi uploads**
to inspect roll, pitch, reported slope and signed wheel speeds. The view lists
up to 30 recent boot sessions and shows up to 512 records per boot. It plots
elapsed time within the displayed window and uses record order when the clock
range exceeds the chart's numeric precision. The reading inspector preserves
the exact boot tick, sequence and first PC receipt as separate values.

Dashed markers and breaks show unreceived sequence slots. Late arrivals
fill those gaps on refresh. The source loss counter and the slots after the
latest record through its reported next sequence are shown separately.
The chart displays authenticated raw readings for inspection. Position,
terrain and cutting qualification use their own evidence checks.
[Onboard History verification](verification/onboard-history-timeline-2026-11-10.json)

**Sampling in this boot window** shows the median and slowest interval and the
longest stretch of consecutive readings. It uses adjacent displayed records
with consecutive sequences and boot ticks advancing by at most 180 seconds.
Missing sequences between displayed readings, clock breaks and longer gaps
between consecutive sequences are counted separately. Leading and trailing
missing slots are shown by the chart and source-counter summary. The 180-second
cutoff comes from the chart and map layers use their own quality checks.
[Sampling summary verification](verification/onboard-sampling-summary-2026-11-10.json)

Code: [C core](../firmware-research/onboard_logger/logger.c),
[C journal](../firmware-research/onboard_logger/journal.c),
[wire protocol](../app/server/onboard_protocol.py),
[recovery reference](../app/server/onboard_journal.py),
[receiver](../app/server/onboard_receiver.py) and
[store](../app/server/onboard_store.py).
The [wire and journal specification](440IQ_ONBOARD_LOGGING_PROTOCOL.md) defines
the bytes and retirement rules.

## PC receiver

The companion and the TLS receiver run as separate processes. The receiver
binds an explicit private IPv4 address and port. The selected mower and its
generated device identity share a Windows current-user DPAPI profile. A
certificate change fails startup until the profile and mower pin are provisioned
together. The setup command prints the endpoint, device ID and certificate
fingerprint. The device key remains in the protected profile.

Place `receiver-cert.pem` and `receiver-key.pem` in `app/private/onboard` with
an IP subject alternative name for the chosen receiver address. The November 6
qualification used localhost and a temporary certificate. For that local setup,
run from `app` with the exact mower ID selected in the companion.

```powershell
.\server\.venv\Scripts\python.exe -m server.onboard_host configure --mower-id '<selected mower ID>' --bind 127.0.0.1 --port 44025
.\server\.venv\Scripts\python.exe -m server.onboard_host serve
```

An explicit `serve` starts the receiver. The companion reads
`app/private/onboard/received.sqlite3` when present. A native uploader still
needs its own provisioning and LAN qualification.

## Exact firmware findings

All native analysis uses the retained accepted Main archive
`40.16_Main-App-P21NA_112.3`, full image SHA-256
`0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45`,
and metadata SHA-256
`02854e2f6a71734f86e19d0a6849434e6bc3e3fe7ef35f8717ed7166df9753b6`.
This is not a fresh identity/version read from the currently mowing mower.

The pinned [binding inspector](../firmware-research/onboard_logger/inspect_bindings.py)
locates unique candidate dispatch records for the relevant getters and file/
network methods. It checks the unchanged native heap adapter and socket lookup
in isolated CPU fixtures. No scheduler or peripheral environment is emulated.

| Finding | Consequence |
| --- | --- |
| `Scheduler.GetHeapStats` wrapper `0x0819d530` calls `0x08036c38` with three u32 output pointers | Isolated ABI checked. A stopped, authenticated Bluetooth session measured **83,968 total bytes**, 744 free and 744 minimum ever free. |
| Heap counters are read through global `0x20009698` | The scheduler count is separate from the external heap. The same [capacity trial](verification/native-collector-capacity-2026-11-05.json) measured 3,640,904 external heap bytes free and seven free command-file links. |
| Application ends at `0x081af80e`; 329,458 bytes before the footer are erased | This is unused flash, not permission to reserve RAM or an installation hook. |
| Network proxy lookup `0x08087ea8` resolves sockets 0â€“7 to 220-byte contexts starting at `0xc06e1008` | These contexts are in external-memory address space. Its capacity/free space is not established. |
| Generic `Network.GetNumberOfSockets` returns 11; this proxy rejects 8, 9 and 10 | The generic count does not establish three usable spare Wi-Fi sockets. All eight named IDs have vendor backend roles. |
| `Network.ConnectToHost` wrapper registers a callback through `0x0808734a`, then calls `0x0808730c` | Blind reuse could overwrite an existing vendor callback. Socket ownership and multiplexing must be understood first. |
| File open candidate `0x08051c36`, close `0x08051c48`, write `0x08051cce â†’ 0x08052934` | Source paths and call sites establish candidates; full ABI, task/lock context, durable commit and worst-case blocking time remain unqualified. |

The native stack-size metadata uses **words**, not bytes. A scheduler task hook
must preserve native priorities, lock ordering and watchdog service. A slow file
or network operation must never execute in a motor/sensor callback or ISR.

The existing FOTA tunnel is not a standby telemetry service. Opening its
qualified route still requires BLE setup and an update-check lifecycle.
[Existing transport findings](440IQ_TELEMETRY_TRANSPORT.md) and the
[firmware installation protocol](440IQ_WIFI_FIRMWARE_PROTOCOL.md) remain the
authority for that separate path. This work neither repurposes it nor broadens
the fixed diagnostic/restore installer.

## Resource and data rules

The ring has a compile-time ceiling of 1,024 records, not a selected allocation.
Each record is 96 bytes. On ARM the ring state is 72 bytes; one journal scanner
is 120 bytes. Upload requests carry at most 128 records. A native client can use
smaller batches. Stack observation in the isolated component test is not a
complete native task/TLS/file-system stack budget.

At 1 sample/second, raw records alone consume 8,294,400 bytes/day. Neither that
cadence nor any storage quota has been selected for the mower. Measure native
getter cost, position/sensor lag, free volume space and write amplification
before choosing sampling, flush, retention and reconnect budgets.

The eventual driver must use a fixed namespace, explicit quota and bounded
segments. It must never format a volume or delete vendor maps/settings/logs.
When space is exhausted, the policy must report loss and preserve mower
operation. CRC does not make queued writes durable. A source file can be
retired only after verified durable PC acceptance of every retained record;
after an ambiguous ACK, retain and resend it. Losing a local ACK checkpoint
should cause a harmless duplicate upload, not data deletion.

Frame identity is independent of a map polygon revision. Until an origin/frame
registry is verified, **all uploaded coordinates remain unmapped**, including
nonzero frame IDs. Boot-relative acquisition clocks and UTC receipt clocks stay
separate. No raw observation receives terrain qualification or cutting credit.

## Verification

- C host checks use AddressSanitizer/UndefinedBehaviorSanitizer and warnings as
  errors; GCC also builds a freestanding Cortex-M4/Thumb object without libc.
- Independent Python decoding accepts the C-generated record and sealed segment.
- The ARM campaign executes 600 deterministic queue operations, checks AAPCS
  preservation and allowed memory writes, then checks journal validation. Each
  function call uses a fresh Cortex-M4 emulator with test RAM retained.
- Python tests cover authenticated bytes/ACKs, unknown flags, loss/reordering,
  reboot-session clocks, truncated/corrupt journal tails, SQLite reopen, injected
  pre-commit failure, quota rollback, bounded duplicate bookkeeping and HTTP
  routing/worker placement. The truncation test tries all 913 byte boundaries
  of an eight-record segment, including rejected incomplete headers.

Retained failures include the initial corrupt-head ring test, unbounded retry
bookkeeping, premature mapping status and TLS handshake placement. An earlier
reused-emulator campaign skipped a return-value instruction inconsistently;
that mode remains failed/unresolved and earns no credit. A later journal model
failed because its fixture omitted `.rodata`; the builder now includes it and
refuses uninitialized `.data`/`.bss` requirements. Neither failed experiment was
an installed firmware failure.

See [the verification record](verification/onboard-logging-offline-2026-11-04.json)
for exact source and evidence hashes. This is component evidence, not device,
network-range, power-loss, timing or normal-mowing acceptance.

## Next qualification

The stationary two-file test saved 24 complete native samples across a
30-second PC Bluetooth disconnect. Both files passed full readback and the
sample clock stayed continuous across the split. This qualifies a finite
recording using one requested flush. Longer retention and sampling during
mowing need separate tests.
[Native collector qualification](440IQ_NATIVE_COLLECTOR.md#continuous-recording-and-wi-fi)

One closed file also passed a native service-authenticated Wi-Fi read and
durable PC storage. That test used Bluetooth to open a temporary update
connection. Whole-lawn collection needs a dedicated upload path and checks
during mowing, charging, Wi-Fi loss and reboot.
[Saved-log transfer qualification](440IQ_TELEMETRY_TRANSPORT.md#saved-log-over-a-native-wi-fi-login)

On November 6, the standalone ARM sender matched the Python protocol for
packets from one to 128 records. It rejected altered, truncated and unrelated
ACKs. A saved eight-record journal fixture was resent over pinned localhost
TLS after the receiver restarted on the same port. The database retained one
copy of each record and the ARM sender accepted the exact ACK.

The first hash binding reached shared CRC register `0x40023008` during isolated
native execution. The accepted sender instead uses a private software SHA-256
context. The compiled ARM path used 496 bytes of stack in the fixture, with a
164-byte pending state and up to 12,432 bytes of caller-owned packet storage.
These measurements cover framing and hashing. A native task budget also needs
the file and TLS paths. [Upload verification](verification/onboard-upload-arm-2026-11-06.json)

The exact WifiBle metadata declares TCP auxiliary serial interface IDs 7 and 8.
These are internal interface IDs. The Advanced `Tcp` controls `4584/0â€“2` expose
only global server enable, status and restart. The model's `Tcp.c` messages
describe socket bind, listen and accept operations. Binding an authenticated
data-only endpoint to one auxiliary interface requires the radio executable or
other verified evidence of its routing and access controls. The named Wi-Fi
backend roles visible from Main retain their vendor ownership.

### Radio access with the case closed

On November 6, a public Bluetooth read matched Main 112.3 and WifiBle 112.1.
The mower reported Stopped, 44% battery, normal Wi-Fi association and idle
FOTA. The package-version and offered-version fields were empty. A second
read copied one closed WifiBle log and closed both links and file handles.
The log recorded socket activity and left auxiliary listener state unresolved.
All 128 Main fingerprints also matched the archive used for the analysis.
The initial status attempt timed out at link setup. The successful attempt
used uncached Bluetooth services and waited five seconds after subscribing.

The exact Main image controls radio upgrade and reset through PC12 and PJ15.
Isolated execution verified the three timed upgrade transitions and a separate
normal restart. Releasing the upgrade signal and reaching Idle produced no
normal reset pulse. The `preventRestart` flag suppressed a requested restart
in the fixture. A future diagnostic needs an explicit local restart on every
exit path, even after the PC loses Bluetooth.

The native radio adapter uses UART port 0. The Main initializer selected UART4
at 460,800 baud with DMA in the fixture. The native close cleared the UART's
DMA request bits. The baud setup at 115,200 enabled the receive interrupt and
preserved the earlier interrupt bits. A polling probe needs exclusive access
and explicit isolation from UART interrupts, followed by the native reopen.
These checks executed exact Main routines with synthetic register state.
[STM32F469 reference manual](https://www.st.com/resource/en/reference_manual/rm0386-stm32f469xx-and-stm32f479xx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf)

The ARM probe component emits one `SYNC` and one `GET_SECURITY_INFO` request.
It limits input to 1,024 bytes, checks the ROM reply and chip ID, and exposes
the returned security flags. The byte-level checks cover fragmented and
malformed replies, a refusal, timeouts and a simulated stub response. The live
radio's protection mode still needs measurement.
[ESP32-S3 ROM protocol](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/advanced-topics/serial-protocol.html)

[Radio investigation evidence](verification/wifi-radio-boot-2026-11-06.json)

### UART4 handoff

The handoff checks that UART4 is idle, then claims the radio's IPort entry
`0x22`. During the exchange it masks interrupts for UART4 and its two DMA
streams. It reuses the driver's fixed SRAM buffers with DMA1 stream 2 for
receive and stream 4 for transmit, both on channel 4. The probe switches to 115,200 baud, sends only
the two ROM requests, and ends the exchange within 400 ms when stepped on time.
The controller has no flash-programming command.

On completion, STOP loss, I/O error or timeout, the controller selects normal
boot and holds the radio in reset while DMA stops. It runs the exact Main UART
reopen and checks the stock baud, RX ring and DMA state before releasing reset.
If DMA stays enabled or the reopen check fails, it leaves the link closed for
recovery. On an observed ownership change, it stops writing registers.

The ARM fixture exercised these paths with modeled peripherals and ran the
archived IPort read and write handlers against the closed port. The stock
reopen used the real baud, pin and DMA setup code with modeled clocks and
isolated RTOS and logging calls.
[Handoff evidence](verification/wifi-uart-handoff-2026-11-06.json)

The diagnostic launcher needs to prove that its calls cannot race stock
LinkManager port I/O or the WifiBle event handler. The native GTM queue lookup
`0x08036c54` resolves the LinkManager callback `0x08046f2d` and WifiBle callback
`0x0817d571` at runtime. The stock task getters require Advanced login. Use a
guarded launcher that verifies this task ownership before claiming UART4, can
finish locally through Bluetooth loss, and has a matched, verified restore.
Then run one owner-confirmed stopped-state trial with the case closed. The
physical ROM response, dedicated Wi-Fi transport and logging during mowing
remain unverified.

### Ownership diagnostic packages

The signed ownership diagnostic and exact restore pair are prepared for a
closed-case test. Each worker is 266,240 bytes and uses the qualified sector
5/23 layout. The restore returns the complete Main image to the owner-enabled
baseline hash `0ec50048â€¦8ba45`. Both signatures were checked locally against the
installed owner public key.
[Package and verification receipt](verification/radio-ownership-packages-2026-11-06.json)

This first diagnostic reads the actual GTM task queues and the UART4, DMA,
interrupt and radio-pin state. It takes two observations and reports whether
the LinkManager, WifiBle, UART polling and default callbacks share a task queue.
A busy port or different task queues remain visible in the result. The radio
takeover depends on this result.

The temporary extension admits one reserved task index `0x524d5501` through
`Scheduler.GetTaskInformation` (`4512/2`) for an authenticated Service session.
Its 136-byte response has a fixed schema and fixed addresses. Other task
indices retain the native access policy, and Advanced calls retain the native
handler. The diagnostic adds no task, heap allocation or writable radio command.

Preparation passed 15 native policy, snapshot and flash-worker checks, eight
host and native-loader checks, and 15 recovery fault cases. Snapshot execution
allowed stores only to its stack in the ARM fixture. Native task lookup ran
against both shared and distinct modeled queues. The stalled initial host
check is preserved privately. Its traceback identified a restricted local
socket used by Python's Windows event loop, and the full host suite passed
with local socket access.

The tools are `prepare_radio_ownership.py`, `radio_ownership_trial.py`,
`test_radio_ownership.py` and `test_radio_ownership_host.py` under
`firmware-research`. Prepared files, keys, signatures, failed attempts and
source/proof seals stay under excluded private storage. The trial script
defaults to offline metadata validation.

The live sequence requires owner authorization, the assembled mower in its
safe space, a detached Pico and at least 25% battery. For a mower reachable
over Bluetooth, the host can confirm its existing native Stopped state and
keep it awake with `SystemPower.KeepAlive`. The host checks the exact firmware
and current power, STOP, PIN and update state before the install. Both
installations require full image verification and installer retirement. If the
diagnostic reboot leaves the mower Paused, the host returns
`PHYSICAL_STOP_REQUIRED_BEFORE_EXACT_RESTORE` before claiming the restore.

The November 7 trial completed without a manual STOP, wake or PIN request.
Both snapshots resolved LinkManager, WifiBle, UART polling and the default
callback to one task queue and showed UART4 ready at its stock baud rate. All
128 flash block fingerprints matched the restored baseline, and the installer
was retired. This qualifies the live ownership observation for the scheduled
radio handoff.
[Live ownership and restore receipt](verification/radio-ownership-live-2026-11-07.json)

### Scheduled radio probe

The temporary signed diagnostic runs the ROM exchange from the existing 1 ms
UART timer. It checks that the timer dispatcher, LinkManager and WifiBle share
a task queue before taking ownership. It checks for a free heap block before
allocating the 96-byte context because the native allocator stalls on failure.

An authenticated Service call to `WifiBle.FwUpgrade` (`6154/5`) arms the probe
once. `Scheduler.GetTaskInformation` (`4512/2`) at index `0x524d5502` returns the
48-byte report. The timer reopens the stock radio without a PC connection. If
DMA or the reopen check prevents recovery and the mower remains Stopped and
awake, the timer requests a normal Main restart.

The emulator exercised a valid ROM reply, a timeout, loss of STOP, a stuck
DMA stream and three cases that prevent UART takeover. Both signed workers
passed the offline image, host and recovery checks. On November 7 the live
Bluetooth preflight reached the assembled mower in Stopped at 24%, then 23%.
The 25% minimum for the probe and both installs ended that attempt at preflight.
[Preparation and live readiness receipt](verification/radio-probe-preparation-2026-11-07.json)

### November 8 live radio probe

The owner pressed STOP, and Bluetooth confirmed Stopped at 80%. The case
was closed and the Pico detached. The host verified both signed packages
and their signatures, installed the diagnostic, and armed one ROM probe.

The probe reported a UART I/O fault while waiting for SYNC, with 117 bytes
counted and a terminal report 553 ms after arming. The stock UART reopened
and Bluetooth returned before the exact Main restore. The restore matched
all 128 baseline block fingerprints and retired its installer. The ESP32-S3
security configuration remains unknown.
[Live probe and exact restore receipt](verification/radio-probe-live-2026-11-08.json)

The probe enables UART transmit DMA requests before it enables the TX stream.
The archived ARM build reproduced the live report when the fixture injected
a TX FIFO error at that transition. The physical fault flag remains unknown.
For the next candidate, enable the stream before the request and capture
UART and DMA status before returning the radio to stock operation.
[STMicroelectronics AN4031, section 4.3](https://www.st.com/resource/en/application_note/dm00046011.pdf)

### Corrected transmit sequence

The corrected probe enables the TX DMA stream before it allows UART4 to
request bytes. This applies to both SYNC and GET_SECURITY_INFO. On a UART
I/O fault, it saves the phase, UART status, DMA flags, remaining byte counts
and stream enable bits before restoring the stock radio. The fixed Service
result index `0x524d5503` returns the 76-byte schema 2 report.

The ordering check failed on the archived build and passed on the corrected
build. The emulator verified both ROM commands, the fault snapshot and stock
reopen. The matched install and restore passed the native worker, host and
recovery checks and were signed locally. The prior attempt and its exact
restore are preserved in commit `985ab09` and the original trial directory.
[Corrected probe preparation](verification/radio-probe-v2-preparation-2026-11-09.json)

On November 9 the assembled mower was already Stopped at 75%. The corrected
probe counted 117 bytes and reached its SYNC deadline 911 ms after arming.
It reported no UART I/O fault. The stock UART and Bluetooth returned, then
the exact restore matched all 128 baseline block fingerprints and retired
the installer. The ROM security settings remain unknown.
[Corrected live probe and restore](verification/radio-probe-v2-live-2026-11-09.json)

Both live attempts counted 117 bytes. The next probe should capture a bounded
receive prefix and the TX DMA remaining count and UART completion status at
the deadline. The boot message can identify download mode, while the TX state
can show whether the command finished transmitting.
[ESP32-S3 boot log](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/advanced-topics/boot-mode-selection.html#boot-log)

### Deadline capture

The deadline diagnostic preserves the preceding probe's reset timing and
two fixed ROM commands. At timeout it saves the UART status, DMA counts
and flags, the number of transmissions started and the receive count before
the first transmission. It copies up to 128 bytes received after ROM UART
setup into private diagnostic storage before reopening the stock UART.
The Service result index `0x524d5504` returns a 92-byte schema 3 header and
the saved prefix. A deadline before ROM UART setup returns an empty prefix.

The archived build failed the deadline capture check. The new ARM build
retained the prefix through stock reopen and distinguished a completed
transmit from one with bytes still in DMA. It also bounded the prefix when
more data arrived before the deadline. The matched install and exact restore
passed the offline flash and recovery checks and were signed locally.
[Deadline probe preparation](verification/radio-probe-deadline-preparation-2026-11-09.json)

The November 9 live capture identified the 117 bytes as the ESP32-S3 boot
message. It reported `DOWNLOAD(USB/UART0)` and `waiting for download`. All
117 bytes arrived before SYNC. The Main UART reported transmit complete
with zero DMA bytes remaining at the deadline, and the receive count did
not increase. Bluetooth returned and the exact restore matched all 128
baseline block fingerprints. The installer was retired and the mower
reported Stopped at 60%.
[Live deadline capture and restore](verification/radio-probe-deadline-live-2026-11-09.json)

In the emulator, the exact ARM build supplied the documented 46-byte SYNC
frame to DMA. The live counters establish completion at the Main UART.
[ESP32-S3 serial protocol](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/advanced-topics/serial-protocol.html)
[Espressif troubleshooting](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/troubleshooting.html)

### Stock transmit comparison

The November 10 offline comparison ran the archived Main baud setter, port
write, transmit ring and DMA setup, then compared the queued transfer with the
exact November 9 probe build. The fixture supplied the same 46-byte frame to
both paths. Both used UART4, 115,200 baud, 8N1 and byte-wide DMA on the same
stream and channel. The stock driver used a higher DMA priority and enabled
receive and transmit-completion interrupts. Its UART DMA request was already
enabled when it started the stream. Both used direct mode, where the FIFO
threshold is unused.
[STM32F469 reference manual](https://www.st.com/resource/en/reference_manual/rm0386-stm32f469xx-and-stm32f479xx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf)
[Comparison record](verification/radio-probe-stock-transmit-2026-11-10.json)
[Offline checker](../firmware-research/onboard_logger/inspect_wifi_transmit.py)

The next discriminating check is a passive waveform capture at the radio
receive input during SYNC. The module datasheet identifies UART0 RX on module
pin 36. The mower PCB's `WIFI` test pads still need a verified continuity map
before any can be used for that capture. This step requires physical access
to the board. The closed-case result remains a SYNC timeout with completed
Main transmission.
[ESP32-S3-WROOM-1 pin definitions](https://documentation.espressif.com/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf)

### Stock connection request: archived-code investigation

November 12: a separate offline check examined the existing Main connection
request instead of repeating the failed radio-ROM exchange. No mower was
contacted, no image was changed and no installer was prepared. The exact Main
112.3 archive and metadata hashes are checked before execution.

`Fota.CheckForUpdate` (`5296/8`) calls native entry `0x08103fa8`. It checks
Available and Enabled, writes zero to module `0x258` parameter 4, then calls
`0x0806f044` with backend 1 and client `0x258`. The separate `Backend.Connect`
RPC wrapper confirms that this latter routine requests a backend connection.
Backend 1 is named Robotics in the metadata; it is the existing FOTA route,
not a newly discovered spare socket.

| Archived native behavior | Consequence for a future adapter |
| --- | --- |
| The connection entry has no PIN argument. | A Main-owned call is a candidate route. This does not change external RPC permissions. |
| The PIN-success path requests role 1; the native setter replaces the role byte. | A Service login followed by a successful PIN login does not retain both roles. Do not assume combined privileges. |
| A failed Available read returns false; a failed Enabled read defaults true. | Read success must be checked explicitly; the Enabled helper alone is not a sufficient gate. |
| The FOTA wrapper ignores parameter-write and backend-request return values. | Its return of 1 cannot establish a connection, successful write or transfer. |
| The backend admits at most three distinct client IDs, accepts an existing ID, and refuses a zero configured-socket count or full client list. | Preserve native clients and stop on refusal. Do not evict a client or retry blindly. |
| A successful client admission dispatches backend event 1 and resets a counter. | The state dispatcher, connection completion and caller/task compatibility still need qualification. |

The Cortex-M4 fixtures executed six role-replacement cases, seven FOTA request
cases and seven backend-admission cases. RAM/SDRAM is synthetic. List, parameter,
logging and backend state-dispatch boundaries are isolated; the actual backend
client-admission routine runs. No complete RTOS, radio, network or mowing
behavior is simulated. The public `5296/8` operation still requires
Operator/Advanced; `Backend.Connect` remains Advanced-only. This is not a new
PIN-free RPC or an installed upload feature.
[Archived-code verification](verification/stock-wifi-request-abi-2026-11-12.json)
[Offline checker](../firmware-research/onboard_logger/inspect_stock_wifi_request.py)

Before any Main adapter is installed, establish a safe task/caller context,
strict successful configuration reads, endpoint ownership and exact restoration,
one-shot failure handling, an observed connection and a data-only authenticated
export policy. Reusing the FOTA route temporarily must not leave unrestricted
firmware/file management open or interfere with vendor updates. The preferred
permanent transport remains a dedicated observation channel. The radio-ROM
receive-path question remains open; this investigation does not resolve it.

### Guarded Service connection candidate

The follow-up candidate changes only an original access-denied decision for
Service level 2 calling `Fota.CheckForUpdate` (`5296/8`) with no arguments.
The original access decision runs first. Existing grants and every other
operation retain their native result. No authentication record is changed.

The additional grant requires all of these conditions:

- Successful native parameter reads: Available and Enabled exactly 1;
  automatic FOTA and saved apply-when-suitable exactly 0. No fallback is accepted.
- Native Stopped, no active error or driver owner, active Main power, FOTA Idle,
  no FOTA connection and no runtime apply-when-suitable request.
- Battery from 25% through 100%, inclusive.
- A successfully read, canonical RFC1918 IPv4 host, a port of 1024 or higher and
  zero padding throughout the fixed 100-byte host field.

The installed LAN parser source is reused without changing its TLS hook.
The original FOTA handler also stays byte-identical. Consequently its return
still cannot prove connection completion; a live receiver must observe it.
This removes no vendor/client reservation and adds no file, restart, install,
motion, timer or always-open management action.

The image and fixed sector 5/23 write-and-restore workers are prepared and
signed locally under private storage. CPU tests compare all 1,541 native access records over
six roles, excluding the one intended Service override, and check the new
predicate's failures. The actual worker payloads execute in the existing
flash-controller fixture; the matching recovery controller runs against its
new candidate fixtures. These are offline qualifications, not a mower install.
[Candidate and rollback verification](verification/stock-wifi-service-preparation-2026-11-12.json)

A staged-loader discriminator found a pre-existing limit: if the final SPI
read fails, the native loader can reuse its preceding 64-byte buffer. The new
payload's padding happened to match those bytes, and its complete loaded RAM
payload was exact. Replacing the stale buffer with mismatched bytes caused
checksum rejection. Do not claim that loader entry proves every source read
succeeded. Keep full file-byte/EOF verification before staging, worker CRC
checks before erase and complete image verification afterward. This candidate
does not modify the bootloader or qualify arbitrary storage/power failures.

The candidate is not installed or live-qualified. The matched one-shot
host adapter is prepared below; fresh native readiness, exact image checks,
observed Service-only connection setup and exact restoration remain unrun. It still uses
Bluetooth setup; continuous logging outside Bluetooth range needs a scheduled,
authenticated data-only transport. Stock-to-owner bootstrap remains unresolved.

### Service-only connection transaction

The [transaction layer](../firmware-research/stock_wifi_service_connection.py)
is implemented and tested with a fake framed peer and observer. It has no
hardware-launch entrypoint. Its caller must own the shared native lease,
fresh owner readiness and a bounded LAN observer. The signed installation
workflow and live launcher are still separate work.

Before authentication or redirecting the endpoint, it checks the exact Main
identity and all 128 fingerprints of the guarded candidate image. It then uses
one Service login, changes only to its canonical private-LAN endpoint and
sends at most one `5296/8` request. There is no operator-PIN method. Authentication
traces are redacted during the login. The observer has bounded start, result
and close waits; it must observe the native Main version before success.

Cleanup reads the endpoint before restoring it. An unrelated endpoint change
is preserved and reported as uncertain. A lost redirect or check response is
not replayed. Success additionally requires logout and another complete
candidate-image verification. Cancellation runs cleanup and is recorded as
cancelled; it cannot be reported as a verified connection. The initial failing
cancellation test and its final passing result are retained.

For this connection-only read, an existing local HMI session is allowed with
PIN-after-STOP off and safety-PIN trust absent. Post-connection fingerprints
permit native connection 0 or 2 while FOTA is Idle, matching the earlier
read-only fingerprint policy. Neither exception changes installer admission:
any later firmware activation must pass its own fresh, disconnected preflight.

Eight fake-peer tests cover the framed allowlist, full before/after fingerprints,
lost replies, timeout, cancellation, source/state refusal and endpoint ownership.
They establish no actual Bluetooth, LAN, firmware installation or continuous
logging result. The transport is still the existing raw TIF connection, not an
authenticated data-only export service.
[Transaction verification](verification/stock-wifi-service-transaction-2026-11-12.json)

### Bounded version observer and coupled loopback check

The [observer](../firmware-research/stock_wifi_version_observer.py) now wraps the
existing version-only TIF server. Construction opens no socket. Explicit start
requires a canonical private-LAN network, a fixed high port and an existing
private output directory without earlier observer evidence. The server admits
one matching peer, requests only Main's public version, then closes. Startup,
result and close waits are bounded, and old result files cannot be overwritten.

The transaction also checks that the observer's destination exactly matches
the mower endpoint before sending any mower request. Fourteen combined tests
include a real localhost TCP handshake coupled to the fake framed Bluetooth
peer, rejection of the wrong version/peer, listener closure and cancellation.
Only the fixture maps its simulated RFC1918 address to localhost; production
validation still rejects loopback. This is not a LAN or physical mower trial.

The new check supersedes the earlier eight-test transaction evidence for the
current source, adding the destination binding and real observer. It changes
no candidate firmware bytes. The subsequent host integration is described
below; matched signing/install and the owner-mower connection remain unrun. The raw
version exchange provides no mutual TCP authentication or continuous upload.
[Observer and integration verification](verification/stock-wifi-observer-2026-11-12.json)

### Explicit leased connection launcher

The [launcher](../firmware-research/stock_wifi_service_probe.py) is now implemented
and fixture-checked. It defaults to `OFFLINE_SERVICE_VERSION_PROBE_NO_ACTION`.
It cannot sign, upload, stage, restart, install firmware or request motion. Its
live probe requires the guarded image to be installed separately; the current
candidate remains uninstalled. Its signed pair is described below.

Preparation seals a fixed PC/mower IPv4 network and source/proof set into a
private plan plus SHA-256 sidecar. Execution rejects edited plans or supplied
network overrides and rechecks the seal after taking the app's shared native
lease. It also refuses reserved, running or uncertain firmware jobs. The job
database opens read-only; an absent legacy job table means no recorded jobs,
not permission to migrate or clear anything. Each probe consumes an exclusive,
flushed attempt claim before opening Bluetooth. It never resumes that claim.

The launcher verifies all candidate fingerprints before asking Windows to open
the existing scoped firewall rule. That rule is limited to the prepared PC
address, mower peer, TCP port and fixed BLE Python executable. The connection
transaction deliberately refreshes the complete native gate afterward because
administrator approval can take time. Cleanup checks removal through the
helper's receipt; uncertainty is retained rather than silently accepted.

Twenty-four combined checks cover plan edits and lease-time changes, old and
busy job schemas, no-replay claims, preflight-before-firewall ordering,
cancellation, mocked PowerShell cleanup, and the existing protocol/localhost
suite. Bluetooth, the elevated helper and signing keys were mocked or unused;
the owner database hash was unchanged. No production network plan was created.
[Launcher verification](verification/stock-wifi-live-probe-2026-11-12.json)

After the matched candidate installation has independently passed, use the
fixed BLE interpreter from `firmware-research`. Substitute freshly verified
private addresses and an available high port; do not reuse historical IPs:

The earlier Stopped-only launcher below remains historical and unrun. A later
complete-launcher fixture exposed its450-RPC cap as insufficient for three
image checks. Use the separately qualified Paused-aware identity probe described
below; do not execute the older full-launcher recipe unchanged.

```powershell
.\tools\ble-venv\Scripts\python.exe -B stock_wifi_service_probe.py --prepare --bind <PC_IP> --client-ip <MOWER_IP> --port <PORT>
.\tools\ble-venv\Scripts\python.exe -B stock_wifi_service_probe.py --execute --owner-ready --assembled-safe-space --pico-detached
```

The flags describe actual current readiness; they do not waive native identity,
state, power, image or resource checks. The live launcher, actual firewall rule,
owner-mower connection and matched firmware installation are still unrun.

### Fixed candidate installation adapter

The [installation adapter](../firmware-research/stock_wifi_service_install.py)
uses the existing sector 5/23 installer in isolated module namespaces. It
admits only the `35b0e7â€¦` guarded candidate and exact `0ec500â€¦` baseline restore,
with their new fixed worker filenames and hashes. Earlier installer claims,
sealed modules and failed trials are preserved. The separate connection
launcher cannot install this image.

Eleven offline tests check package selection, native loading of both adapted
payloads, source isolation, plan admission, shared ownership and exclusive
attempt claims. Both startup and worker sessions reject PIN helpers and framed
PIN, motion and connection-probe requests before transport. Restore requires
the current owned candidate's complete image proof, successful startup,
installer retirement and public logout. Mocked provenance tests do not replace
those live checks.
[Adapter verification](verification/stock-wifi-install-adapter-2026-11-12.json)

The actual source/proof validation and default CLI passed without a signing
key, Bluetooth connection or owner-database change. After sealing, both packages
were signed locally and their signatures independently rechecked. They remain
unuploaded and uninstalled. A sealed plan binds the new adapter, reused dependencies,
qualification records and exact image directions. Signing stays local; it
does not upload or activate anything. Existing signature evidence cannot be
overwritten.
[Local signing record](verification/stock-wifi-service-signing-2026-11-12.json)

From `firmware-research`, the distinct steps are:

```powershell
.\tools\ble-venv\Scripts\python.exe -B stock_wifi_service_install.py
.\tools\ble-venv\Scripts\python.exe -B stock_wifi_service_install.py --seal
.\tools\ble-venv\Scripts\python.exe -B stock_wifi_service_install.py --sign
.\tools\ble-venv\Scripts\python.exe -B stock_wifi_service_install.py --upload --owner-ready --assembled-safe-space --pico-detached
.\tools\ble-venv\Scripts\python.exe -B stock_wifi_service_install.py --execute diagnostic --owner-ready --assembled-safe-space --pico-detached
```

These are single-use trial commands, not a batch to run blindly. Upload sends
and reads back four exact signed files over Bluetooth without staging them.
Activation independently checks fresh identity, native Stopped, PIN-off,
at least 25% battery, FOTA state and all expected image blocks. It consumes
one stage/restart claim and verifies the resulting image before retiring its
owned installer. Native readiness can satisfy the stopped-state check without
a separate physical STOP press.

The local seal and signing steps above have already completed for this pair.
Do not rerun them or overwrite their evidence. The latest known-address
Bluetooth preflight timed out before any mower RPC; current identity, state
and image have not been verified.

Only after a verified candidate install may the separate version-only
connection probe run. Then use the exact restore once:

```powershell
.\tools\ble-venv\Scripts\python.exe -B stock_wifi_service_install.py --execute restore --owner-ready --assembled-safe-space --pico-detached
```

An uncertain result requires evidence review; never delete a claim to retry.
This is not yet a live installation result, an authenticated data-only export
service or continuous upload outside Bluetooth range.

### November 14 remote preparation

The mower is reachable again. A direct Service-authorized normal Pause
established native Paused with no driver owner, without an operator PIN or
physical STOP. All 128 baseline fingerprints then matched while paused.
The preceding cloud Pause was API-accepted but did not establish that native
state. [Direct-Pause evidence](verification/native-pause-live-2026-11-14.json)

This direct-Pause observation did not waive the existing Stopped installation
gate. The separate Paused qualification below retains the identity, error,
FOTA, power, image, signature and one-shot checks. No firmware package was
delivered or installed as part of the initial Pause-only experiment.

### Separate Paused-aware trial

A new candidate admits native Stopped (2) or Paused (5), always with driver
owner 0 and the same error, active-power, FOTA-idle, automatic-apply, battery
and private-LAN checks. It preserves every other native access decision.
The Stopped-only candidate and its signed files, plan and claims remain intact.
The new complete candidate is
`59177f1f40be077b3f8e6f000aac99b17d84b8ae73c61b2f67ebf95b9dd9c7ff`;
its exact restore remains the `0ec500â€¦` baseline.

The Paused-aware candidate passed 12 native policy checks, including all 256
state values and the complete six-role access table. Eight MMIO worker tests,
three archived-loader tests and 15 simulated recovery cases passed with its
exact new bytes. The native SPI tail-read limitation remains unchanged.
[Native and recovery evidence](verification/paused-wifi-service-preparation-2026-11-14.json)

The [separate installer](../firmware-research/paused_wifi_service_install.py)
admits actual state 2 or 5 with the driver released. It never substitutes state
2 into a state-5 report. Fifteen host checks passed, including inherited fixed
pair/PIN/claim guards, refusal of Operating or an owned driver, and preservation
of the existing post-boot retirement gate. Other auth, power, full-image,
file-readback, signature and one-shot gates remain in force.
[Host admission evidence](verification/paused-wifi-install-admission-2026-11-14.json)

Both packages were sealed and locally signed, with signatures reverified.
The November 14 live follow-up below records their subsequent installation and
exact restoration; the signing record describes the earlier preparation state.
[Signing record](verification/paused-wifi-service-signing-2026-11-14.json)
Use only this trial's new filenames and claims; do not rerun seal/sign or the
earlier Stopped-only commands. Live delivery and execution are separate actions:

```powershell
.\tools\ble-venv\Scripts\python.exe -B paused_wifi_service_install.py --upload --owner-ready --assembled-safe-space --pico-detached
.\tools\ble-venv\Scripts\python.exe -B paused_wifi_service_install.py --execute diagnostic --owner-ready --assembled-safe-space --pico-detached
.\tools\ble-venv\Scripts\python.exe -B paused_wifi_service_install.py --execute restore --owner-ready --assembled-safe-space --pico-detached
```

These are not an unattended batch: each action needs fresh live gates and its
previous outcome must be verified. Stop the temporary keep-alive recorder and
observe its terminal result before starting a live installer action. The
matching connection probe is described below. These preparation checks alone
provide no Wi-Fi or mowing capability. The displayed claims have now been used;
do not replay these commands or bypass their refusal of an existing claim.

### Paused-aware public identity probe

The [matching probe](../firmware-research/paused_wifi_service_probe.py) now checks
the `59177f1fâ€¦` image and accepts native state 2 or 5 with driver owner 0. It
retains the other typed gates, source/network seal, shared lease, one-shot
redirect/check and exact endpoint/logout cleanup. It cannot install firmware.

The mower's IP getter requires Advanced access. The new callback therefore
accepts one client on a sealed private subnet and requests only the native Main
version and public serial. Both must match this mower before success. There is
no TCP authentication, file access, installer, configuration or motion request.
The existing firewall helper's LocalSubnet mode limits the fixed PC address,
port and Python executable; the receiver additionally checks the prepared CIDR.
This differs from the older single-known-IP observer and provides public
identity discovery, not mutual TCP authentication.

The receiver allows at most 30 seconds, 64 KiB/20 received frames and 512 bytes/five
transmitted frames, including exactly one serial request. It rejects a wrong
version before requesting serial, refuses a wrong serial and closes on timeout
or stop. Earlier result files cannot be overwritten.

Thirty fixture/localhost checks passed. The complete launcher test runs all
three 128-block image checks, rather than mocking the first one. That test exposed
the old 450-RPC limit at request 451 during final verification. The new isolated
class permits 600 requests while preserving its operation allowlist and individual
one-shot limits; request 601 is rejected. No image check was removed, and frozen
historical sources/plans remain unchanged.
[Probe and regression evidence](verification/paused-wifi-identity-probe-2026-11-14.json)

The actual private network plan was sealed for the measured PC Wi-Fi interface.
Its live attempt subsequently verified the installed image over Bluetooth, then
timed out awaiting Windows approval. It sent no endpoint change or update check,
and no TCP identity exchange occurred. This consumed command is retained as a
reference, not a retry recipe:

```powershell
.\tools\ble-venv\Scripts\python.exe -B paused_wifi_service_probe.py --execute --owner-ready --assembled-safe-space --pico-detached
```

Do not re-prepare or replay its existing plan/attempt. Live execution still needs
Windows firewall approval and an observed native identity exchange. Independent
effective-policy/process inspection found no rule on the exact test port and no
remaining helper after the timeout. The original uncertain cleanup result is
preserved alongside that review. It establishes no continuous upload or navigation change.

### November 14 live Paused write and restore

The owner asked to try without pressing physical STOP. Direct Service Pause
released the driver while preserving the actual native Paused (5) state. Both
new signed packages were delivered over Bluetooth, read back completely and
closed. The diagnostic and exact baseline restore each ran once with the Pico
detached, no operator PIN request and no further owner button action. Both
installations passed complete 128-block before/after fingerprints, native
startup checks, owned installer-header retirement and logout to level 0.
The final full image is the `0ec500â€¦` owner baseline.

The first diagnostic postcheck lost its connection during a full-filesystem
listing. The existing filtered reader successfully read the logs instead.
The longer window contained the accepted automatic-configuration power cycle,
then a switch-to-standby and another Main start. The frozen classifier correctly
refused three starts. A separate review requires its unchanged accepted two-start
prefix, the ordered standby transition/completion, exactly one later start and
a stable minute. Native execution confirms line1054 logs the requested power
mode and dispatches mode4 to the standby branch. The external wake trigger and
reset-source register were not established.

The [completion adapter](../firmware-research/paused_wifi_postcheck.py) cannot
stage or restart. The [standby review](../firmware-research/paused_wifi_standby_postcheck.py)
preserves both earlier failures and performs fresh full-target verification
before its one owned retirement. The [restore adapter](../firmware-research/paused_wifi_filtered_restore.py)
reuses the unchanged signed restore and original state/power/signature/claim
gates with filtered log reads. Its live restore passed the original two-start
configuration-cycle classifier without needing the standby extension.
Twenty-one selected fixture/native checks cover these additions and the reused
filtered reader. They are separate from the actual mower results.

This qualifies the fixed Paused write/restore sequence on this already
bootstrapped owner mower. It does not fix fault recovery, establish a stock
software bootstrap, qualify arbitrary firmware or prove a Wi-Fi callback.
The next connection attempt needs fresh claims, a reviewed preparation and
Windows approval. No physical STOP or keypad action should be requested when
fresh native Paused/Stopped and all the applicable gates are already satisfied.
[Live results and provenance](verification/paused-wifi-live-cycle-2026-11-14.json)

### Follow-up: Windows launcher fixed; Service check denied

The approved elevated child was prevented from running by this PC's
`Restricted` PowerShell script policy. An inert script reproduced the failure;
the process-scoped `-ExecutionPolicy Bypass` option ran that same inert script.
The [corrected launcher](../firmware-research/paused_wifi_policy_cycle.py) supplies
that option to its child and retains bounded approval and rule cleanup. It
does not change a persistent Windows policy or the frozen firewall helper.
The original directory guard was valid; an initial doubled-separator hypothesis
was an escaped-output misreading and was discarded.

The [owner-attended launcher](../firmware-research/request_wifi_approval.ps1)
then produced a real ready receipt. The diagnostic passed complete before-image
and signed-file checks. Its longer startup window contained both Main starts
and every ordered native config/power-cycle request and shutdown preparation,
but no countdown message. The [separate review](../firmware-research/paused_wifi_config_review.py)
recognizes those requests without inferring countdown timing or a reset-source
register value. A fresh complete target read, owned retirement and logout passed.
One earlier power preflight failed; the failed capture is preserved. Independent
public battery reads returned63%, then the successful original gate returned62%.
Its first failed initial query value was not captured, so that discrepancy is
not explained by the later readings.

The independently qualified connection-only probe verified the entire candidate
twice before its request. Service authentication and the temporary endpoint
readback passed, but `5296/8` returned5. The endpoint and login were restored,
the rule was removed, and no TCP identity exchange was verified. This request
preceded the pending installer's retirement; it did not certify that postcheck.
The subsequently claimed exact baseline restore passed128/128 before and after,
the original countdown-observed startup classifier, retirement and logout.
The final image is `0ec500â€¦`. No physical STOP, PIN, Pico or motion was requested.

Public FOTA Available/Enabled were true and AutoFota/ApplyWhenSuitable were false.
Those values do not establish every native parameter-read return status used by
the guard. No condition was removed to obtain a grant, and the denied request
was not repeated. A future experiment must distinguish installer-retired state
and capture the remaining native conditions before changing admission.

The actual interpreter image is `C:\Python314\python.exe`; the legacy temporary
rule names the venv launcher. Existing TCP allow rules for the actual interpreter
were found on Private and Public profiles and were left untouched. Future
network setup should verify the actual process/policy before requesting another
temporary rule; these observations alone do not prove a working TCP session.
[Follow-up evidence](verification/wifi-service-live-denial-2026-11-14.json)

### Four-byte FOTA cache diagnostic and storage pressure

The next diagnostic allows Service `Settings.Get` (`4804/2`) only for module600,
offsets0,1,12,14, with width1. The existing native reader and validity map are
unchanged. Result0 must contain one byte plus39 zero padding bytes; result1
with no data means invalid/uninitialized, not false. Other settings and all
settings writes remain outside the grant. This candidate does not grant a
FOTA connection request.

Its exact worker/restore pair passed17 native CPU checks,21 host checks and15
simulated recovery cases. It is signed locally. The first Bluetooth delivery
stopped after160,200 bytes on an unexpected write acknowledgement; the helper
closed and removed its partial file and verified public logout. No package was
staged or executed. The failed acknowledgement's result/body was not captured,
so its cause remains unproved.

A subsequent public read verified the full baseline and all four new filenames
absent. Storage reported10,560,303 of14,246,193 bytes used, but only5 free blocks;
automatic GC was enabled. That is evidence of storage pressure, not proof of
the acknowledgement failure's cause. The existing bulk-delivery admission
checked logical space and at least4 free blocks; that did not prevent this
failure. Further delivery must preserve that failure and review storage and
actual acknowledgements before another attempt.

The [source-retirement tool](../firmware-research/retire_paused_wifi_sources.py)
is limited to four archived files from the completed Paused cycle. It checks
the retired baseline restore, fresh native state, full baseline fingerprints
and every source byte before enabling one removal per exact filename. Its
five offline checks block arbitrary files, create/write, format, GC, settings,
authentication, firmware and motion operations. Raw archives remain local.
[Diagnostic preparation](verification/fota-cache-read-preparation-2026-11-14.json)

The four obsolete sources were subsequently read back and removed; logical
usage fell by538,434 bytes. A separately claimed delivery after that changed
storage state passed complete readback/closure for all four new files and
logout. It records actual write result/returned length and gives the full pair
a600-second serialized transfer budget. This does not establish why the first
acknowledgement failed. No original claim or failed result was replayed.

The diagnostic was staged and restarted once. The filtered observer reconnected
and obtained12 stable version checks, but its six closed logs show two Main
starts without the complete ordered configuration-cycle request. The startup
classifier correctly refused it. **This diagnostic installation is unaccepted;
its owned installer is not retired and the baseline is not yet restored.**
The attempted fresh-discovery follow-up was refused offline because its
timeout hypothesis did not match the actual final startup result. No follow-up
stage, reset or retirement was sent.

An independent read-only probe then verified all128 diagnostic fingerprints
before and after four exact cache reads and logged out. It did not accept the
startup or clear the installer. Results were:

| Module600 offset | Native result | Value |
| --- | --- | --- |
| 0 | Valid | 1 |
| 1 | Valid | 1 |
| 12 | Invalid/uninitialized | Unknown |
| 14 | Valid | 0 |

Offset12 is the optional automatic-FOTA setting. The existing raw validity
guard necessarily refuses that invalid byte, although the public getter reports
off. This demonstrates a blocking condition; it does not prove that no other
condition could also refuse a future connection request.

The [offline correction](../firmware-research/prepare_native_autofota_guard.py)
uses the existing native `Fota.GetAutoFotaEnabled` getter at`0x0810420A` in place
of that one raw read. Native CPU execution with synthetic cache/validity RAM
confirms invalid offset12 returns0, while valid0/1/255 retain their values.
The native Enabled getter also clears its warn-once RAM byte after a valid
offset1 read; the fixture admits only that observed byte write at`0x08104398`.
Cache, validity and notification state remain unchanged.

Thirteen offline checks cover those semantics and the inherited permission,
state, power, battery, original-handler and endpoint fences. The correction is
unsigned and unpackaged. Its worker/loader/recovery and physical connection
tests remain unrun. The unexplained diagnostic startup and exact baseline
recovery must be resolved before another installation.
[Live cache results and limits](verification/fota-cache-read-live-2026-11-14.json)

The corrected native-getter image now also has its own fixed sector5/23 worker
and exact restore. Eleven checks execute the new worker and archived loader
bytes; fifteen mocked recovery cases use matching candidate fixtures. The
thirteen policy/getter checks are reused only after checking their unchanged
candidate, source/dependency and captured-result hashes. Both local RSA2048
signatures verified. No hardware was accessed during this preparation.

The [offline package tool](../firmware-research/native_autofota_workers.py) cannot
upload or install. The new pair has no qualified host admission or physical
connection result yet. It starts from`0ec500â€¦`, so it cannot be applied to the
current startup-unaccepted`7b8ebfâ€¦` diagnostic. Exact baseline recovery and
startup review remain pending; the source seal and signatures do not accept
that earlier diagnostic.
[Corrected pair preparation](verification/native-autofota-workers-2026-11-14.json)

The [reset-history investigation](440IQ_RESTART_DIAGNOSTICS.md) now executes
the archived append/getter/logger instructions offline. The logger clears its
80-byte backup bank, while the restart-reason getter reads only a software boot
marker. None of those history entries appears in the failed run's six saved
logs. The actual reset cause is still unknown; the startup classifier and
pending installer were left unchanged. Nine focused checks passed. No mower
was contacted and no recovery or new installation was attempted.

The later [explicit baseline recovery](verification/fota-baseline-recovery-live-2026-11-14.json)
now passed full current/baseline image checks, the known configuration restart,
twelve stable versions, owned-stage retirement and public logout. The original
diagnostic remains unaccepted. A source-read timeout and a separate standby
preflight stop were preserved. After the owner woke the mower and entered its
PIN, the changed paced reader completed the exact restore; the restore itself
requested no PIN. The owner reports a PIN prompt afterward and has left it
untouched.

`native_autofota_install.py` now provides the fixed corrected-getter pair with
separate claims. Nineteen host checks passed, with filtered log reads, complete
512-byte paced source checks, the already qualified600-second delivery budget
and actual write-acknowledgement tracing. It retains the native Paused/Stopped,
released-driver, signature, image, power and startup fences. This is preparation
for the next connection test, not a working continuous Wi-Fi service.
[Host admission](verification/native-autofota-host-admission-2026-11-14.json)

### Current diagnostic stop and recovery, November15

The corrected `c1a76bâ€¦` diagnostic was activated once. Its complete image was
verified independently, but its two initial Main starts again lack the ordered
configuration-cycle request. **Startup is unaccepted and its owned installer
remains pending.** Later reads found the five original log files unchanged;
additional standby/wake starts do not explain the original extra start. The
public wake-reason getter reported module0 and did not identify a reset cause.
No reset-history logger or Advanced authentication was invoked.

A separately qualified connection-only probe checked the complete C1 image
twice, then timed out before starting its listener or changing the endpoint.
No Wi-Fi request, file transfer, firmware action or motion command was sent.
Public logout passed. The old probe did not journal individual authentication
and host-read operations, so the precise timed-out RPC is unknown. No complete
post-failure image check ran. Existing Windows firewall policy was unchanged.
This is not evidence that Wi-Fi connectivity or saved-log upload works.

`native_autofota_recovery.py` binds the existing two-phase recovery transaction
to this exact C1 failure and its signed baseline package. It preserves all failed
claims, verifies the current image and restore files, and records one owned
invalidation as recovery rather than acceptance. Only its complete acknowledged
receipt can admit an exact baseline restore with the existing startup, image,
power and retirement checks. Sixteen offline checks passed. Execution requires
a fresh owner screen report and native power/state checks; the25% floor remains.
The new progress adapter records authentication operation numbers and byte
counts, never challenges, signatures, PINs or private keys. It adds no retries.

[Preserved failure and recovery preparation](verification/native-autofota-connection-stop-2026-11-15.json)

The C1 recovery invalidation subsequently passed: complete current-image checks,
signed restore-source checks, one acknowledged invalidation and public logout.
The exact baseline restore was then staged and restarted once, without PIN or
Pico. Its observer obtained twelve stable versions but again found the same
unexplained extra Main start. A separate public capture independently matched
all128 baseline blocks and reported Active, Stopped, error0, driver0 and35%.
**Baseline bytes are restored; this restore's startup is unaccepted and its
owned marker is pending.** The Wi-Fi guard is not established as the reset cause.

`native_autofota_baseline_cleanup.py` prepares one invalidation of that owned
restore marker for recovery. It requires fresh native state/power and complete
baseline checks before and after, plus verified public logout. Its wire guard
blocks stage, restart, file, settings, endpoint, firmware, PIN and motion writes.
Six offline checks passed. Cleanup does not accept startup. It awaits the owner's
fresh responsive-screen report; no further install or restart has been sent.

[Latest baseline recovery and limits](verification/native-autofota-baseline-recovery-2026-11-15.json)

The owner then woke the display and reported a responsive PIN prompt without
entering the PIN. The sealed cleanup completed: all128 baseline blocks matched
before and after one acknowledged owned-marker invalidation, public logout
passed, and Main reported Active/Stopped, error0, driver0 and31% battery. It sent
no stage, restart, firmware, settings, endpoint or motion command. The Pico
remained disconnected. Raw SPI header bytes were not read. **The pending restore
marker is cleared for recovery; the unexplained startup is still unaccepted.**

[Live cleanup and limits](verification/native-autofota-baseline-cleanup-live-2026-11-15.json)

A separate five-second native protocol-log capture now passed on that baseline:
three real messages, the expected Main version, acknowledged enable/disable and
normal public status afterward. It needed no PIN, Pico, firmware or restart.
The protocol counters and raw-message path can help future startup diagnostics;
this short Bluetooth capture is not continuous onboard collection or Wi-Fi
upload. The extra starts remain unexplained. A fixed read-only MEM-AP snapshot
of retained reset registers is offline-prepared, pending information about
access to the existing debug leads; no chassis opening or power change is yet
requested.

[Live protocol logs](verification/native-protocol-log-capture-live-2026-11-15.json),
[reset-read preparation](verification/reset-register-read-preparation-2026-11-15.json)
