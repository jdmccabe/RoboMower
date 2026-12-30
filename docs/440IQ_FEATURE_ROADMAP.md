# 440 iQ improvement roadmap

Updated December 28, 2026. The roadmap records requested improvements, implementation
progress and the remaining acceptance tests.

[Automatic detours and turn sites](YARD_SIMULATOR.md#automatic-detours-and-turn-sites)
passed the saved-yard simulation. In six damp comparisons the planner
reduced sharp pivots on measured slopes of at least 10° from 419 to
380. Each trip retained full modeled coverage and added under 0.4%
blade-off travel. Under constant slick assumptions all six returned
without stalls. Two covered everything. Four deferred up to 1.09% of
the original target. An explicit damp follow-up finished each remaining
cut. Some tiles exceed available grip even in a straight line. Full
constant-slick coverage remains infeasible under these assumptions.

The [traction milestone](YARD_SIMULATOR.md#traction-and-slip) passed in
simulation. In six paired damp trials with the same optimized courses,
four uncontrolled trips stalled while pivoting on measured slopes of 10°
or more. All six controlled trips covered the modeled reachable grass and
returned to the charger. Partial slip remained on the steepest terrain.
The slick stress test held before a near-stall and reported the unfinished
cut. A separate replay of six routes under slick assumptions had four
holds and two completions. The next field comparison needs independent
wheel motion and ground motion on matched turns. Grip is assumed and
the simulation does not yet model sideways sliding. No controller was installed.

December 18 route optimization passed offline on the three saved work areas.
The two patterns retained full modeled coverage. Across the six paired trials,
sharp pivots fell 29%, measured steep pivots fell 40%, blade-off distance fell
43% and extra cutting fell 32%. These are pooled comparisons of alternate
plans, not actual lawn performance. Simulated cuts can be saved partway,
replanned after area or exclusion changes and resumed by age. The tests
included adding and removing a keep-out and expanding the work area.
Physical tracking, traction and costs remain unverified.

The [yard simulator](YARD_SIMULATOR.md) runs local pattern experiments on
the saved map. The first continuous route milestone passed in simulation
for both patterns across three work areas. All six trips used the registered
blade-off docking line, returned to the charger and covered the modeled
reachable grass. The station itself overlaps a stay-out, so each result
reports that exception. The app shows disconnected grass and unavailable
edges separately. Playback and virtual visit ages use a separate clock. The next
physical comparison needs matched runs to validate turn time, traction and
transfer costs. Full production navigation emulation remains open.

December 16 coverage correction: the owner clarified that coverage should show
**whole-tile last mower visits**, regardless of blade state. The Coverage overlay
now uses reliable position history, fills crossed tiles along short continuous
tracks, colors every dated 1 m tile, and leaves undated tiles gray. It does
not display blade events or cutter footprints. Hour/day age bands and elapsed
hover/tap labels replace the narrow strip display. The earlier strip-engine
checkpoint below is historical, not the current overlay's behavior.

December 16 last-cut checkpoint: the PC app now derives estimated dated strips
from timed native Wi-Fi samples, with automatic refresh and point/tap lookup.
Read-only clock/dimension observations persist in the private inbox. Live map
rendering, saved-log reconstruction and continuing delivery passed; physical
per-square cutting accuracy remains unmeasured. Older unanchored recordings
remain undated. No firmware or mower settings changed.
[Implementation and verification limits](APP_LAST_CUT_MAP.md).
Terrain now uses [directional grayscale tiles](APP_TERRAIN_GRADIENTS.md), with
estimated downhill direction from the saved physical poses and checked native
headings where available. Unknown directions remain explicit. This is PC
display/planning evidence, not acceptance of autonomous terrain routing.

December 7 offline checkpoint: the fixed framed7/23 diagnostic and exact restore
still pass their byte, signature and signed-release checks. The supplemental
owner-installer suite passes 22 fake-peer tests, including Paused with Require PIN
enabled, preserving that preference and using normal owner authentication. The
compiled reconnect state-machine suite passes 34 tests. The PC receiver/import
suite passed 97 tests; its normally skipped compiled delivery integration also
passed when run with matching `revision-02/native-build-01` and loopback access.
The compiled HTTP client delivered two saved files (24 samples) through the
actual local PC receiver into SQLite and app history, survived a simulated PC
outage, and handled a lost acknowledgement without duplicate samples. The first
sandboxed attempt was blocked by Windows `WinError 10013`. A separate attempt
used reconnect-only `revision-05` and is invalid as uploader evidence. No mower
was contacted and no firmware was installed. The smoke-test runner writes
screenshots relative to its own checkout, verified from outside the repository.
Browser UI checks could not reach the local preview in this execution context.
All five onboard logging field criteria remain **UNPASSED**.

November23 dependency checkpoint: eight backed-up obsolete signed test pairs
were removed with full image/size/hash proof and per-file absence checks. Erased
free blocks rose from2 to4; no firmware or security setting changed. Require PIN
has re-enabled and blocks the prepared diagnostic installation. The reported
maintenance-point/PIN regression is recorded as REC-PIN-02 with cause unverified.
Onboard logging/Wi-Fi delivery remains the only active feature; all five full
field criteria remain **UNPASSED**.

November21 offline checkpoint: the unencrypted native-file adapter, automatic
PC listener and History projection now interoperate in fixtures, including
duplicates, interrupted ACKs and receiver restart. The complete unsigned image
and exact restore passed fresh worker/boot-loader and mocked recovery checks.
Nothing new was installed or commissioned; all five field acceptance criteria
remain **UNPASSED**. Finish the ordinary owner-authorized deployment driver
offline, then run one integrated hardware qualification. No owner setup is
pending during that preparation. Added encryption is explicitly out of scope.

November22 integration: replaced the prototype's incompatible Advanced-only
Settings portal with a fixed virtual file on the public FileSystem API. The
real Settings permissions remain unchanged. The current `1ba82722` candidate
and exact `96456a` restore passed fresh worker/loader and recovery checks.
The complete ordinary-owner upload/stage/restart flow passed a fake BLE peer;
both exact signed packages passed native SDK/RSA/staging in emulation. The
release is sealed and signed. The local receiver plan is commissioned but its
listener is not started. Fresh public BLE readiness passed at54%, Stopped2,
PIN-off and all128 `96456a` fingerprints, without manual wake/STOP or a login.
No new firmware is installed. The owner PIN login and Windows approval succeeded,
but BLE upload stopped before staging. A partial package is preserved and
independently checked. Wi-Fi Main/PC endpoint handling is corrected and passes
offline tests. The owner subsequently woke Main. A new public preflight matched
all128 blocks at31%, Stopped2 with PIN-off. Wi-Fi additionally issued an unsupported
vendor backend registration request, so provisioning is now using paced BLE.
The complete189000-byte retained prefix was freshly verified before appending.
All four signed files now match through EOF with known handles closed. A
separate installation preflight matched all128 current-image blocks at29%,
Stopped2/PIN-off and idle/disconnected FOTA. The owner login and single signed
stage/restart completed. The initial observer timeout is preserved; an independent
post-wake128-block/stable-minute check and owned retirement passed. Target
`1ba82722` is installed. A short public Wi-Fi session avoids the unsupported
backend-registration lifetime and the app imported an authenticated12-sample
saved stationary log automatically. It survived service restart. Outdoor mowing,
outages, continued fresh recording and charging/cleanup still need testing.
All five complete field criteria remain **UNPASSED**.

## Completion review and stopping point, November 19

The completion review reached a stopping point without contacting hardware or
restarting the companion service. The owner then selected **onboard logging and
Wi-Fi delivery into the PC app** as the single active capability. All other
feature work remains on hold. The earlier dated findings below remain evidence,
rather than a list of simultaneously active tasks.

The work immediately before this review was PIN-free access to the mower's
Wi-Fi transfer connection, as a dependency of onboard logging. The current C1
access diagnostic matched the complete expected flash image; its installer was
retired. A Wi-Fi version/identity callback worked, and the transfer connection
was subsequently closed with an acknowledged native StopTransfer and verified
disconnection. The authenticated saved-log retry is prepared but **unrun**.
No continuous mowing logger or new recovery/navigation behavior is qualified.
See [C1 installation](verification/c1-causal-install-live-2026-11-19.json) and
[connection and cleanup](verification/c1-wifi-identity-and-close-live-2026-11-19.json).

### What counts as complete

**Verified** below means the stated, limited capability has actual owner-device
or owner-data acceptance evidence. **Partial** means some implementation exists,
but the requested end-to-end outcome has not passed. **Research** means the
requested mower behavior is not implemented or qualified; a PC simulation may
exist. Historical acceptance is not a fresh test of every later app build.

The app's 109 entries across 12 screens use **Available** to mean code exists.
That label does not mean field-tested or complete. The
[complete screen inventory](440IQ_APP_FEATURES.md) must be read with this review.
Do not infer a completion percentage from its implementation-stage counts.

### Wishlist outcome review

| Requested capability | Status | What remains before completion |
| --- | --- | --- |
| Fix unrecoverable Start / Manual action required after charging, startup or interruption | **Open; no fix** | Capture its next natural occurrence before clearing it, identify the failing transition, reproduce it and verify the repair through the triggering cycle. Later successful mowing is not proof of a fix. |
| Automatic recovery and app recovery without visiting the mower | **Partial: diagnostics and PC policy previews** | Select one specific condition, establish cause-cleared evidence, implement recovery and verify actual resumption. Test refusal while the cause remains active. Park blocked by STOP and the docked/awake report remain open cases. |
| Remove the STOP latch / local re-arm requirement | **Open; requested, no fix** | Make an explicit remote Park or resume work without a keypad visit after the physical stop condition has cleared. Diagnose the software STOP/PIN-screen interaction and verify travel and charging. See [REC-STOP-01](440IQ_MANUAL_ACTION_AND_RECOVERY.md#remove-the-stop-latch-remote-park-blocked-november-19). |
| Install and restore the fixed owner-signed diagnostic without PIN entry or Pico | **Verified: research tools on this mower** | This limited route passed. App-button execution, general images, power-loss recovery and other mowers are separate, incomplete capabilities. |
| Firmware updates using Wi-Fi without Bluetooth | **Partial** | Wi-Fi file delivery exists; activation and image verification still use Bluetooth. The new PIN-free connection callback is not a Wi-Fi-only updater. |
| Never enter a PIN, with an easy opt-in/out toggle | **Partial** | Official Require PIN off survives a verified normal restart. The optional custom policy is an uninstalled prototype; forced/security/pairing prompts and protection re-enable behavior need qualification. |
| PC app with all Automower Connect functions | **Partial** | Read/display and PC tools exist. Many mower writes, controls and installation flows have software tests only; geometry editing and appDrive are not implemented. See the screen review below. |
| Use the same app from Android | **Partial: responsive UI and HTTPS access implemented** | Actual Android pairing, certificate installation, normal use and field connectivity are untested. No native Android Bluetooth bridge is qualified. |
| Save cloud credentials and show connection success/failure | **Verified on PC** | Owner reconnect after service restart passed; success/failure UI has browser coverage. This does not establish Android sign-in or a general consumer login. |
| Show actual EPOS areas, boundaries, exclusions and paths, plus mower/dock/reference locations | **Verified for read-only viewing** | Owner export and nearby markers were rendered and checked. Continuous lawn-wide position reporting and editing are separate. |
| Continuous onboard logging and Wi-Fi upload beyond PC Bluetooth range | **Partial; not field-qualified** | Finite stationary recording, recording across a PC disconnect and one saved-file Wi-Fi copy passed. Unattended continuous mowing acquisition, PIN-free authenticated file transfer, bounded retention and automatic upload/reconnect remain incomplete. |
| Terrain/tilt map and slope-aware routing | **Partial: PC map/calibration tools** | Independent sensor calibration, repeat moving surveys, reliable full-lawn acquisition and actual route execution/traction checks are missing. |
| Stuck/obstacle and >10-minute satellite-loss heat maps, then avoidance | **Partial** | Archived fault-report density is verified. Episode/exposure calculations and detours exist on PC; continuous native incident capture, radar distinctions, reliable outage localization and field avoidance are unqualified. |
| Real last-cut heat map | **Estimated dated Wi-Fi strips available** | Live PC rendering and automatic updates verified. Independent strip/grass-removal accuracy remains unmeasured; old recordings without a clock reference remain undated. |
| Preserve mowing progress after edits/charging and mow oldest grass first | **Partial: PC previews** | Retained PC history and priority previews exist. The mower does not yet execute that priority or prove correct resumption across edits, charge and restart. |
| Mow narrow grass corridors / paths | **Partial: drafts and route models** | No modified path-mowing behavior is installed. Create and verify a real grass corridor, cutting permissions, turns and charge access, then qualify onboard execution. |
| Dead reckoning during satellite loss, with boundary/terrain limits | **Research · PC replay and simulated wheel/inertial estimates** | Qualify synchronized motion data, slip, terrain, uncertainty and braking before onboard use. |
| [Autonomous recovery from satellite search or a known reception shadow](440IQ_MANUAL_ACTION_AND_RECOVERY.md#satellite-search-near-a-wall-december-28) | **Live motion blocked** | Reopen with independently verified wheel acquisition times, EPOS fix age and clearance, then qualify localization, braking and traction. |
| [Recover at a rock border near a wall](440IQ_WHEEL_STUDY.md#rock-border-by-the-house) | **Live motion blocked** | The recorded case holds. Reconsider only with a trusted position inside the existing permitted area and a verified clear route including the stopping envelope. An actual outside position remains blocked. |
| Concentric contour mowing pattern | **Partial: PC preview/comparison** | No mower executes the preview. Qualify full-area coverage, turns, transitions and return to charge, then measure turn/stuck counts against stripes. |
| Send to the maintenance point from our app over Wi-Fi | **Implemented; live maintenance parking reported** | Existing account cloud request, serial-bound backend identity, normal mower checks and distinct status display. One normal request produced POI mode, Leaving, then Stopped in garden with no error. Physical destination remains a separate confirmation. See [maintenance parking](440IQ_MAINTENANCE_POINT.md). |
| Share a reproducible toolkit; initial custom install without soldering | **Partial** | Protocols/source and local commits exist. No public release/general installer is established. Initial bootstrap used physical SWD; no stock software-only bootstrap or solderless fixture is qualified. |

### Remaining app work by screen

This covers the broader vendor-parity inventory as well as the owner's upgrades.
Items with PC tests or read-only evidence remain incomplete when their requested
write, physical effect or field behavior has not passed.

| Screen | Established portions | Not yet complete and tested |
| --- | --- | --- |
| Overview | Account status/battery, freshness and cached area/job details; connection feedback | Actual Mow/pause/park outcomes through our app, field alerts, maintenance-point dispatch. An earlier remote Park attempt was blocked; arrival is not qualified. |
| Lawn & paths | Actual EPOS export, nearby markers and local ground notes; PC version comparison | Area/zone/path editing, advanced patterns, appDrive, installation, mowable paths and executing preview routes/contours. Real changed-map comparison has not been field-tested. Per-area setting writes need owner tests. |
| Schedule & jobs | Actual schedules render; editors, recommendations and holds have PC/browser tests | Schedule and one-off command effects on the mower, timed resumption, scheduled-event execution, field accuracy of mowing-time estimates and area ordering. |
| Recovery | Fault reference, saved failure evidence and an owner-verified public start-requirements report | Actual cleared-error acknowledgement, remote resume, automatic recovery and repair of the intermittent lockup. Saved STOP/Start comparisons are not current recovery authority. |
| History & diagnostics | Owner messages and local export/reference backup checked; timeline/replay/chart software exists | An ordinary mow/charge recording with reconnect; full native sensor chart acquisition and per-satellite detail. Persistent local records alone do not prove a continuous session. |
| Terrain & incidents | Owner archived fault-report map; finite saved collector data | Calibrated moving slope map, field incident/outage/exposure capture, radar events, learned routing, dead reckoning and field execution of detours. |
| Cutting coverage | PC cut-tile, gap, comparison/export and resume-priority tools | Actual blade-qualified whole-lawn coverage, progress-preserving mower behavior, oldest-first execution and coordinate-origin migration. |
| Automations | Rule drafts, simulations, scheduling/history and disable controls have PC tests | Actual rain/frost/growth/parking effects, live recovery rules, terrain/coverage rules and smart-home integration. |
| Mower & maintenance | Owner health/inventory/statistics reads; local maintenance records; one dormant spot-sensitivity write/restore | Normal field effects of that edit; other native/operator edits, height/lighting/profile writes, gradual height, docking/boundary settings and physical blade-counter reset acceptance. |
| Firmware | Fixed diagnostic/restore research route; inventory reads | App-driven installation/delivery/recovery, Wi-Fi-only management, official-update integration, general custom images, feature-switch UI and interrupted-write recovery. |
| Connections | Saved PC cloud login and fixed nearby readers | General Bluetooth control, Wi-Fi/cellular configuration, active EPOS-source/configuration, mower pairing, consumer account sharing, actual Android access and unattended telemetry transport. |
| Settings & security | Local preferences/privacy/export/access software; owner reference archives | Universal optional PIN behavior, theft/GeoFence edits, mower name/clock/reset edits, an installable settings/map restore and device-tested phone security/session management. |

Detailed evidence and narrower limits remain in the linked implementation
documents and `docs/verification/`. These summaries do not convert software
previews into mower capabilities.

### Selected single capability: onboard mowing logs in the PC app

**Selected by the owner, November 19.** Record useful observations while
the mower is outside PC Bluetooth range and deliver the saved log over Wi-Fi
to the app without a keypad visit or Pico. This is the missing acquisition path
needed by the terrain, incident and cutting features.

Acceptance for this one capability:

Execution constraint added November 21: batch complete software and recovery
work offline before integrated hardware testing. Add no new memory, firmware,
log-file or transport encryption. Integrity and acknowledgement checks must
preserve the native saved bytes; the extra TLS/PSK proposal is discarded.

1. Record a real 30-minute mowing run outside PC Bluetooth range, targeting one
   sample every five seconds. Preserve source timing, position/quality,
   heading, tilt, motion, measured blade feedback and mower/error state. Report
   failed/missing fields and gaps explicitly; qualify the achieved cadence.
2. During that run, interrupt PC availability and Wi-Fi for five minutes each.
   Recording continues onboard, within a measured storage bound, and saved
   records survive an ordinary mower restart.
3. With PC and Wi-Fi available again, transfer the saved records without a
   PIN, Pico or Bluetooth setup. Verify bytes, authenticated transport and
   duplicate-safe import; a lost acknowledgement does not lose accepted data.
4. History shows the real run, source and gaps. The records remain after a PC
   service restart; observed loss is never presented as complete coverage.
5. Verify normal mowing/charging and storage cleanup after the test, with no
   new persistent error or unwanted change to the owner's map/settings.

Maps derived from those readings still need their own calibration and acceptance.
All five criteria remain unpassed as complete outcomes. The PIN-free
authenticated saved-log transfer and separately verified cleanup passed on
November 19. It used an existing stationary log and Bluetooth setup, so earns
no sustained-recording or autonomous-delivery acceptance. The active bounded
step is native sustained-recording/autonomous-connection integration.
The read-only logging-support image and native inventory are now verified;
channels 8/9 are unused, while all four usable backends have vendor hosts.
The current image is `96456a`, correcting two TLS-flag reads in the earlier
`0cf514` connection owner. Independent complete image reads, a stable minute,
the unchanged native configuration/standby classifier and owned installer
retirement passed. The owner confirmed a responsive PIN prompt without entering
the PIN. Failed upload/startup
receipts and the raw repeated baseline listing remain preserved. The corrected
helper now reaches the PC: a public-only LAN trace verified version, identity,
login state, counters and link closure, with Bluetooth readiness. No file was
copied. Earlier authentication attempts timed out before a signature.

The owner now excludes methods that could compromise others' software. Shared
or extracted vendor credentials are discontinued. Future deployment and upload
must use unique owner keys or normal owner authorization. No vendor security
bug is confirmed; the TLS-byte defect was ours. A normal Operator PowerCycle
test is now prepared to qualify owner-authorized restart. Public preflight
passed, but no PIN or cycle was sent during it. Authenticated delivery and all
five field criteria remain unpassed.
[Latest installation and limits](verification/owner-tls-fix-live-2026-11-21.json).

Previously, `0cf514`'s autonomous listener received no mower connection in 150
seconds. After recharge, native Pause released
the parked mower's driver without physical STOP. The subsequent diagnostic
matched all 128 image blocks and verified two saved files with 22 complete
samples at about five-second intervals. A repeated listing entry stopped the
third verification; trace metadata overflowed, so this remains a partial read.
The live socket has TLS enabled. A bounded TLS-off trial still received no
accepted connection; exact TLS/profile,
all 12 record fields and vendor-host cleanup passed, and logging resumed.
Public Wi-Fi getters showed an associated radio at -49 dBm. Getter-only records
confirmed its IP and socket readiness. The helper's supposed TLS check actually
reads external availability (`0xDB`), which is true; TLS lives at `0xD9`.
An exact native regression reproduced this defect and qualified the two-byte
correction, subsequently installed as described above. One snapshot's cleanup exhausted its
host request budget; separate exact recovery passed, followed by a shorter flag
test with verified cleanup. Cross-file/field continuity and automatic delivery
remain unverified.
[Latest collector/TLS observation](verification/native-collector-tls-observation-2026-11-20.json),
[TLS trial and cleanup](verification/native-collector-tls-trial-live-2026-11-20.json),
[socket flag diagnosis](verification/native-socket-flag-diagnosis-2026-11-20.json),
[Current live result](verification/native-network-owner-live-2026-11-19.json),
[offline candidate checks](verification/native-network-owner-offline-2026-11-19.json),
[earlier connection investigation](verification/native-network-lifetime-2026-11-19.json). All five
full field criteria remain unpassed. See
[current recording evidence](verification/logging-collector-live-2026-11-19.json) and
[current support evidence](verification/logging-support-inventory-live-2026-11-19.json).

On November 2, the owner reported a successful charge and mowing cycle.
Deliberate reproduction of the intermittent post-charge Start failure is on hold
until it occurs again in normal use. That successful charge/mow cycle is an
owner observation, not proof of a fix. No fault-recovery patch is installed.

## Requested outcomes

| Goal | Intended behavior |
| --- | --- |
| Eliminate generic "Manual action required" states | Recover automatically from suitable faults. For other cleared conditions, allow recovery from the app without visiting the mower. Name the specific cause and action when a physical problem still needs attention. |
| Remove the STOP latch | Remove the local re-arm requirement that blocks an owner-requested remote Park or resume after the physical stop condition clears. Qualify [REC-STOP-01](440IQ_MANUAL_ACTION_AND_RECOVERY.md#remove-the-stop-latch-remote-park-blocked-november-19), including the PIN screen despite Require PIN off; retain immediate stopping when STOP is pressed. |
| Mow paths | Cut grass along a transport path or a new, explicitly mowable path type, including narrow grass connections that ordinary work-area planning cannot cover. |
| Custom controls and app | Determine how to extend the Android app or provide a new app on the computer. Expose custom firmware settings, maps, diagnostics and recovery controls. |
| Park at maintenance point over Wi-Fi | Send the mower to its saved maintenance point from our app without requiring Bluetooth or a visit to the mower. Track travel and verify arrival and parking. |
| Terrain steepness map | Combine the mower's tilt measurements with position and heading to identify slopes and choose routes less likely to get it stuck. |
| Incident heat maps | Record where it gets stuck, encounters obstacles, or loses satellite reception for more than ten minutes. Use that history to avoid recurring problem locations. |
| Recent-cut heat map and persistent progress | Record when each location was actually cut. Preserve that history when a work area is edited, so the mower prioritizes grass that needs cutting instead of restarting the whole region. |
| Bounded dead reckoning | Continue briefly during satellite loss using measured speed, heading and wheel motion, with growing uncertainty and a shorter horizon near boundaries or obstacles. Evaluate known terrain as an extra constraint. |
| Concentric contour fill | Offer nested contour loops that reduce repeated turnaround manoeuvres, with clearance-aware transitions around obstacles and narrow sections. |

## Recommended order

| Order | Deliverable | Reason |
| --- | --- | --- |
| 1 | Small PC companion and shared recorder | All later changes need dependable observations, persistent data and accessible controls. Build on the existing tools. |
| 2 | Fault classification and remote recovery | First behavior change: reduce trips to the mower. The existing condition inventory is a starting point. The intermittent bug can remain pending. |
| 3 | Incident heat maps, then route avoidance | Collect useful evidence during normal mowing and identify where routing changes would help. |
| 4 | Steepness map, then terrain-aware routes | Add orientation to the same position/event history; combine slope direction with actual trouble spots. |
| 5 | Recent-cut map, then resume across area edits | Use validated position and blade data to preserve mowing progress independently of an area's current shape or identifier. |
| 6 | Explicitly mowable paths | This changes both navigation and cutter behavior. Use the earlier maps and route tests to qualify narrow grass paths. |

Collect candidate incident, orientation and blade observations together in step 1
where practical; the table orders usable features, not separate data silos.
Each map should work as a display before it changes the mower's decisions.

Whole-lawn recording must support a qualified Wi-Fi route or onboard buffer;
the owner cannot keep the mowing mower in PC Bluetooth range. The existing
update tunnel still uses Bluetooth to open its connection and is not a normal
Wi-Fi telemetry service. See [transport findings](440IQ_TELEMETRY_TRANSPORT.md).

### 1. PC companion and recorder

Start with an app running on this PC, initially showing status, connection age,
fault details and a recording timeline. A local web interface is a reasonable
first implementation and could later serve a phone interface too. Reuse
[the cloud toolkit](../connect/README.md) and the existing typed local diagnostics.
Keep firmware installation as a separate operation from routine controls.

The first [PC companion implementation](../app/README.md) now uses a responsive
React/TypeScript PWA with a Python PC service. Its
[screen-by-screen feature inventory](440IQ_APP_FEATURES.md) includes the vendor
capabilities and requested upgrades, with implementation stages. The app now
includes fixed public cloud controls, actual EPOS geometry, nearby position
markers and a saved-message fault map. Native captures are implemented; calibrated
terrain and verified last-cut maps still need device/field qualification. Phone
layout support does not establish phone connectivity or native Bluetooth access.

Use supported cloud access for remote status and controls where sufficient.
Investigate local access or a small onboard telemetry buffer for measurements
the cloud cannot provide reliably. The PC's Bluetooth did not reach the charging
station, so continuous logging must not depend on keeping the mower beside it.
The qualified Wi-Fi installer is not proof of general live telemetry over Wi-Fi.

**Maintenance-point dispatch:** On November 14, the owner reported that the
phone could not send this command and requested it in our app over Wi-Fi.
Add it to Overview's controls, using the saved EPOS destination. Command
acceptance alone does not establish arrival. Acceptance requires dispatch
outside PC Bluetooth range, observed travel and confirmed parking at the
maintenance point. Preserve a blocked or uncertain result without retrying
the command automatically. The protocol and wireless execution are unverified;
this is a requested feature, not an available control.

Prefer a companion app over modifying the vendor APK first. It lets us own the
interface and release our changes independently. Existing Android analysis can
still guide protocol work; a modified APK remains a separate option, with
signing, pairing and version compatibility to establish.

**Acceptance:** record an ordinary mow/charge session, preserve source timestamps
and receipt times, reconnect after a connection loss, and display missing/stale
data honestly. First establish whether position resolution, sample timing and
range are adequate for the proposed maps. No new mower behavior is needed for
this milestone.

### 2. Automatic and app-based fault recovery

Extend the [existing condition catalogue](440IQ_MANUAL_ACTION_AND_RECOVERY.md)
into a per-condition policy: cause, evidence that it has cleared, automatic
recovery eligibility, remote acknowledgement, retry limit and remaining reason
for refusal. Begin with a cleared, repeatable condition whose state transition
is understood. Confirming an error and starting mowing are separate actions.

Resolve every generic "Manual action required" state through automatic
recovery, an explicit app action or a specific report of the physical problem
that needs attention. Check STOP, lift, tilt and motor interlocks before
allowing motion. Provide separate toggles for automatic recovery and app
acknowledgement.

The PC [recovery policy dry run](440IQ_MANUAL_ACTION_AND_RECOVERY.md#app-recovery-dry-run)
shows which freshness, cause, interlock and previous-attempt checks a current
or saved report satisfies. The scenario assumptions are separate from evidence
that an actual cause has cleared.
The [rule editor](440IQ_MANUAL_ACTION_AND_RECOVERY.md#draft-a-recovery-rule)
lets the owner save and preview a per-condition notice or acknowledgement
draft with a battery condition and expiry.

The [saved STOP and Start comparison](440IQ_MANUAL_ACTION_AND_RECOVERY.md#saved-stop-and-start-comparison-in-the-app)
shows which inputs and gates were recorded in the earlier stopped and Planning
states. Current STOP and start-gate evidence remains a separate qualification.

**Acceptance:** a selected cleared condition recovers automatically or from the
app without a keypad visit; the same condition while still active refuses
motion with a useful explanation. Repeated failures stop retrying. Record the
actual state transition, not just a command being accepted by an API.

Include the [November 7 remote Park failure](440IQ_MANUAL_ACTION_AND_RECOVERY.md#remote-park-returned-to-stopped)
in acceptance. With a usable route and clear motion checks, one remote Park
command must result in arrival at the charging station without a local button
press. Verify the mower's state through arrival or charging.

**REC-STOP-01: remove the STOP latch.** The November 19 repeat selected Home mode
but returned to Stopped with software STOP active and the wheel gate closed.
The HMI reported PIN entry despite Require PIN off. Its physical STOP input was
not measured, so a stale latch is not yet established. The
[captured scenario and future acceptance test](440IQ_MANUAL_ACTION_AND_RECOVERY.md#remove-the-stop-latch-remote-park-blocked-november-19)
are queued here; onboard logging/Wi-Fi delivery remains the single active target.

Also include the [docked-and-awake case reported November 17](440IQ_MANUAL_ACTION_AND_RECOVERY.md#reported-november-17-docked-and-awake-but-app-requires-manual-action).
The mower was awake at its menu in the charging station while the phone app
required manual action. Provide remote recovery and the requested normal action
without a visit to press a button. Capture the actual native cause and verify
the resulting behavior; this reported case is open and its cause is unverified.

The intermittent unrecoverable Start bug stays open. At its next natural
occurrence, capture the failed state before reset/acknowledgement where possible;
do not block this whole roadmap on reproducing it deliberately.

### December 30 · Slip, lift and early return review

The standalone [ARM review function](../firmware-research/onboard_logger/return_review.c)
evaluates a proposed return in the emulator. It has no driver, network,
firmware installation or acknowledgement interface. It cannot start the mower.
The PC alerts remain advisory. A recent cloud or Wi-Fi report never grants
motion permission.

* Five consecutive local samples must span at least two seconds in one
  uninterrupted stream. Require 400–750 ms between observations and at
  most 250 ms since the last. Every observation needs positive independent
  support and traction evidence, a released physical STOP, clear native
  interlocks, lift, tilt and collision checks, stopped blades, validated
  position, permitted swept route, available dock, bounded energy and local
  authority. A fault, missing measurement, active block or unknown trip
  state holds. A zero error code or level angle alone never clears a hold.
* Synthetic HOME review is due at 20% or the upper bound for travel and
  docking plus 10 percentage points, whichever is earlier. The assumed
  budget leaves 2 points for decision delay and 8 for reserve. Below the
  cost plus 8 points, the model calls for assistance. One simulated request
  may be accepted per trip. The caller must retain that decision, monitor
  it and treat any uncertainty as a hold. Charging requires fresh evidence.
* All 1,158 successive error 78 samples on December 14 reported zero speed,
  trusted position and reliable positioning. The next six were error-free.
  None established regained traction. In the [lift case](440IQ_WHEEL_STUDY.md#stationary-epos-evidence-december-30)
  error zero briefly coincided with 72.2° pitch. All 1,175 five-row survey
  windows held. The archive lacks the required positive evidence, so the
  individual vetoes were tested separately in 596 synthetic ARM calls.
* Run `check_return_review.py` with the same toolchain and optional archive
  arguments as [check_fix_watch.py](440IQ_WHEEL_STUDY.md#main-1123-public-observations-and-build).
  The 196-byte text digest with GCC 14.3.Rel1 was
  `63f85467609e323a8c270466f5157ca1bb1830a867417ac5a946cb84303b0e6d`.
  The temporary emulator image is discarded. There is no live install or
  firmware rollback package. Reopen for hardware only with verified sensor
  sources, a measured conservative trip and battery model, a durable trip
  record, a verified exact restore and an authorized supervised trial.

**Connections → EPOS connection and corrections** separates the dated cloud
report from the last nearby read. Error 94 reports station communications,
145 missing corrections and 161 the charging station signal. A station's
radio strength does not indicate how many satellites it can see. Its own
satellite reception is unknown. On December 1, three nearby captures showed
24–25 satellites and a mower 3D GPS fix while the local reference and EPOS
were unavailable and RTK had no fix. This does not identify the cause or
establish the active correction source.

### 3. Incident maps and route avoidance

Keep separate layers for stuck incidents, collisions/obstacle encounters and
satellite outages lasting **more than 600 seconds**. Record one event per
incident, its duration, source, position confidence and outcome. Distinguish
radar avoidance from a physical collision where the available data permits it.
Show exposure, such as visits or travel distance, so a frequently used route
does not look worse solely because it is used more often.
Use 1–2 m incident cells, with aggregation that reflects position uncertainty.

A lost PC/cloud connection is not proof of lost satellite reception. During an
actual satellite outage, retain the last trustworthy position and its age;
show uncertainty rather than inventing a precise location. Unlocalized events
should remain visible in the timeline.

History tracks one long cloud-reported search episode through its last distinct
report. Terrain & incidents links eligible prior position reads to those
episodes and counts readings with enough precision in 2 m cells. The same
view compares matched searches with minimum travel estimated from saved
movement pairs. Searches without reliable position evidence remain listed.
Continuous field exposure and the routing cost layer still need qualification.
[Satellite search map](440IQ_NATIVE_TELEMETRY.md#satellite-search-map)

The PC also groups fresh trapped, dock and chassis collision reports into
[observed fault episodes](440IQ_NATIVE_TELEMETRY.md#observed-fault-episodes).
A stationary native reading within an episode can place it in a 2 m cell.
Episodes with unknown locations and outcomes remain available for inspection.
The selected UTC dates also show sampled movement distance, paired readings
and observed entries in those cells. Continuous field exposure remains pending.

The app can compare a shortest preview against an alternative around selected
search cells and optional reported-fault, observed-episode and steep cells. Both
routes use the current work boundary and stay-out zones with the same clearance.
If the alternate route cannot be found, the app retains the shortest preview.
Reported GPS has unknown fix age and accuracy. Field tests must establish turn
feasibility and a return route before qualifying onboard route selection.
[Detour preview](440IQ_NATIVE_TELEMETRY.md#detour-preview)

**Acceptance:** replay known incidents, repeated status samples, a short outage,
an outage over ten minutes and a telemetry gap; produce the correct distinct
events. Compare a proposed detour with the original route, then verify it in a
small field trial with measured event counts and successful return to charge.

### 4. Steepness map and terrain-aware routes

Associate pitch/roll with a trustworthy position, heading and motion state.
Calibrate the installed sensor orientation and units. Filter acceleration,
turning and wheel-bump effects before treating attitude as ground slope. Keep
confidence and repeat observations from different directions. An unsampled cell
is unknown, not flat.
Start with 1 m terrain cells.

The PC app now derives stationary slope estimates after checking a level and
measured-incline calibration. It plots cells after matching both position
brackets to the registered EPOS map. The app and fixture tests are in place.
Independent mower measurements are still needed for field acceptance.
[Stationary survey workflow](440IQ_NATIVE_TELEMETRY.md#stationary-steepness-map)

Detour preview can combine repeated slope magnitudes with mapped search cells.
It applies the selected slope limit and shows how much of each route lies in
repeat-surveyed cells. The app can also estimate downhill bearings from
calibrated stopped captures at different headings. Detour preview uses those
bearings to compare peak climb, descent and side slope on the portions with
directional readings. Field bearing checks, traction and moving approach
tests remain open before onboard route selection.
[Downhill direction](440IQ_NATIVE_TELEMETRY.md#downhill-direction)
[Slope-limited detours](440IQ_NATIVE_TELEMETRY.md#slope-limit)
[Directional slope comparison](440IQ_NATIVE_TELEMETRY.md#climb-descent-and-side-slope)

**Acceptance:** agree with independent measurements on level ground and a known
incline; repeated passes give consistent terrain estimates. Compare approaches
on a representative trouble spot before enabling automatic route selection.

### 5. Recent-cut map and progress surviving area edits

Track last-cut time in a stable lawn coordinate frame, independent of work-area
IDs and polygon revisions. Update cells from the cutter's swept footprint only
when blade operation and position quality support it. A travel trace or requested
mowing state alone is insufficient. Preserve unknown intervals without drawing
cut strips through gaps or bad fixes.
Use 25 cm last-cut cells, subject to the measured cutter and pose uncertainty.

The PC app now shows sampled cutter footprints in 25 cm tiles. It preserves
per-square observation times across re-registration of a same-origin edit and
uses the current boundaries to clip the view. Field calibration and continuous
acquisition still need to be verified.
[Last-cut map](440IQ_NATIVE_TELEMETRY.md#last-cut-history)

Compare two date windows on the current map or select a compatible saved
revision for the earlier boundaries. The app measures how much earlier cut
evidence remains inside the current mowing ground. It shows evidence unique to
each window and shared by both. Unobserved ground remains unknown. Download the
derived layers and their date and map scope from **Cutting coverage**.
[Coverage comparison](440IQ_NATIVE_TELEMETRY.md#compare-saved-cut-coverage)

After an area edit, the app's resume preview ranks older cut records inside
the revised boundary, protects recent cuts and shows added ground with no
record separately. A changed EPOS origin hides earlier history. Next, qualify
continuous field measurements and test onboard use of the priority across
charging and restarts.
[Resume priority preview](440IQ_NATIVE_TELEMETRY.md#resume-priority-preview)

The resume pattern comparison measures how much older ground each preview
reaches over the same travel limit in its first fitted run. It uses the current
registered boundary and keeps unknown ground separate.
[Resume pattern verification](verification/resume-pattern-comparison-2026-11-10.json)

Optional start ranking scores existing run and pass entries by older ground
reached. The selected entry and its early cut can be inspected on the map.
[Start ranking verification](verification/resume-start-ranking-2026-11-10.json)

The approach preview compares travel from the same map point to the first and
highest-scoring starts. It checks boundary clearance and reports the approach
distance separately from the modeled mowing run. The forward fit models turns
and entry heading at the selected radius. Field turning and starting heading
remain open before onboard use.
[Approach verification](verification/resume-approach-2026-11-10.json)
[Forward fit verification](verification/resume-forward-fit-2026-11-10.json)

The total-travel comparison charges the fitted approach against the same limit
as the early cut. It ranks the checked starts by older ground reached with
that remaining distance.
[Total travel verification](verification/resume-total-travel-2026-11-10.json)

**Acceptance:** mow part of an area, charge/restart, edit its boundary, and show
that previous cut times remain intact. The subsequent mowing must reach the
older/unfinished ground without repeating the whole region first. Blade-off
transport must not receive cutting credit.

### 6. Mowing on paths

Treat cutting as an explicit per-path property, with a defined grass corridor,
width and boundary. Evaluate a new mowable-path type against an opt-in setting
on selected transport paths. Do not enable cutting on every transport path:
some routes cross paving or other ground the owner does not want cut.

Husqvarna documents transport paths as blade-off travel. Its supported way to
define a separate grass area is to create a work area with appDrive. The public
API schema inspected for the companion exposes work-area settings and map
downloads. Geometry creation is an appDrive step. [440 iQ operator's manual](https://www-static-nw.husqvarna.com/hbd/tdrdownload/v2/pub000104398/doc000255931/OM/vZlpIoyHDh8cAB4Ythlx7ECH3HI?httproute=True), [inspected API schema](../connect/reference/automower-openapi.yml).

#### Grass corridor draft

In **Lawn & paths**, register the map with a nearby position read and open
**Grass corridor draft**. Select a transport path and enter the start and end
distances along it. The blue marker shows the start of the exported path.
Set the width and preview the selected segment. The 2 m default is a starting
value for map review.

The preview shows the proposed boundary and the amount outside existing work
areas. The draft stops at the selected endpoints. It highlights overlaps with
stay-out zones and blocks export for a conflict, a saved station point in the
draft, or an unclassified boundary. Shorten the segment or adjust its width
until the entire proposed area can be reviewed.

After checking the grass in person, confirm the proposed area and download
the clockwise waypoint draft. Its local coordinates are tied to the selected
path and exact registered map export. Use the boundary as a reference in
appDrive. Review actual turns, clearances, and charging access when creating
the work area. The app flags short edges against the manual's recommended
30 cm spacing and blocks outlines above 800 points. The manual's waypoint
budget also includes the area's related map objects.
[Software and browser verification](verification/grass-corridor-draft-2026-11-10.json)

Set **Minimum turn radius** and **Footprint clearance** to check one modeled
forward pass along the selected section. The model insets both ends of the
centerline, rounds the bends and checks every segment against the draft
boundary. It distinguishes narrow and short sections, turns that need more
room, boundary clearance and map conflicts. A solid purple line shows a fitted
pass. Changing the settings or registration clears the preview. The waypoint
download remains a boundary reference for appDrive.
[Forward pass verification](verification/grass-corridor-forward-fit-2026-11-10.json)

Choose **Compare cut coverage** and set the cutter width to compare a single
centerline pass with stripes. Enter a bearing clockwise from north or leave it
blank to follow the longest leg of the selected section. The table shows the
modeled cut and remaining area, fitted passes, and separate run starts. The
overlay shades the cut area and marks up to 50 stripe starts. Stripe turns
count as travel. Actual cutting needs a field check.
[Cut coverage verification](verification/grass-corridor-cut-coverage-2026-11-10.json)

Set **Check approaches from** to **Section start** or **Section end** and
preview again. The check starts inside the draft, facing along the transport
path toward the other end. It checks the centerline and up to the first eight
stripe starts, including their headings. The table separates starts that are
already aligned, fitted approaches, and starts where the planner found no fit.
Purple lines show fitted approaches for the selected overlay.
[Approach verification](verification/grass-corridor-approaches-2026-11-10.json)

With an entry selected, enable **Estimate one visit**. The planner checks
forward connections between the first eight stripe runs. It compares
reachable full-length single runs with sequences that reserve up to one turn
radius at each end. The reserve is capped at one third of the adjacent
straight pass. It chooses the most modeled cut it finds and uses shorter
travel to break ties. The **One visit** overlay shows the cut from that
sequence and dashed lines for entry and between-run travel with the cutter
off.
[Visit verification](verification/grass-corridor-visit-2026-11-10.json)

Set **Finish visit at** to a section end to check an exit from the last run.
The planner compares sequences that can reach an inset point facing outward
along the transport path. The table shows the cut and travel for each visit,
including the exit distance. Use **One visit with exit** to see the solid
purple exit leg. Travel past that point and back to the charger needs a field
check.
[Exit verification](verification/grass-corridor-exit-2026-11-10.json)

**Acceptance:** follow a short grass corridor accurately with the cutter off,
then verify its cut width and boundary behavior while mowing. Test turns,
obstacles, position loss and return travel. Normal non-mowable transport paths
must retain their existing behavior.

## Additional requested navigation features

### Bounded dead reckoning during satellite loss

Use the last trustworthy position, measured wheel motion/speed, heading and
turn rate to propagate an estimate while satellite positioning is unavailable.
Keep that estimate separate from a satellite fix and grow its uncertainty with
time, distance, turns, slip and missing sensor samples.

The permitted continuation horizon must be shorter near a mow boundary,
stay-out zone, obstacle or narrow passage, based on the mower/cutter footprint,
braking distance and the full uncertainty envelope. More verified clear space
can permit a longer bounded interval; unknown space is not verified clearance.
Stop when the envelope no longer fits, telemetry fails, slip is excessive or
the qualified maximum time/distance is exceeded. Reacquisition must pass a
consistency check before correcting position.

A calibrated tilt map could constrain the estimate where terrain is distinctive.
A flat or repeated slope cannot uniquely locate the mower, so terrain agreement
is extra evidence rather than a replacement for position certainty.

The PC replay plots simulated wheel motion or a single bounded saved motion
window. It checks the uncertainty and braking envelope against the registered
work area and assumed clear space. A saved window compares the estimate with
the ending pose. The archive can also compare wheel-sign choices against
observed travel and turns. Measure wheel polarity, acquisition timing and drift on
level and sloped ground, turns and low-traction passes before qualifying
boundary-dependent limits in field trials.
[Dead reckoning replay](440IQ_NATIVE_TELEMETRY.md#dead-reckoning-replay)

### Concentric contour fill

Add a selectable pattern made of nested loops inside an allowed work area,
respecting stay-out islands, the cutter footprint, overlap and achievable turn
radius. Use short, clearance-checked links between loops; split complex areas
when a continuous loop is impossible. Here contour means following nested lawn
outline offsets; following equal terrain elevation would be a separate variant.

The intended benefit is fewer stop/reverse turnaround manoeuvres than stripes.
That benefit needs measurement: compare actual turn/reverse counts, missed grass,
travel, stuck incidents and successful return to charge. Tight curves, narrow
necks and loops that cross steep terrain may require a different local pattern.
The PC preview is available in **Lawn & paths → Contour fill preview**. It uses the registered EPOS
scale, subtracts exported exclusions and draws successive inward offsets with
adjustable inset and spacing. Separate contours remain separate where a narrow
section closes up. The preview defaults to a 0.50 m inset and 0.20 m spacing.

Enable **Connect passes with forward turns** to plan a range of 1–12 levels.
Level 1 is the outermost inset. The defaults select levels 1–4 and assume a
0.40 m minimum turn radius and 0.45 m of clearance around the route centre.
The worker simplifies small offset details, fits circular corner turns and
checks short forward curves between complete passes at adjacent levels. It
checks the full curve and footprint margin against the registered map. The
preview shows separate runs where a link fails to fit and counts unfitted loops
in the selected range. Other levels remain visible as closed contours.

Enable **Compare with stripes** to compare cut area, repeated area, travel
and separate runs on that work area. Both models use the same spacing, cutter
width, minimum turn radius and clearance. Enter a stripe bearing clockwise
from north. The stripe planner skips enough rows for a forward semicircle to
fit the turn radius, then plans the skipped rows in other runs. It checks
each turn against the work boundary and exclusions.

Select **Pattern map overlay** to switch between the two routes and their
modeled cut swaths. Cut area uses a centred cutter on fitted cutting passes.
Repeated area counts each extra pass over the same ground. Travel includes
fitted links. The table shows how many extra connections are needed between
runs, along with unfitted loops and loops outside the contour level selection.
On a large area, a limited contour selection can cover only part of the
target. Use comparable complete plans for a pattern trial.

The 0.24 m cutter width, turn radius and clearance are planning assumptions.
A matched field trial still needs to measure actual turns, cut width, sticking
and return travel before onboard execution.
[Pattern comparison verification](verification/pattern-comparison-2026-11-10.json),
[Forward route verification](verification/contour-forward-routes-2026-11-10.json),
[Contour preview verification](verification/epos-contour-preview-2026-11-06.json),
[Clipper2 offset documentation](https://angusj.com/clipper2/Docs/Units/Clipper.Offset/Classes/ClipperOffset/_Body.htm)

## Shared implementation rules and present limits

- Keep one versioned observation history with independent incident, terrain and
  cutting layers. Store precise lawn data locally under ignored private storage;
  use synthetic fixtures for shared examples. Derived maps should be rebuildable.
- Make telemetry freshness and position confidence part of every decision. If
  continuous PC connectivity is impractical, qualify onboard buffering before
  promising complete coverage or ten-minute outage detection.
- Keep feature toggles independent and the baseline restore available. Test
  calculations on recorded/synthetic data, then a small field case, then normal
  mowing. Accept actual behavior, not only a successful upload or startup.
- Before any new firmware behavior patch, qualify its changed sectors, matching
  installer, verification and exact restore. The accepted sector 6/23 diagnostic
  worker is not an arbitrary-image updater. See the
  [Wi-Fi firmware protocol and limits](440IQ_WIFI_FIRMWARE_PROTOCOL.md).

The inspected Main 112.3 metadata declares public-read candidates for orientation
(`4958/0,1,2`, pitch/roll/slope in 0.1 degrees), position (`5264/0,5,9`), and blade
speed (`5318/6`, with a motor argument). These are **static leads**, not live
verification of accurate EPOS pose, cutter feedback or usable sample rates.
The checked-in September 11 official API reference describes latitude/longitude
history without per-position timestamps; it cannot by itself establish a
precise, synchronized cutting or slope trace. Check actual responses first.

Sources inspected for this plan: existing toolkit and backup/monitor code,
captured Main metadata, existing recovery evidence and the official transport
path guidance above. The developer portal required JavaScript and its live YAML
was not readable through the web tool; cloud schema details here refer to the
[locally recorded reference](../connect/reference/PROVENANCE.md), not a freshly
verified live schema.

**Next bounded step:** inventory and test the minimum read-only telemetry needed
for the companion recorder, especially accurate position, orientation, blade
state and satellite quality across the lawn. No mower movement, firmware change
or owner button press is requested by this planning update.
