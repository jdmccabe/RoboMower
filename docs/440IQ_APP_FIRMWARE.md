# Firmware screen: versions, inventory and compatibility checks

The PC app's **Firmware** screen reads installed version strings and board
inventory through fixed public Bluetooth operations. Opening the page shows
the last saved report; **Read nearby firmware inventory** starts one new read.
It needs the existing account-to-mower association and nearby-reader setup.
The paired phone view can inspect the saved report. Its listener cannot start
the PC's Bluetooth reader. A separate **Firmware compatibility and power
checks** panel checks the fixed local diagnostic/restore pair and the mower's
image. The separate **Firmware installation jobs** panel provides explicit PC
review/start controls for the qualified fixed diagnostic/restore pair. The new
app execution path is software-qualified; its owner installation test is unrun.

Main application and software-package versions have their own read timestamp.
Each board row shows the reported node type, board revision, hardware serial,
application version and boot version. `0.0` and an empty serial are valid
reported values. A failed getter displays **Unavailable**.

## Capture protocol and limits

The reader first checks the account-associated mower serial using public
`System.GetSerialNumber` (4698/10) and reads `LinkManager.GetVersionString`
(96/0). Inventory decoding currently supports exactly
`40.16_Main-App-P21NA_112.3`. A different Main version is reported directly,
without sending version-specific inventory requests.

The frozen public schema is
[`firmware_inventory_schema.json`](../firmware-research/firmware_inventory_schema.json).
It declares `System.GetSwPackageVersionString` (4698/22) and these
`SystemNodeInfo` operations:

| Operation | Number | Arguments |
| --- | --- | --- |
| Update inventory cache | 5794/0 | None |
| Get node count | 5794/1 | None |
| Get node type | 5794/2 | Observed node index, uint32 |
| Get node name | 5794/3 | Observed node index, uint32 |
| Get board revision | 5794/4 | Observed node index, uint32 |
| Get boot version | 5794/5 | Observed node index, uint32 |
| Get application version | 5794/6 | Observed node index, uint32 |
| Get hardware serial | 5794/8 | Observed node index, uint32 |

If the initial count is zero, the reader refreshes the public inventory cache
once, waits five seconds and reads the count again. Otherwise it does not
refresh. Discovery must then report three matching positive counts, two seconds
apart, before any indexed read. At most seven extra count observations run;
unfinished discovery is reported as such and retains a dated previous list.
Indexes must remain below the settled count, capped at 32 nodes.
Node name, type and serial are read again after each row. A changed or failed
identity check leaves that row's values unavailable. A changed final count
invalidates the current list; the last valid list remains dated as
**Previous inventory**. The same dated fallback applies to an empty cache,
unavailable inventory or a newly reported unsupported Main version.

The capture has a 90-second deadline; the subprocess bridge has 110 seconds.
It shares the nearby-reader lock. No automatic capture retry runs. Private raw
replies are retained under `app/private/firmware-inventory/captures`; parsed
reports are bound to the selected account mower and serial. An unsuccessful
capture leaves the saved report intact. A recent label expires after 90 seconds
from the identity read, including while a page stays open.

The API exposes cached `GET /api/firmware-inventory` and fixed PC-only
`POST /api/firmware-inventory/read`. Both require `expected_mower_id`.
The POST accepts no PIN, operation number or arbitrary arguments. These are
public inventory reads, with an optional cache refresh; no service
authentication, motion or firmware installation is part of this screen.

## Historical image reference

The expandable **Project research reference** shows the previously qualified
November 9 restore image, its size and SHA-256 from
[`radio-probe-deadline-live-2026-11-09.json`](verification/radio-probe-deadline-live-2026-11-09.json).
This is project history for the researched mower, not a baseline assigned to
every connected mower. **Current image hash: Not measured** remains explicit.
A matching installed version string does not establish a matching flash image.
The inventory reader does not measure the current flash image. The separate
compatibility check below can match the complete image using fingerprints.

## Fixed diagnostic/restore compatibility check

**Check nearby firmware** starts one PC-side check. Opening the Firmware screen
or polling its cache does not contact the mower. The check first validates the
existing local signed diagnostic and exact restore through the unchanged
`prepare_verified_workers.bundle(..., signed=True)` implementation. It checks
the pinned public signing identity, RSA-2048/SHA-256 signatures, complete source
and target images, fixed worker payloads and historical qualification reference.
It reads the public verification key; it neither signs packages nor reads a
private signing or login key. Both packages are required, including the restore.
Private firmware and signing files are not included in the repository.

The fixed pair changes `Random.c` to `Random.C` and restores the owner-enabled
baseline. It changes only qualified sectors 6 and 23 and does not repair mowing
behavior. The target images and package/signature hashes appear in an expandable
section. This remains a device-specific research pair; arbitrary firmware and a
stock-to-owner bootstrap are not supported by this panel.

The reader checks the configured expected serial and exact Main 112.3, then
reads 13 public conditions with their declared types:

| Check | Operation | Required for this PIN-free fixed route |
| --- | --- | --- |
| Battery.GetBatteryLevel | 4106/20 | **25–100%**, inclusive |
| MowerApp.GetState | 4586/2 | Stopped (2), not Paused (5) |
| MowerApp.GetError | 4586/6 | 0 |
| Driver.GetDriverOwner | 5000/25 | 0 |
| SystemPower.GetPowerMode | 4674/1 | Active (1) |
| Fota.GetState | 5296/6 | Idle (1) |
| Fota.GetConnectionStatus | 5296/7 | Not connected (0) |
| Fota.GetAutoFotaEnabled | 5296/31 | False |
| Fota.GetApplyUpdateWhenSuitable | 5296/38 | False |
| TheftProtection.GetStopProtectionEnabled | 4736/1 | False |
| Authentication.IsLocalOperatorLoggedIn | 4664/12 | False |
| Authentication.IsTrustedToEnterSafetyPin | 4664/8 | False |
| Authentication.GetLoginLevel | 4664/0 | None (0) on the fresh link |

The PIN-after-STOP check describes this already-qualified no-keypad route. It
does not assert that every PIN prompt has been removed or change that preference.
A failed or unavailable initial condition skips all flash fingerprints.

If the initial conditions pass, the reader uses the existing
`wireless_verifier_host.read_fingerprint` function to read **all 128 distinct,
aligned 16 KiB block hashes**, covering the complete 2 MiB internal flash. The
wire guard permits only the exact `cxu-fw-sha256-000000` through
`cxu-fw-sha256-1fc000` checksum paths on their fixed block boundaries. It cannot
hash arbitrary files or choose other offsets. A matching Main version string,
partial list or sector-only comparison does not establish an image match.

The reader makes eight existing `SystemPower.KeepAlive` (4674/2) requests, one
before each group of 16 blocks. These temporarily keep Main powered; they change
no persistent timeout, PIN policy or motor state. It then rereads identity and
all 13 conditions. The app distinguishes an initial blocked check, changed final
state, complete baseline match, complete diagnostic match and unrecognized image.
It displays the known full-image SHA-256 only when every expected block agrees;
this is a fingerprint match to that image, not reconstruction of raw flash bytes.

The frozen [preflight schema](../firmware-research/firmware_preflight_schema.json)
contains the exact widths, enums, conditions, signed-pair metadata, both image
fingerprint maps and source/reference hashes. Its SHA-256 is
`267f7981f2ee9eb56e514210b4cd5a914cdd69cbc87dd6d8fdc4e8ac64aa4ed4`.
The [reader](../firmware-research/capture_firmware_preflight.py) is offline by
default. `--check-model` additionally audits the original metadata when present:

```powershell
.\firmware-research\tools\ble-venv\Scripts\python.exe -B .\firmware-research\capture_firmware_preflight.py --check-model
```

Live execution additionally requires `--execute`, configured Bluetooth address
and expected serial. There is a 100-second capture deadline, a 120-second fixed
subprocess timeout and no automatic retry. Authentication, staging, restart,
file writes, endpoint changes and motion operations are excluded by the wire
guard. No probe is opened or required for this read.

GET `/api/firmware-preflight?expected_mower_id=…` is cache-only. PC-only POST
`/api/firmware-preflight/read` accepts only that selected mower ID, with no PIN,
mode, filename or RPC argument. It uses the shared nearby lock and rechecks
account selection/serial before saving. The cache independently validates all
typed status fields, ordered capture times, source/schema identity, package
metadata, both identity checks, all fingerprint offsets and the keep-alive
sequence. Invalid or failed captures retain the previous report. A successful
blocked check is saved explicitly rather than hidden behind an older match.

Saved reports age after 90 seconds from the initial state reading. Future PC
capture times are labeled separately. A matched report is **not installation
authorization**: it does not qualify the current physical board/setup or cached
source files on the mower, and it sends no installer. Installation must repeat
its gates immediately before activation. Delivery, activation and restore
controls for the fixed pair are described below. Integrated delivery remains
pending; this worker requires the exact signed files already cached on the mower.

The local signed packages and exact metadata audit passed. Decoder, flow, API
and desktop/phone browser checks use fake device responses. On November 12 one
owner preflight attempt timed out during connection, before any query or
keep-alive request. A separate 15-second passive discovery did not see the
configured mower. No image/state capture, authentication or firmware change
occurred, and the failed attempt was retained without repeating it. Successful
owner preflight execution remains **unqualified**. See
[preflight qualification](verification/firmware-preflight-2026-11-11.json).

## Job ownership and history

The **Firmware installation jobs** panel reads the selected mower's local
journal. It distinguishes review-only, reserved, last-recorded running, image-verified,
not-activated and uncertain outcomes. Active or uncertain jobs stay first in
the bounded history. A phase claim means its one attempt was reserved before
work; it does not establish that a command executed. The panel has no install,
retry button. Opening either view uses cached GET requests. Only the PC can
prepare a review, explicitly start it or cancel an unstarted job.

The backend journal stores immutable mower/serial, mode, reviewed preflight
fingerprint, contract and before/after image identities. Review admission checks
the complete recent preflight and every typed condition. Changed contracts
cannot activate older reviews. SQLite `BEGIN IMMEDIATE` plus a unique active-job
index grants one owner across server instances. A duplicate request returns
the existing job; it receives no new worker token. The token is hashed in the
private journal and excluded from API responses.

The bounded phases are preflight, signed sources, stage, restart, startup,
complete-image verification, own-stage retirement and logout. Each is claimed
once before work and completed before its successor can be claimed. A failed
attempt before the stage claim can be recorded as not activated. Any failure
after that claim remains uncertain and keeps ownership across service restarts.
Only an unlaunched reservation with no phase claims can be cancelled as such;
a late worker cannot bind after cancellation. No constructor resumes a job.

Worker success text alone cannot mark a job verified. The independent result
checker requires the reviewed identity and contract, all 128 before/after block
fingerprints, both signed-source readbacks, stage and restart acknowledgements,
recognized startup with at least 12 stable version observations, owned-stage
retirement and final logout. Invalid proof leaves the job unresolved.

Ordinary app-native readers share both their existing thread lock and an OS
file lease under `app/private/native-activity.lock`. The executor holds that
same file lease in the worker process itself. Windows releases it
when that process exits. A reserved, running or uncertain firmware job blocks
ordinary nearby acquisition even after a new server instance starts. Cached
GETs inspect the journal without acquiring the file lease or contacting hardware.
New commands and automated submissions for that mower are blocked during active
or unresolved firmware ownership; interactive cloud Pause remains available.
The executor does not hold the service's cloud I/O lock during its lifetime.

GET `/api/firmware-jobs?expected_mower_id=…` is selected-mower-bound and redacts
the lease. Execution uses the separate PC-only routes below. The new app job
protocol and adapter have fixture and host-process qualification; no app-driven
mower worker has been launched. Read-only inspection is described below; recovery
actions remain pending. A running
label is the last saved state, not a worker-liveness guarantee. A crashed worker
does not automatically free its reserved/running journal entry or resume it.

See [job and lease qualification](verification/firmware-job-ownership-2026-11-12.json).

## Explicit fixed-pair execution

First run **Check nearby firmware**. Within 90 seconds, choose **Review diagnostic
install** on the baseline image or **Review baseline restore** on the diagnostic
image. The review binds that capture, mower, full image pair and fixed schema.
It expires after 15 minutes. The PC shows both image hashes and requires the
owner to confirm a safe space, fully detached Pico signal leads and stopped
operation with power preserved. Opening a review does not contact the mower.
**Install diagnostic text patch** or **Restore exact baseline** starts one job.
The diagnostic changes `Random.c` to `Random.C`; it does not fix mowing behavior.

| PC route | Effect |
| --- | --- |
| POST `/api/firmware-jobs/review` | Validate the selected mower and recent cached preflight; save a review. |
| POST `/api/firmware-jobs/start` | Reserve once using the reviewed revision and three strict Boolean setup confirmations; hand off one child process. HTTP 202 means requested, not installed. |
| POST `/api/firmware-jobs/cancel-unstarted` | Cancel only a review or reservation with no bound worker and no phase claims. A late child cannot bind afterward. |

The phone listener rejects all three routes. The API accepts fixed mode names
and job identifiers, never a firmware path, RPC number, arbitrary image or PIN.
A duplicate start returns saved history and creates no worker token or process.
The ordinary native gate is held during reservation; the child acquires the OS
file lease itself before binding. This closes the handoff gap to other app reads.
The random lease crosses stdin only, and is absent from argv, environment, logs,
handoff files and API output. A failed process handoff preserves the reservation
because the child may already have received it. It is never automatically retried.

The [adapter](../firmware-research/app_firmware_worker.py) loads isolated copies
of the sealed no-keypad kernel. It verifies the old source/proof seals, both
signed local packages, the registered public Bluetooth address and fixed Main
version. It preserves all historical attempts. Each job gets a fresh directory
and exclusive-create activation and retirement claim files. Neither an old
claim nor the old CLI's consumed diagnostic/restore slot is reused.

The eight journal phases run in this order:

1. **Preflight:** check for an active debugger or attached Pico, link to the
   qualified mower, verify serial/Main, all 13 typed conditions and all 128
   pre-image block hashes. The battery floor is inclusive 25%. Save the existing
   startup-log sequence. No service login or firmware activation occurs yet.
2. **Sources:** establish the existing service role 2, read the complete selected
   package and its signature back from the mower, and compare every byte. Recheck
   the fresh stopped/error/driver/power/PIN/FOTA gates. Login level is expected
   to be 2 during this service session; all other conditions stay unchanged.
3. **Stage:** repeat the live gates and claim this phase before sending one
   `4842/1` request naming the exact 196-byte padded package name. Require result
   0 and an empty body. The isolated kernel defers its restart to the next phase.
4. **Restart:** claim separately, then send one native `4562/0` restart frame in
   the existing 17-byte BLE chunks. This RPC does not return a normal ACK. A
   partial or ambiguous transmission is not replayed.
5. **Startup:** reuse the bounded read-only observer and captured closed gzip
   logs. Require at least 12 stable version observations and either the known
   single Main start or documented automatic-configuration power-cycle sequence.
6. **Image:** reconnect once, verify fresh identity and public stopped conditions,
   then match all 128 target-image block hashes and the job-owned stage/startup
   evidence. Unknown image or startup evidence stops before retirement.
7. **Retire:** establish service role 2 and send one owned-installer invalidation
   `4842/2`, with result 0 and an empty body. Its exclusive claim is kept.
8. **Logout:** request `4664/15` once and require `4664/0` to report level 0.
   A lost logout acknowledgement is not automatically sent again.

The independent app result validator then rechecks the entire proof before
marking **Image verified**. Phase failures stop; they do not launch the restore
package. Any failure after the stage claim keeps the job unresolved, including
an interrupted restart or invalid final proof. Preserve power and raw evidence.
Unstarted jobs can be cancelled through this UI. Qualified stopped workers with
no activation claim can be closed locally as described below. Read-only inspection can
collect evidence for an unresolved activation; it cannot retire the installer,
release ownership or authorize another activation.

Private process logs and handoff metadata live under
`app/private/firmware-job-processes/<job-id>/`; source snapshots, atomic raw
results and startup logs live under `app/private/firmware-jobs/<job-id>/`.
The service neither waits with a kill deadline nor restarts a stopped worker.
The worker entry point is offline by default; live use additionally requires an
existing reserved job, matching script SHA-256 and its private stdin lease.

This is **Wi-Fi-delivered cached firmware with Bluetooth control/readback**.
The worker uploads no files and changes no server endpoint. If cached package
bytes are missing or differ, it stops before staging. The existing authenticated
Wi-Fi transfer protocols remain documented in
[unattended update access](440IQ_UNATTENDED_UPDATE_ACCESS.md). The separate
app delivery action below now has software qualification; its owner test and
a Wi-Fi-only management channel remain unfinished.
The adapter is owner/mower-specific and establishes no stock software-only
bootstrap for other mowers.

See [app executor qualification](verification/firmware-app-executor-2026-11-12.json).

## Read-only inspection of an interrupted job

For a started or unresolved job, the PC offers **Read current firmware state**.
Keep the mower stopped nearby. Opening the screen and the phone view read only
saved inspection reports. The explicit PC route is POST
`/api/firmware-jobs/inspect`, accepting selected mower ID, job ID, current revision
and a new request UUID. It accepts no PIN, RPC operation, file path or firmware
mode. The phone listener rejects this route. The account serial must still
match the job, including when a cloud ID has been reused for replacement hardware.
Unstarted cancellation needs no current-serial match because it sends nothing
to the mower and invalidates the late worker's authority.

The [inspection entry point](../firmware-research/inspect_firmware_job.py) is
offline by default. Its live mode requires an existing started/unresolved job,
matching script hash, exact registered Bluetooth configuration and a fresh
request. It acquires `app/private/native-activity.lock` in the reader process
before claiming the request or contacting the mower. An active installer owns
that same file lease and blocks inspection. A PID, timeout, old status file or
missing web connection is not treated as proof that the resource is free.

After acquiring the lease, inspection changes a last-recorded running job to
**Needs review** and records one read attempt. It never grants a new installer
token, repeats an activation phase or resumes the old worker. Duplicate request
IDs return history without another capture. A later explicit request can mark
a previously unfinished read as interrupted once it acquires the released
lease; the old read and its evidence stay in history.

The reader reuses the unchanged fixed public preflight capture: local package
verification, serial/Main identity, 13 typed conditions, the inclusive 25%
battery floor, temporary keep-alive requests and all 128 internal-flash block
fingerprints when initial conditions pass. It rechecks identity and conditions
after the fingerprint sequence. It sends no service/operator login, setting,
stage, restart, retirement or motion command. Its capture deadline is 100 seconds;
the parent bridge limits this read-only child to 120 seconds and never retries it.

The journal independently validates capture source/schema, signed-pair metadata,
identity, types, ordering and capture times before saving a result. It reports
one of four image relations: the reviewed before image, reviewed target image,
unrecognized full fingerprints or not checked due to blocked initial conditions.
An image match remains separate from changed final conditions. Failed reads keep
the last valid report and its timestamp; existing raw capture files are never
overwritten by a new request. Raw records are private under
`app/private/firmware-inspections/<request-id>.json`.

**Installer staging area: Unverified** remains explicit for every result. Public
preflight evidence cannot establish that the external installer header was
retired or that startup was accepted. Even a complete target-image match leaves
the firmware job unresolved, blocks another installation and grants no recovery
action. Firmware retirement/recovery requires separate qualified evidence.

The journal/API, decoder flow and PC/phone report have software/fixture
qualification only. Owner inspection remains unrun. See
[inspection qualification](verification/firmware-job-inspection-2026-11-12.json).

## Closing a stopped worker before activation

The PC offers **Close job before activation** only for a worker that recorded
the qualified `fixed-phases-before-work-v1` protocol and a clean phase prefix:
no phases yet, preflight, or preflight followed by signed-source verification.
Every claimed phase must have one attempt, earlier phases must be completed,
and the current phase must match that prefix. Any stage/restart/later claim
blocks closure. A missing legacy protocol marker also blocks it; old jobs are
not retroactively qualified by the current source.

The executor records the protocol atomically when it binds its PID. This
protocol requires each phase claim to commit before work and permits installer
activation only in the stage phase. Its driver constructor performs local
preparation only. A future change to those guarantees needs a new protocol
qualification. A stored PID or a failed observation alone never proves quiescence.

POST `/api/firmware-jobs/close-before-activation` is an explicit PC-only local
action. It accepts selected mower ID, job ID and the expected revision. The
service acquires both the local operation lock and the same OS file lease held
by the worker. A still-active worker or reader blocks closure. Under that lease,
one SQLite transaction rechecks the exact contract, protocol, revision and phase
prefix; invalidates the old worker token; marks unfinished read attempts as
interrupted; and records **Not activated** with a closure time. Repeated requests
return that saved result. The one-worker count and phase history stay intact.

The action sends no Bluetooth, cloud control, PIN, firmware, restart or motion
request. It needs no mower wake or physical STOP. Because it changes only local
ownership, a replacement serial does not block closing the old job. Other app
operations can resume after ownership is released. This establishes that this
job never claimed activation; it does not verify the current mower image, prove
an empty installer staging area or grant a new attempt under the old job ID.

A job with any stage claim stays unresolved, even if a saved read matches its
target image. Its installer retirement/recovery needs separate qualification.
Read-only inspection evidence is retained after a permitted local closure and
remains dated separately from that closure.

The transition, API and PC/phone UI have fixture qualification; no owner job was
closed during development. See
[pre-activation closure qualification](verification/firmware-pre-activation-close-2026-11-12.json).

## Signed package delivery from the app

**Deliver signed packages over Wi-Fi** is a separate PC-only review and start
action. It supports the same two fixed signed diagnostic/restore pairs. It
accepts no arbitrary image, path or RPC. Software and loopback tests pass;
the integrated app path has not yet been used on the owner mower. This does
not qualify continuous logging, radio firmware or a stock software-only bootstrap.

Enter current private IPv4 addresses for this PC and the mower, plus an unused
TCP port from 1024 through 65535. Both devices need private LAN connectivity;
the mower also stays in Bluetooth range for control and independent readback.
Addresses are not guessed from old captures. Windows checks that the chosen
PC address is actually assigned before opening a temporary firewall rule.
The rule permits only the mower address, selected PC address/port and the BLE
Python executable. It expires after 20 minutes or the worker's stop marker.
Administrator approval is requested only after the explicit delivery start.

The PIN field is masked and optional when the complete exact pair is already
cached. If upload is needed, native `5296/8` still requires one operator PIN
login, even with **Require PIN code** off. A saved, exact-mower-bound PIN can
be loaded from the existing Windows current-user encrypted vault. Otherwise
enter it in this review. The PIN and worker token cross stdin only; neither
appears in argv, the environment, browser storage, SQLite or job history.
**Save this PIN** takes effect only after verified operator login and logout.
It changes no mower security preference. Cached-file verification sends no PIN.

| PC route | Effect |
| --- | --- |
| POST `/api/firmware-jobs/review-wifi` | Save the exact mower, fixed package, current checked image and LAN scope; require the same recent full preflight. |
| POST `/api/firmware-jobs/start-wifi` | Reserve the reviewed revision once, accept the optional private PIN, and launch one delivery worker. HTTP 202 means requested. |

The phone listener rejects both writes and can display their saved history.
Delivery and installation share one durable owner and native OS file lease.
An install route cannot start a delivery job, nor can a delivery route start an
install job. Either qualified current image may receive either fixed file pair;
delivery requires the complete firmware image to remain unchanged.

The delivery phase protocol is `fixed-wifi-delivery-phases-v1`. Each phase is
claimed before work and cannot be consumed again:

1. **Preflight:** check serial/Main, the 13 conditions (including battery at
   least 25%), detached Pico/no debugger, all 128 current image blocks and the
   original Husqvarna FOTA endpoint. Check the selected file paths. A complete
   exact cached pair is read and preserved. A partial or differing existing
   pair stops the job without deleting or overwriting those files.
2. **Listener:** for absent files only, request scoped administrator approval
   and start one bounded private LAN listener. Cached files skip this phase's
   network work. Only one accepted mower connection may run; failures do not
   cause another connection attempt.
3. **Redirect:** repeat the public conditions; authenticate service role 2;
   record ambiguity before setting the temporary PC endpoint (`5296/4`); and
   verify it with `5296/5`. Log out before operator authentication.
4. **Transfer:** check remaining PIN attempts; send `4664/4` privately once;
   require operator/advanced role; and send `5296/8` once. The native LAN link
   verifies Main and serial before a key-ID-2 service challenge-response. It
   then checks filesystem capacity and both paths' absence, writes the exact
   package/signature bytes in chunks up to 1800 bytes and acknowledges closure.
   LAN logout must report level 0. No installer or restart RPC is exposed.
5. **Restore endpoint:** stop the listener, accept only the original endpoint
   or this job's temporary value, restore Husqvarna once if needed, read it
   back and log out. A lost restore acknowledgement is never resent. Failure
   cleanup may attempt the same owned restoration only if no restore was
   previously attempted; an unrelated endpoint is preserved for inspection.
6. **Sources:** independently read both complete signed files over Bluetooth,
   compare every byte and EOF, confirm the original endpoint and log out.
7. **Image:** check all 128 firmware blocks against the same pre-image and
   repeat the public stopped/error/power/FOTA conditions.
8. **Logout:** confirm level 0. Close the link, stop the listener and verify
   removal of the owned firewall rule before accepting the whole result.

The LAN transport is **native RPC over TCP, without TLS**. Challenge-response
authenticates the PC's service access to the mower; it is not mutual TLS or a
cryptographic mower identity proof. The scoped peer, exact reported identity,
fixed signed bytes and independent Bluetooth readback all remain required.
No private service or owner signing key is sent over the network or committed.

**Signed files verified** means files are ready, not installed. The history
distinguishes **uploaded over Wi-Fi** from **already cached, verified over
Bluetooth**. Neither result changes the firmware. Installation still needs
its own fresh preflight and review. A failure after a redirect claim remains
unresolved even if partial cleanup appears successful; current read-only image
inspection does not prove endpoint cleanup. The install-only **Close job
before activation** action cannot release a delivery job. Do not replay it.

The adapters reuse sealed native handshake, authentication and file-transfer
helpers without modifying them. A separate auth counter prevents bulk file
requests from exhausting the old helper's small authentication budget before
logout; both counters share packet transaction sequencing and total bounds.
Loopback tests cover fragmented frames, wrong identity/authentication, existing
files, short writes, lost logout and denied out-of-scope operations. Simulated
worker tests cover cached/absent/partial files and restoration uncertainty.
No owner endpoint, PIN, firmware, firewall rule or mower state was changed in
this software qualification. See
[delivery qualification](verification/firmware-wifi-delivery-2026-11-12.json).

## Saved delivery failure details

Firmware history now includes **Transfer details** for a failed Wi-Fi delivery
when the owned listener has finished. It shows the last write position,
requested byte count, native result, returned length, reported logical free
space and free block count. A lost reply keeps the result and written amount
unknown. A native error or short returned length is not retried.

The worker saves terminal receipts during failure cleanup as well as success.
An observation timeout does not itself establish a terminal listener. The
public job journal keeps only validated numeric fields; paths, raw packets,
PINs, challenge/signature data and arbitrary peer text are excluded. Invalid
fields are omitted without masking the original job failure.

These details do not release job ownership, certify endpoint/file cleanup,
prove installation or enable a retry. A delivery is titled **Restore file
delivery** or **Diagnostic file delivery**, distinct from an installation.
The existing capacity threshold remains unchanged; extra diagnostics do not
qualify a near-full filesystem for a new write.

Loopback and simulated-journal checks cover refused/short writes, lost replies,
terminal-only snapshots, retained failure evidence, privacy and unchanged
one-shot ownership. The browser check shows short and unknown writes on a
phone-width read-only history view with mocked API responses. The real service,
firewall and mower were not contacted.
[Software evidence](verification/app-transfer-diagnostics-2026-11-14.json)

## Owner inventory verification

On November 10 local time, the first capture reported Main 112.3 and package
`5470181-06B_P21NA-SwPkg_112.3`, but cache discovery continued after the initial
five-second wait. Its count grew from 11 to 13 and two node identities changed.
The app rejected that list rather than presenting mixed board data.

After adding the bounded settling check, a new capture read 13 stable nodes.
The initial count, two settling observations and final count were all 13.
Every board field getter succeeded. Reported `0.0` board types and empty serials
remained intact. No PIN, service authentication, manual STOP/wake action or
Pico connection was used. This verifies inventory reading, not firmware
installation or repair of the intermittent start lockup.
