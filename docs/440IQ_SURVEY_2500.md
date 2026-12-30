# 2.5-second terrain survey candidate

The survey candidate is based on the working `7ce267b0` firmware. Its full
SHA-256 is `7d34778d34cc34cbae7acfe0b8ece7b03e2efa161474bea93d6bedd43f22ac61`.
The candidate is installed. Independent readback matched all 128 blocks, a
fresh minute of twelve version reads passed, and native installer retirement
was acknowledged. Paused Wi-Fi logs measured a 2,531 ms median native interval.
A bounded Back field survey and a five-minute PC receiver outage passed.
The mower reports parked in maintenance mode at 38% battery. Physical display
and destination inspection remain unrun. See the
[sanitized live verification](verification/survey-2500-live-20261215.json).

The custom logger accepts either 5,000 or 2,500 milliseconds in its runtime
context. After checking the complete owned channel 8 profile, it sets only the
runtime repeat interval to 2,500 milliseconds. The native scheduler reads that
field before scheduling the next repeat. The first sample can use the original
five-second interval. Existing authentication, signing, safety requirements,
saved settings, settings writers and their permissions are preserved.

Installation requires no saved configuration change or privileged settings
login. The custom runtime context is rebuilt after each ordinary restart and
the matching logger applies the faster repeat interval. Verify several complete
files using native ticks, sequence continuity and actual upload receipts.

The firmware restore is the exact `7ce267b0` image, including the working Wi-Fi
client. Its normal startup rebuilds the runtime context from the unchanged
5,000-millisecond saved settings. An old restore from an earlier logging
experiment is unsuitable for this pair.

`prepare_survey_logger.py` builds the fixed image and unsigned package pair.
`survey_logger_release.py` seals sources, verifies offline proofs and uses the
existing protected owner key. `survey_logger_host.py` binds the same ordinary
owner installer to the new pair. Private artifacts and signatures are excluded
from Git. No key or transport policy change is introduced.

`test_survey_logger.py` exercises the actual custom maintenance instructions
and native scheduler load. `test_survey_worker.py` reuses the native worker
and loader fixtures with an exact current-image restore. Sector 7 is unchanged
and therefore requires no erase during the successful forward or restore run.
The worker fixtures model peripheral and storage operations. They do not prove
recovery after physical power loss.

The PC receiver admits the new image only after all 128 image blocks and the
device identity match an independent readback. The receiver plan must be
activated after that verification, then the PC service reloaded. Do not treat
an accepted installation request as evidence of a completed installation.

Field acceptance requires measured intervals near 2.5 seconds, repeated
automatic Wi-Fi uploads, exact sample identities across a receiver disconnect,
and an ordinary mower restart with recording restored. A bounded Back survey
then compares newly measured cells against the existing survey. Timed area
overrides expire and can return to the regular schedule, so observe the expiry
and park the mower rather than assuming it remains restricted to Back.

The first offline candidate used a separate settings migration. It was never
installed. Its signed files are retained under the original private directory.
Revision 02 removes that migration and reduces the firmware delta to 111 bytes
inside the owned logger routine and application checksums.

## Timing correction for error 161

This update is separate from the installed December 15 survey image.
The [December 28 trace](440IQ_MANUAL_ACTION_AND_RECOVERY.md#what-happened-on-the-evening-trip)
captured an unexpected transition back to preparing to undock. Long
position gaps and CAN overflows repeatedly coincided with the second
sample of a file. In a stationary 360-sample subset, 17 intervals exceeded
2.8 seconds. All followed sample two. The same window had 34 CAN overflow
reports, 17 late boundary checks and 17 position timing warnings.

### Cause under test

The old maintenance callback could run 16 delivery polls before returning.
A saved 782-byte file required selection and two reads in a single sample
callback. Even an empty queue made the old code poll storage. The new
callback reads a short in-memory status and does no file selection, read,
close, retry or packet preparation. An initial session checks for retained
data. Subsequent session offers are scheduled three samples after the
flush slot, with a 25-second minimum and a 60-second fallback subject to
the existing cooldown and ownership rules.

The PC already verifies the full image and advances the file reader one
poll per request. That path now does all file preparation. ACKs still
follow durable PC commits. The PC reports maximum round-trip time for
polls, first fragments and later fragments in the last session diagnostic.
These times include transport and scheduling. They do not measure flash
latency directly. The existing native recorder, 2.5-second survey setting,
12-sample flush, safety logic and firmware protections are unchanged.

### Offline evidence and limits

The candidate digest is `f91949a140baca9106719f80a1e3ac6a962cbf33f7f11366eae763848453172c`.
The restore is the exact installed survey image `7d34778d…`. The 2,830
changed bytes are confined to the compiled logger and two checksums.
Existing hook locations and the entire first 23 sectors are identical.

* `test_pull_timing.py` injected 120 ms per selection and 180 ms per
  read. On the same simulated cycle, the original ARM callback incurred
  480 ms in source calls. The candidate made zero such calls. These
  modeled costs establish the scheduling difference only. The hardware
  capture cannot apportion time among storage, native scheduling and
  connection setup.
* A 30-minute recording fixture delivered 720 distinct cycles in 60 files
  through the compiled client and PC importer. It modeled separate
  five-minute PC and radio outages, then drained the retained files.
  No PC read requested multiple source selections or reads at once.
* `test_pull_loopback.py` passed two synthetic files through the compiled
  client callbacks and a real PC loopback listener. The importer stored
  24 samples and acknowledged both files. This used a simulated radio.
* The exact worker and loader restored the original image in simulated
  flash. The emulated native staging routine accepted both signed packages
  and rejected an altered signature before storage. The fake owner peer
  with error 161 stopped the installer before login or writes. These are
  offline checks. Keep binaries, owner identity, source logs and raw
  receipts under the private directory.

### Stationary comparison required

Clear any active fault normally. Keep the mower stopped and use the
standard owner workflow only after a fresh preflight. Activate the new
PC plan only after independent 128-block readback. Confirm startup,
installer retirement and normal display behavior before measuring.

Collect at least 360 complete stationary samples and closed Main logs
covering the same period. Use `firmware-research/check_pull_timing.py`
with the closed-log directories and `--since` / `--until` PC receipt
timestamps in UTC. It uses the mower clock to select the corresponding
debug interval. For the historical control, use 2026-12-29T03:36 to
2026-12-29T03:51 UTC. Do not combine boots or include a log download
in the measured window.

Check all sample slots. Reject a shift of the delay to a connection or
PC read. Require continuous delivered cycles, no intervals over 2.8 s,
no CAN overflow, charger interruption, timing warnings or unexpected
movement. Check PC read timings and actual session delivery. A clean
stationary comparison alone cannot qualify travel. If delays persist,
separate native recording from transfer in a stationary control before
any navigation work.

## PC app installation for the timing correction

Use the PC app's **Firmware → Firmware installation jobs** for owner approval,
PIN entry and progress. The diagnostic text patch and its Wi-Fi file delivery
buttons are for an earlier image. Do not select either for the timing fix.

The first standalone transfer stopped at the third path check after a
successful owner login. It created no files and sent no stage or restart.
Logout and link closure were confirmed. The previous survey update is now
the exact restore. Its local payload and signature match byte for byte.
The app worker verifies both retained files on the mower through EOF and
close before creating either new file. It fails closed on a missing or
changed restore, an existing update path, or an uncertain reply.

1. Check the live mower state. Run a fresh public `pull_logger_host.py
   --preflight` in a new private execution directory. Within 90 seconds
   of its start, run `app_pull_worker.py --review <path-to-result.json>`
   locally. The receipt must match the configured mower, both image
   identities, all 128 installed blocks and the exact sealed release.
   A receipt can create one review. A review expires after 15 minutes.
2. On the PC select **Review logger timing update**. Confirm the physical
   setup and use **Install logger timing update** once. Only this explicit
   action sends the one-use PIN to the owner worker. The app stores the
   job and progress in the existing journal. The signed files transfer
   over Bluetooth. Wi-Fi carries the survey logs.
3. Check the saved steps, byte counts and verified image. A worker
   reservation, file transfer or restart alone cannot complete the job.
   The worker must verify both images, stage and restart acknowledgements,
   a stable minute, installer retirement and link closure. Do not replay
   an uncertain attempt. Keep the signed restore available locally.
4. Use the independent readback and PC plan activation above. Screen
   behavior, Wi-Fi reception and stationary timing need separate checks.

The app path is specific to this signed timing correction. The exact
restore remains available through the separate qualified restore worker.

### Timing update installation, December 28 local time

The app verified both retained restore files, wrote 266,496 new bytes
and checked 532,992 bytes across all four files. Main acknowledged
staging and restart once. The Bluetooth link timed out before the
first post-restart identity response. The app kept the job uncertain.

For this specific interruption, `app_pull_observation.py` accepts only
the original job and the matching activation records. Its `inspect`
operation records a new identity and full readback. The offline `check`
validates that receipt. The `finish` operation observes startup again
and claims installer retirement once under the app's native device lock.
It preserves the interrupted receipt. None of these operations sends
another PIN, upload, stage or restart. A partial readback, an uncertain
activation or an existing retirement claim prevents continuation.

Both independent reads matched all 128 target blocks. Twelve version
checks passed over one minute. Main acknowledged retirement, Bluetooth
closed and the app marked the job verified. The PC receiver then switched
to the verified timing image and resumed Wi-Fi delivery. The owner was
away, so there was no visual check of the display.

### Stationary timing result, December 29 UTC

After backlog delivery we selected cycles 276 through 635 of the running
boot before the comparison finished. They arrived over Wi-Fi in 30 files
across 30 sessions. Every cycle was present once. The mower reported zero
travel speed, zero blade rotation and no active error throughout. We waited
for the window to finish before downloading debug logs over Bluetooth.

| Metric | Earlier survey | Timing update |
|---|---:|---:|
| Consecutive stationary samples | 360 | 360 |
| Source span (ms) | 918,514 | 908,657 |
| Median interval (ms) | 2,534 | 2,531 |
| Maximum interval (ms) | 3,057 | 2,536 |
| Intervals over 2,800 ms | 17 | 0 |
| CAN overflow reports | 34 | 0 |
| Late boundary checks | 17 | 0 |
| Position timing warnings | 17 | 0 |
| Charger proxy unready reports | 42 | 0 |

For replay, use the timing checker above with receipt bounds
`2026-12-29T05:52:20` inclusive and `2026-12-29T06:07:05` exclusive.
Supply just one copy each of closed Main logs 107591 through 107593.
These files bracket all 360 samples on the mower clock. The window had
677 debug entries and no unexpected charger connection. Across these
sessions the longest PC poll round trip was 307.6 ms, first fragment
205.8 ms and later fragment 91.0 ms. No sample slot showed a late
interval, including the new connection slot.

The stationary test passed. The earlier sample set was collected during
error 161 and the new one after the error cleared. This comparison cannot
prove the cause of the fault or establish performance during travel.
One subsequent Park command changed mode to Home. A fresh native read
reported Stopped, PIN entry and software STOP as the only active wheel
block. No return trip or docking was verified.

## December 30 stationary check with the installed logger

Use the existing Main 112.3 timing image `f91949a1…` above. No install,
restart, motion request or change to any safety gate was needed. The
offline release check verified both signed packages, and the saved
128-block readback matched the PC receiver plan. The existing restore
returns to `7d34778d…` and would undo the timing fix. A future change
needs its own verified pair restoring the current `f91949a1…` exactly.

Allow about 15 minutes plus delivery time. The PC receiver automatically
checks the selected mower and 128 image blocks, saves each 12-sample
file before acknowledging it and records a mower clock reading. Check
one boot for consecutive complete cycles, zero reported travel and blade
speed, and a clock anchor for each file. Reject gaps or a build mismatch.
Compare source times with native reads. File arrival can lag a state change.

* December 30, 18:14–18:30 UTC receipt window, cycles 34920–35279.
  All 360 samples were Stopped with error 0 and both speeds zero. All
  30 files had clock anchors. Source span was 908,755 ms, median interval
  2,531 ms and maximum 2,538 ms. The largest estimated upper bound on
  delivery delay **for a file's last sample** was 56,772 ms. Earlier
  samples can be older. At 18:32:40 UTC another verified Wi-Fi session
  delivered 12 new samples while the cloud report was 606 seconds old.
* December 29 before the timing update, 04:02:29–04:02:53 UTC.
  All 103 saved Bluetooth reads succeeded. All eight error reads returned
  161, software STOP was inactive and no wheel block was reported. Seven
  Wi-Fi samples (15616–15622) recorded Error/161 and arrived at 04:03:37.
* December 29 after the update, 06:09:23–06:09:31 UTC. All 26 reads
  succeeded. Software STOP was active and the only reported wheel block.
  Sample 713 recorded Stopped/0 and arrived at 06:10:34.

For both comparisons the full estimated sample time range fell at least
two seconds inside the Bluetooth capture, using each file's clock offset
bounds and allowing for whole-second timestamps. This aligns windows,
not individual sensor readings. Diagnostics responded in both cases.
Neither the physical cause of STOP nor permission to move follows from
these records. No fault was induced and no automatic recovery was tested.

Reopen the communications investigation on a natural fault with this
build. Preserve the fault, compare a fresh verified Wi-Fi exchange with
the same interval's supported status and gate reads, and record any
unanswered request. A stale cloud report alone cannot establish a
firmware freeze. Physical STOP provenance still needs independent switch
evidence. Keep all interlocks in force.

### Passive alert coverage

With the updated PC service running and the live mower selected, the
recorder checks its local Wi-Fi inbox every 15 seconds independently of
cloud refresh. Events & alerts keeps a notice for a fresh native Error
state (8) with a positive code, even if cloud data has expired. It checks
the selected identity, complete final sample, same-file clock exchange
and full estimated source interval against the three-minute freshness
window. Repeated files and superseded reports do not page again. A
later change records an observation only. Stopped/0 cannot establish
physical STOP or clearance. Desktop notifications require the open PC
app, browser permission and enabled notification preferences.

Use the event's boot, segment and cycle to locate the surrounding
authenticated samples. The inbox retains earlier and later recordings
even for short faults missed between file tails. The clock reply and
receipt establish a working transfer at that time. They cannot explain
a later disconnect. Position quality flags do not identify correction
age or which receiver lost satellites. Separate nearby diagnostic reads
are still required for independent STOP and detailed EPOS evidence.
Battery and charging are cloud observations with their own timestamps.
The existing 20%, 10% and 5% notices require a fresh report without
confirmed charging. A stale cloud reading cannot establish low reserve.

Offline replay of 16 saved files from the two December 29 windows with
expired cloud data produced one error 161 notice and one subsequent
state change. No replayed command, gate release or recovery was needed.

### December 30 firmware candidate and next hardware check

The installed logger offers a transfer at slot 4 of each 12-sample
rotation. In the ARM emulator, holding the source lock for just that
sample delayed the next offer by 30 seconds. This was an injected lock
conflict. The historical error 161 log has no lock trace that proves
this happened on the mower.

The offline candidate allows slot 5 too. The 25-second minimum, 60-second
fallback, backoff, pending-operation checks, native client priority,
separate file writer and one-rotation file hold remain intact. The normal
cadence stays unchanged. With the same one-slot conflict, the next offer
came 2.5 seconds later. Both slots busy still cost a full rotation. This
does not eliminate file buffering or fix error 161.

| Private artifact | SHA-256 |
|---|---|
| ARM logger client, 5,864 bytes | `54d1a51ac5da3bc0102e237c339d2fd2ce80a3e8eac09968ff5677feac058165` |
| Main 112.3 candidate | `f2a48a026fcf20e8fdeeb22b8fbbcd789f673a417b7f9ce57113ed9a0eab4bb0` |
| Exact current image and restore target | `f91949a140baca9106719f80a1e3ac6a962cbf33f7f11366eae763848453172c` |
| Candidate payload, detached signature | `2957d89e924616d8077d4da5530d08f385a6d7a60384ad261cb5e9d89908dcb7` |
| Restore payload, detached signature | `5f3e591b6daca8cc0c7738d27b0d30adc3753b7f32ff262971676b1e013ee846` |

From `firmware-research`, with the private prerequisites and ARM GNU
14.3.Rel1 available, run `prepare_late_offer.py` once in a fresh output
directory. It preserves the prior release and refuses an existing output.
The private pair manifest lists every changed offset. Only 47 bytes in
the owned maintenance tick and two checksum bytes changed. No entry point,
controller, interlock, settings, recorder schema or trust policy changed.

Set `RML_NATIVE_BUILD` to the absolute path of
`private/station-161/late-offer-01/build`. Run `python -B -m unittest
test_late_offer test_capture_station_fault test_native_log_reconnect` in
the existing BLE environment. The emulator rewrote only sector 23 in
each direction and compared all 2,097,152 bytes. The saved 508-byte
error 161 and 521-byte STOP files transferred intact through the emulated
client with a fixture peer. Gate masks were 513 and 773 respectively.
The November service record independently showed a released switch with
software STOP and both acknowledgement locks active (781). These are
different observations. No old switch reading applies to the current
mower. The ARM review held on explicit STOP, missing release, missing
clearance, stale samples and error 161.

**First useful live check** takes about 15–40 seconds. Use the existing
image with the mower stopped, no maintenance or controls in progress,
a fresh stationary Wi-Fi tail and a non-conflicting cloud report. First
confirm the registered mower advertises nearby. The fixed public
`capture_station_fault.py --stationary` mode only checks the schema unless
explicitly executed. One authorized capture reads two sets bracketed by
state, error, travel speed and blade speed. Reject mismatched identity,
state changes, motion or missing replies. Retain individual reply times.
Compare software STOP, the wheel and blade blocks, RTK, reference link
and the separate correction receipt, use and stability booleans. Check for
advancing GNSS epochs against the PC clock. The three-second freshness
limit is a diagnostic screen only. GNSS time cannot date a local EPOS fix.
Correction age, independent wheel times and physical STOP remain unknown
on this public interface. No change to the Wi-Fi receiver protocol.

The first attempt timed out before Bluetooth identity with zero replies.
No matching advertisement appeared during a subsequent 12-second passive
check. Wi-Fi cycles 40008–40043 stayed consecutive and stopped. Resume
when visibility changes. No PIN, movement, firmware or fault induction
is needed for this check.

**Installation remains unqualified.** First establish a field need for
the extra slot through missed-offer evidence or a supervised timing trial.
The offline signature and test records are separate from live admission.
The deployed app and receiver do not yet accept this pair. Require explicit approval,
supervision, a stationary fault-free mower, no driver, adequate charge
for both directions, verified current image and retained exact restore.
Verify all 128 blocks before and after restart, normal display and intact
gate behavior. Compare 360 stationary samples and closed debug logs with
the baseline above. Reject gaps, intervals over 2.8 seconds, CAN or timing
regressions, unexpected control changes or loss of the native connection.
On regression stop the trial. Restore only from a known matching candidate
through the authorized workflow and verify the entire current image.
If identity, power or installation state is uncertain, preserve evidence
and resolve it before any write. No movement trial follows from this test.

#### Offline acceptance of the unsigned pair

Run `python -B -m unittest test_late_offer_acceptance` from the same
environment. The test pins both 266,240-byte payloads independently of
the pair manifest. The only differing 16 KiB blocks are 123 and 127
(zero-based). The receiver's ordered block list fingerprints are
`2464f0885a5d02f63c05d09db093e523a720709eb70d7c3b2900a23f123eab29`
for the installed image and
`7aeb04adabf4d0c9a59219a3c73b3198bbe3cc4110368a8a9d049a60fac2efca`
for the candidate. Both full lists passed the receiver readback validator
in memory. A missing block, the opposite list, or either changed block
alone from the opposite image failed in both directions.

The archived loader accepted each exact payload and rejected each
corrupted copy in emulation. Modeled identity and protection failures
stopped before erase. Unlock, erase, program, silent write loss and busy
timeout faults never marked flash ready. These checks do not establish
cold power-loss recovery. The simulated PC and radio outages recovered
all 720 samples in order from 60 files on the candidate.

The in-memory owner transport used the actual payloads with dummy
signature companions. Error 161, active driver ownership and battery
below 25% blocked login. A mismatched file read prevented staging.
The clean fixture copied all four files, then a separate restore fixture
verified the retained files with zero file writes. This tested transport
only. See the separate signed check below.

**Deployed release.** The app worker expects the previous restore
`cxu-eb1373d4074c8136.bin`. This pair requires
`cxu-5f3e591b6daca8cc.bin` and its own matching signature. Presence on
the mower is unknown. Never substitute the old restore or claim the new
one is retained without full verification. The deployed receiver still excludes
the candidate. No live plan, admission rule or firmware was changed.

#### PC workflow qualification with a mock radio

Run `python -B -m unittest test_late_offer_app` in the existing firmware
environment with the local app dependencies and matching receiver profile.
The test reads the profile locally and uses a temporary journal, image
directory and inbox. The package manifest digest is
`2e1e290aa3eb4e55a5ae53b218f50c37fbe03cbfc8db2c684ec3d7babdba9ee3`.
The test binds each direction separately. Only the test process supplies
the mock release, signature companions, launcher handoff, simulated time,
receiver admission and device replies. No socket or radio is needed.

The app endpoint reserved one job on duplicate submission. The worker
copied and checked 532,992 bytes for the update. Rollback checked all
532,992 bytes without rewriting any package file. The earlier signed
release keeps its original 266,496-byte write limit. A lost staging
reply left the job uncertain with no restart or automatic retry.
After an acknowledged rollback restart, a simulated disconnect left the
job unresolved. A partial independent read was rejected. Only a full
readback and the remaining observation and retirement checks completed
the job. No second restart was issued and the original receipt stayed
byte-identical.
The receiver rejected incomplete, mixed and opposite image proofs.
An interruption before atomic replacement preserved the old plan in
both directions. Three simulated files survived both switches exactly,
including delivery of duplicates. A wrong block on the wire prevented
any file request or acknowledgement.

#### Signed offline release

In the firmware environment, `late_offer_release.py` sealed the initial
47 checks and 59 source hashes, then used the existing local owner signer
for the two fixed payloads. The manifest remains the original unsigned
build record. The signatures are separate. The release verifier checks
the current sources, the private build and pair manifests, both source
and target images, the existing public identity and both receipts.

| Private evidence | SHA-256 or fingerprint |
|---|---|
| Sealed release | `fafd2a63baf1e48464c9153369a7b430c0ce7fcedbcc5b9413397cecdb2a6311` |
| Four file names and hashes, app fingerprint | `9242615c720fbe9e1f8900ba3c93aea16259b7ee062ca0c4174ec7e1727cc050` |
| Signed qualification record | `c5e876514eb2a1743642cd5bd2c051f11a21397390d05b0b849301f0c912a30e` |

The emulated native verifier staged both exact signed payloads and
committed each header last. A damaged signature on the separate inert
fixture failed before storage. Retirement reported both simulated success
and failure correctly. The PC workflow above passed again with the exact
four signed files, including interrupted staging and a disconnected
restore. The mock peer, temporary receiver plan and simulated storage
do not establish actual radio performance or recovery from power loss.

To check the saved evidence without signing again, run
`python -B -m unittest test_late_offer_release` in `firmware-research`.
The test binds this specific local run, including the temporary Windows
build input, both ordered block lists and the original proof files.
Keep the private payloads, signatures, receipts and captures local.

The signed preflight replay checked both directions with the PIN
preference enabled. Stopped and Paused returned all 128 blocks without
login. Error 161, driver ownership, 24% battery, an ineligible state,
non-idle FOTA, not ready, applying an update or wrong image prevented
login and file access. Stationary review never grants movement permission.

#### Offline app and receiver binding

Run `python -B test_late_offer_binding.py` from `firmware-research`
with the sealed private artifacts. The review package is
`private/station-161/late-offer-01/offline-app-binding-v1.json`,
SHA-256 `1f2f7cd2f2fc95ab2d024436d48f194a496f1412fff5922fce3b99ba51608fc0`.
It pins the signed file set, proof, two directional installer contracts,
write limits and corresponding receiver images and ordered block hashes.
It carries no authorization, PIN, key, hardware receipt or active plan.
The running service does not load it.

The isolated app test used the packaged contracts with a fake radio,
temporary journal and receiver. It verified the full write and read-only
retained restore, rejected swapped directions and truncation, preserved
all three sample files, and stopped after a lost staging reply. A separate
disconnect after the rollback restart required complete independent
readback. The test leaves active admission unchanged. The separate
[charger observer](440IQ_MANUAL_ACTION_AND_RECOVERY.md#charger-decision-observer-offline-only)
is outside these image hashes.

Before a live trial, review the two fixed bindings and the separate
receiver admission change. Confirm the restore path independently.
Only after an owner-approved stationary
trial and fresh readback may the PC switch its active plan. Never reuse
a mock job, receipt, PIN, companion or plan on the live PC.

The next hardware check is still the short read on the installed image
above, once Bluetooth visibility is established. It requires no installation.
For a later authorized field trial, read the exact image before review,
require a fresh preflight, confirm the Pico is detached and the mower
is supervised and stopped in a safe space. Require at least 25% charge
with margin for rollback, idle FOTA, no driver or error, no conflicting
work, and sufficient free space with all four reserved names absent.
An existing or partial file stops the fresh transfer. Use the PC app
for one owner approval per direction. After any uncertain stage or
restart, preserve the journal and establish actual state first.

#### What the stored position and STOP reports establish

On December 29 at 04:00:25 UTC, the identity-checked capture reported
29 GNSS satellites, zero RTK satellites and no RTK fix while local
position still reported reliable. At 04:02:40 UTC it reported 28 GNSS
satellites and a fixed RTK solution. All four RTK readings in that later
capture were fixed, with 16–17 satellites. Both captures were bracketed
by error 161. Only the later capture included software STOP (inactive).
These sequential observations cannot establish the fault's cause,
continuous reception, physical STOP state or independent correction age.

Five of nine decoded historical position reports with GNSS time had
receiver epochs ahead of PC receipt. Two November 3 reports advanced
by seven seconds on both GNSS clocks but were 1,188 and 777 ms ahead
of the PC. Stationary diagnostics distinguish advancing epochs from
passing the freshness screen. Do not adjust the PC clock or infer local
EPOS acquisition time from these samples.

The verified November 2 comparison has physical STOP released in both
windows. Software STOP and both two-action latches changed from active
to inactive. Deactivation blocking remained true in both. That field
alone cannot identify a button press or authorize a restart.

## Earlier December 15 survey result

The initial startup observer lost Bluetooth after four image blocks. A fresh
independent read matched all 128 target blocks. A separate continuation then
completed twelve version reads over a minute, acknowledged native installer
retirement and closed its link. There was one installation and one activation.
The actual adapter copied packages over paced Bluetooth. The normal owner
signature and staging process was reused. Automatic log delivery uses Wi-Fi.

The field archive contains 722 complete samples over 1,841,264 native
milliseconds, with no sequence gaps and error code zero throughout. Of those,
711 report Mowing activity. The longest uninterrupted Mowing run contains 625
samples over 1,593,920 ms, with a 2,535 ms median and 3,112 ms maximum interval.
All 625 logged positions in that run fall inside the registered Back polygon.
These are source activity reports and registered positions. Absolute acquisition
time and terrain angle calibration remain unqualified.

After the PC receiver was stopped for five minutes, automatic delivery recovered
145 complete samples spanning 366,093 native milliseconds with zero sequence
gaps. No mower controls or restart were needed for recovery. This is a PC
outage result. Actual mower WLAN disassociation remains untested.

Back gained 23 previously unsampled one-metre cells. Steady-travel measured
cells in Back increased from 197 to 202. Whole-map raw coverage increased from
1,435 to 1,475 of 3,860 cells, including samples during travel. Additional
readings also revealed more conflicts, so added samples alone do not establish
greater terrain accuracy. Full terrain coverage remains incomplete.

The current recovery pair, existing protected owner key, saved map and a
consistent log database snapshot were copied to a local backup under the
owner's Windows profile on C because the E backup drive was absent. The initial
backup verified 99 files, 163,634,048 bytes and 37,765 collector samples. Private
keys, device positions, raw packets and full firmware remain excluded from Git.

## Stationary tilt reference check, 2026-12-15

The owner checked the level surface in both directions with a spirit level.
Three stopped samples established roll/pitch offsets of -0.6 and -1.3 degrees.
An independently measured 10.5-inch rise over a 48-inch horizontal run gives
12.339 degrees. The first incline capture measured 12.502 degrees after level
offset correction. Its fitted tangent scale is 0.986595.

Three further samples on the same plane with the mower turned approximately
90 degrees measured 11.950 degrees after applying that scale. The independent
cross-check error is 0.389 degrees, within the existing 1.5-degree limit.
Both incline captures had zero wheel/blade speeds, unchanged wheel counters,
and stable tilt readings. The owner reported a possible diagonal position in
the first capture; a precise downhill alignment is unnecessary for this
magnitude-only check. The app saved the three references and calibration;
an independent API readback matched the saved revision.
See the [sanitized reference check](verification/stationary-tilt-live-20261215.json).

This accepts stationary magnitude near the reference angle. Absolute downhill
bearing, dynamic effects, and the historical collector planning layer remain
unqualified. No firmware, mower settings, safety gates or navigation behavior
were changed.

The owner subsequently returned the mower to the lawn. A single remote
whole-lawn start was accepted, but native software STOP and release blocking
remained active. Fresh public start-gate reads identified STOP as the wheel
block, with no lift, tilt, collision or reported fault. The owner entered the
PIN and used normal local Mow/All/START controls. Satellite acquisition then
cleared and the cloud reported Mowing in All. The next verified Wi-Fi file
contained 12 complete samples: all 12 reported native Mowing activity, reliable
positioning and blade speed above 1,000 rpm; nine reported positive wheel speed.
Its median native sample interval was 2,535 ms. No fault was reported.
This verifies the start of the remaining survey, not completion of the lawn map.
