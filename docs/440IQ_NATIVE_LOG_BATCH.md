# Consolidated onboard logging test

Prepared December 2, 2026; live status updated December 3. The 5AF reconnect
correction is installed, fully read back, startup-checked and retired from its
installer. Initial authenticated Wi-Fi delivery reached the PC app. All five
complete field criteria remain **unpassed**; the outdoor mowing and outage
run is pending. [Live evidence](verification/native-log-installed-initial-wifi-2026-12-03.json).

## What is included

1. The qualified 5AF disconnect correction. Native terminal receipts and idle
   state must agree before the client releases its socket. It retains ownership
   of a genuinely unanswered accepted operation instead of replaying it.
2. The existing recorder and authenticated saved-file delivery: position and
   position quality, heading, roll/pitch/yaw, reported slope, sensor readiness,
   speed, measured blade RPM/state, mower state/activity/error, source counters
   and restart identity. This batch does not change the source profile or format.
3. History -> Onboard Wi-Fi runs -> Saved run quality: observed source span,
   consecutive sample intervals, complete intervals with position/tilt readiness,
   per-channel availability and the last 32 error-code observations. Gaps and
   missing readings prevent continuity claims; repeated faults after gaps are
   new observations. The window is bounded to 512 saved samples per segment.
4. Saved collector files -> Wi-Fi delivery diagnostics: connection count,
   completed batches, last phase/failure, firmware-check progress, byte counts,
   duplicate/new files and whether a completed batch hit the 64-file limit.
   These counters reset with the PC service. Saved telemetry survives restart.
   The last completed batch and last connection can describe different attempts.
5. One-use owner form -> owner installer -> independent public 128-block
   readback -> atomic PC receiver-plan activation. The new wrapper continues
   after proven success without another PIN. The PC service must then reload
   the plan; the agent can do that locally without owner interaction.

No new firmware instrumentation is needed: the qualified image and its signed
update/restore bytes are unchanged. Authentication, signatures, security
preferences, keys, encryption, maps, motor controls and other behavior are
unchanged. Terrain calibration, absolute sample UTC, incident interpretation
and cutting-coverage credit remain separate work. A 30-minute source span alone
is not proof of 30 minutes of mowing or successful field acceptance.

## Consolidated hardware run

Use the existing five acceptance criteria; keep the results separate:

| Step | Evidence required | Current status |
| --- | --- | --- |
| Install once | Fresh identity, expected current image, battery/storage/state gates; signed update and retained restore; 128 matching blocks; stable startup and installer retirement; independent readback and receiver plan | Passed; one stage and one restart |
| Repeated delivery | Multiple fresh automatic connections; authenticated exact saved bytes; durable commit before ACK; no duplicate samples or PIN/Pico/BT requirement for delivery | Initial batch observed; continuous criterion pending |
| Mow for 30 minutes | Actual mowing outside PC Bluetooth range; source intervals, required channels, missing samples and gaps reported | Unrun |
| PC outage | Stop only the receiver/service for 5 minutes; saved recording continues; automatic backlog delivery after recovery | Unrun |
| Wi-Fi outage | Actual mower Wi-Fi unavailable for 5 minutes, separately from the PC outage; saved recording and recovery within measured retention | Unrun |
| Ordinary restart | Normal authorized mower restart; saved logs survive and upload without replay; recording segments remain distinct | Unrun |
| App persistence | PC service restart preserves actual files, source/counters, gaps, quality summary and provenance | Unrun on hardware |
| Normal operation | Normal mowing, storage cleanup and charging; no new persistent errors or changed maps/settings | Unrun |

Keep the receiver running during the mower Wi-Fi outage. A blocked listener
port, synthetic outage or silence outside Wi-Fi range does not by itself prove
that Wi-Fi was disabled. Choose the real network outage method before the run;
if owner router access is needed, batch that intervention with the field run.
Do not count a lost ACK as data loss when the durable duplicate is correctly
re-acknowledged. Do not infer a fault-clear time across a recording gap.

## Owner installation entry point

Use `firmware-research/native_log_batch.py`. It defaults to an offline batch
check. The fixed qualified update and baseline restore remain in the private
revision 04 artifacts; recover them from the verified private backup if needed.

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
