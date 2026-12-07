# Consolidated onboard logging test

Prepared December 2, 2026; corrected status December 5. The installed 5AF image
delivered one authenticated backlog batch, then stalled during mowing. The
December 3 read-only capture isolated a second client disconnect bug. Its 7CE
correction and the PC empty-status-read retry are fully offline-qualified but
not installed. Field acceptance remains **unpassed**. See the [failure receipt](verification/native-log-field-idle-failure-2026-12-03.json),
[offline qualification](verification/native-log-reconnect-offline-2026-12-03.json),
and [initial delivery receipt](verification/native-log-installed-initial-wifi-2026-12-03.json).

## What is included

1. The offline-qualified 7CE disconnect correction. It retires a session on
   the explicit generic Idle event only when no OPEN/CLOSE is pending, and only
   after the original timer resumes successfully. The owner installer must
   still pass fresh live readiness before the correction can be installed.
2. The existing recorder and authenticated saved-file delivery: position and
   position quality, heading, roll/pitch/yaw, reported slope, sensor readiness,
   speed, measured blade RPM/state, mower state/activity/error, source counters
   and restart identity. This batch does not change the source profile or format.
3. History -> Onboard Wi-Fi runs -> Saved run quality: observed source span,
   consecutive sample intervals, complete intervals with position/tilt readiness,
   per-channel availability and the last 32 error-code observations. Gaps and
   missing readings prevent continuity claims; repeated faults after gaps are
   new observations. The chart window is bounded to the newest 2,048 saved
   samples per segment (about 2.8 hours at five-second cadence); the UI reports
   when a longer session is truncated.
4. Saved collector files -> Wi-Fi delivery diagnostics: connection count,
   completed batches, last phase/failure, firmware-check progress, byte counts,
   duplicate/new files and whether a completed batch hit the 64-file limit.
   These counters reset with the PC service. Saved telemetry survives restart.
   The last completed batch and last connection can describe different attempts.
5. One-use owner form -> owner installer -> independent public 128-block
   readback -> atomic PC receiver-plan activation. The new wrapper continues
   after proven success without another PIN. The PC service must then reload
   the plan; the agent can do that locally without owner interaction.

No new telemetry channels or recorder profile are needed. The 7CE correction
does change the signed firmware image and matching restore pair. Authentication,
signatures, security preferences, keys, encryption, maps, motor controls and
other behavior are unchanged. Terrain calibration, absolute sample UTC, incident
interpretation and cutting-coverage credit remain separate work. A 30-minute
source span alone is not proof of 30 minutes of mowing or successful field
acceptance.

## Consolidated hardware run

Use the existing five acceptance criteria; keep the results separate:

| Step | Evidence required | Current status |
| --- | --- | --- |
| Install correction once | Fresh identity, expected current image, battery/storage/state gates; signed 7CE update and retained restore; 128 matching blocks; stable startup and installer retirement; independent readback and receiver plan | Pending; 5AF is installed, but the 7CE correction has not passed live preflight |
| Repeated delivery | Multiple fresh automatic connections; authenticated exact saved bytes; durable commit before ACK; no duplicate samples or PIN/Pico/BT requirement for delivery | Authenticated Wi-Fi import observed; all 1,169 stored raw files and decoded sample counts verified, with 12,911 unique sample rows; continuous reconnect and lost-ACK behavior still need the field run |
| Mow for 30 minutes | Actual mowing outside PC Bluetooth range; source intervals, required channels, missing samples and gaps reported | Existing log candidate verified: 32.34 minutes in MOWING state, 386 complete samples, 5.035 s median cadence and zero cycle gaps; owner confirmation of outdoor/out-of-Bluetooth-range context pending |
| PC outage | Stop only the receiver/service for 5 minutes; saved recording continues; automatic backlog delivery after recovery | Five-minute outage passed in compiled-client emulation; live field outage unrun |
| Wi-Fi outage | Actual mower Wi-Fi unavailable for 5 minutes, separately from the PC outage; saved recording and recovery within measured retention | Separate five-minute outage passed in compiled-client emulation; live WLAN outage unrun |
| Ordinary restart | Normal authorized mower restart; saved logs survive and upload without replay; recording segments remain distinct | Unrun |
| App persistence | PC service restart preserves actual files, source/counters, gaps, quality summary and provenance | PC-only file-index subcheck passed Dec 7. The live history API now returns all 687 samples of the selected saved session (sequences 1–687, untruncated); persistence of a future hardware run remains unrun |
| Normal operation | Normal mowing, storage cleanup and charging; no new persistent errors or changed maps/settings | Unrun |

Keep the receiver running during the mower Wi-Fi outage. The preferred method
is a router control that disconnects only the mower from WLAN, or blocks all of
its WLAN traffic including local LAN traffic, for five minutes while the PC
remains connected. A parental-control pause that blocks only internet access
does not count if the mower can still reach the local PC receiver. Record the
pause and resume times, then verify that saved logs arrive automatically after
the mower reconnects. Do not disable the PC's Wi-Fi when it is also the receiver
path, block only the receiver port, or count time outside Bluetooth range as a
Wi-Fi outage. If the router cannot isolate one client this way, choose another
real access-point outage method before starting the run. Do not count a lost
ACK as data loss when the durable duplicate is correctly re-acknowledged. Do
not infer a fault-clear time across a recording gap.

The compiled-client simulation covers the combined sequence: 30 minutes at a
five-second cadence, five minutes without the PC receiver, a simulated mower
restart, PC database reopen, then five minutes without Wi-Fi and automatic
backlog drain. It ends with 30 authenticated files and 360 unique samples across
two boot IDs, observes duplicate delivery, and releases the network owner. This
is useful offline regression evidence, not proof of actual mower behavior or a
real router outage.

### December 7 saved-run audit

The selected mower's authenticated PC inbox contains a continuous 32.34-minute
`IN_OPERATION`/`MOWING` sequence across 33 native Wi-Fi files. It has 386
complete samples, 385 consecutive intervals (5,029–5,072 ms; median 5,035 ms),
and no source-cycle gaps. Blade RPM was positive for 377 samples and its running
state was asserted for 376; position was ready/reliable/trusted for 385 samples,
tilt readiness for all 386, motion feedback for all 386, and no sample reported
an error. The prior history API cap exposed only 512 of the 687 samples in this
boot session. The current live PC service now returns the full 687 (sequences
1–687) without truncation. The capture records authenticated Wi-Fi delivery; it
does not record the mower's distance from this PC or establish that the run was
outdoors. Owner confirmation of that physical context is still required before
the 30-minute criterion can pass. See
[`verification/native-log-existing-run-2026-12-07.json`](verification/native-log-existing-run-2026-12-07.json).

The same read-only PC archive audit checked all 1,169 files for the selected
mower: every stored SHA-256 matched its raw bytes, every decoded sample count
matched the file metadata, all 12,911 source-sample rows remained in SQLite, and
`PRAGMA quick_check` returned `ok`. This verifies the current PC inbox bytes and
database integrity; it does not observe mower-side duplicate acknowledgements
or retry behavior.

### December 7 PC persistence subcheck

The PC companion was gracefully restarted while its collector reported no
active upload. It reconnected to the saved account, returned to the waiting
receiver state, and retained the same 50 saved-file metadata rows and index
fingerprint. No mower was contacted. This proves persistence of the existing PC
archive across a service restart; it does not prove that a real mowing run,
field gaps, or its quality summary survive that restart. See
[`verification/native-log-pc-service-restart-2026-12-07.json`](verification/native-log-pc-service-restart-2026-12-07.json).

## Owner installation entry point

Use `firmware-research/native_log_batch.py`. It defaults to an offline batch
check. The signed update and exact baseline restore are intentionally excluded
from this public repository. Use only the locally retained, verified recovery
pair for the target mower; do not substitute another image or publish package
bodies.

- `--prepare-form --run <new-private-form-directory>` pins the full batch helper.
- `--serve-form --run <same-directory>` starts the existing public keeper and
  one-use local owner form. No PIN is saved or passed on the command line.
- The form launches exactly one `--execute --mode diagnostic --run ...` child.
  The helper installs once, verifies/stabilizes/retires, then reads once and
  activates the local receiver plan. This is not a second firmware installation.
- `--finish-handoff --run <successful-execution-directory>` is only for a proven
  completed installation whose handoff has never been claimed. An existing
  handoff claim, uncertain close, failed read or changed plan stops the workflow.
  It never retries installation or an uncertain command automatically.
- A partial/uncertain install uses the existing dedicated recovery procedure.
  Do not discard claims, fabricate success receipts or rerun the same form.

A successful wrapper reports
`BATCH_IMAGE_AND_PLAN_VERIFIED_PC_SERVICE_RELOAD_PENDING`. It is an installation
and PC-plan result, **not** a screen, radio or field acceptance result.
The saved base installer receipt is preserved; the handoff has its own receipt.

## Reproducing the added offline checks

If the workspace is moved and `firmware-research/tools/ble-venv` is missing, recreate
it from the repository root with:

```powershell
py -3.14 -m venv firmware-research/tools/ble-venv
firmware-research/tools/ble-venv/Scripts/python.exe -m pip install -r firmware-research/requirements.txt
firmware-research/tools/ble-venv/Scripts/python.exe -B firmware-research/native_log_batch.py --check
```

The requirements pin Bleak 3.0.2 and reuse the app's pinned Python packages.
The final command is an offline check only; it does not contact the mower, open
an owner form, or install firmware.

From the repository root, use the app Python environment for
`python -B -m unittest app.server.test_collector_run_quality app.server.test_collector_history_delivery app.server.test_collector_recording_segments`.
From `firmware-research`, use the research Python environment for
`python -B -m unittest test_native_log_reconnect_host test_native_log_reconnect_form test_native_log_reconnect_form_keepalive test_native_log_batch`.
From `app`, run `npm run build` and `node --test tests/telemetryChart.test.ts`.
For the synthetic desktop/phone browser check, start Vite with
`npm exec vite -- --host 127.0.0.1 --port 8345 --strictPort`, then run `node scripts/run-logging-batch-browser.mjs`.
Windows uses installed Microsoft Edge by default; set `RML_TEST_BROWSER` to a
Playwright-supported installed browser channel when needed. Every API request
in that check is intercepted; it contacts no mower or cloud endpoint.

The original compiled-client, native-worker, signature/staging and rollback
qualification remains valid only while its exact source/input seals match.
The added PC logic and wrapper have separate fresh offline evidence.

## December 7 complete-session chart window

The selected native boot session contained 687 saved readings, but the history
API returned only the newest 512. This clipped the beginning of the recorded
mowing interval from the graph and its quality summary. The server now returns
up to 2,048 samples from a selected session and reports the total session count
and whether the chart window is truncated. This includes the complete 687-row
session while keeping larger sessions bounded. It changes only the PC history
projection and display. A synthetic browser check also verifies the complete
session label, the longer-session truncation notice, and no horizontal overflow
at phone width. No firmware, mower data, or runtime settings changed.

## December 3 host correction before installation

The first owner attempt stopped during the capacity query, before any package
creation, staging, restart or flash operation. Its exact failed capacity reply
was not retained, so a transient space failure is unconfirmed. Subsequent public
reads reported four free erase blocks, the existing minimum reserve.

A separate definite blocker was found: the current and next releases share the
same exact baseline restore filename and signed bytes. The original transfer
requires every filename to be absent, so it would reject that retained restore.
The corrected host uses `owner_package_cache.py`:

- List the four exact configured package paths.
- Verify every retained file byte-for-byte, through EOF, then positively close
  each handle before creating any absent file.
- Create and verify only absent files. Never overwrite a cached file or resume
  an uncertain write. Incorrect cache size, contents, name or signature bytes
  stop the transaction before staging.
- Keep the existing capacity, battery, identity, firmware, owner-login and
  signature gates. Record numeric capacity and the precise file-gate failure
  without recording PINs or package bodies.

This changes the PC transfer implementation. The 5AF firmware and both signed
packages are unchanged; their exact native qualification is reused. The new
transfer and complete owner transaction receive fresh separate offline checks.
Unchanged app-display evidence is reused only after its source hashes match.

The public filesystem inventory found obsolete test uploads. A fixed cleanup
removed sixteen exact signed, archived files after all remote hashes matched;
absence was verified. Both private backups were verified before removal.
It freed 2,153,736 reported used bytes. Current/next recovery pairs, ambiguous
duplicate listing names, all collector logs, maps and settings were protected.
No forced garbage collection, authentication or firmware operation was used.
The four-free-block count was unchanged immediately after cleanup.

Use only the newly qualified batch and a fresh one-use form. The previous PIN
was discarded after verified logout and positive link closure. Do not resubmit
the failed form or infer that a firmware installation already occurred.

