# Manual action required: conditions and recovery investigation

November 24, 2026. Catalogue scope: the previously captured Android app and Main firmware `40.16_Main-App-P21NA_112.3`, owner-enabled image `0ec500`. The complete condition list below refers to that inspected app renderer and the native lookup table, not every physical event on every model. **The owner reported a natural recurrence on November24; retained native logs captured repeated Pending Start → Stopped transitions after a Lifted error cleared. A later local Start released the latches and reached In Operation/searching for satellites. Root cause and a lasting fix remain unverified. No recovery firmware patch is installed.**

## Charging station signal during maintenance travel, December 28

**REC-CS-161 · Evening trigger captured. The source of the timing disruption is unresolved. [Conditional recovery](YARD_SIMULATOR.md#charging-station-signal-and-error-161) remains simulation only.**

The station light was solid green when checked after each incident. The
owner confirmed the second stop about 30 ft short of the maintenance point.
The Wi-Fi logs show two different conditions at the first fault sample.

| Report | Position | Activity immediately before fault |
|---|---|---|
| Earlier, by the house | Untrusted, unreliable, 110.6 m reported uncertainty | Going out, already stationary for about 93 seconds |
| Evening approach | Trusted, reliable, 79 mm reported uncertainty | Going out, 251 mm/s one sample earlier |

The evening position was about 34 m from the parked charging fix. Accuracy
later improved to 31 mm with 161 still present. A successful morning approach
passed within 2.24 m of the failure position and travelled longer than the
failed approach. These records do not establish a fixed range cutoff,
satellite failure or a timer measured from departure. The station light
cannot establish what the mower received at the instant it stopped.

### What happened on the evening trip

Main 112.3 reported an unexpected charger connection while travelling.
The mower re-entered the state that checks for the loop before undocking.
This explains why a check normally associated with leaving the station
could fail out on the lawn. It does not establish a continuous station
signal requirement along the route.

The following times are relative to the first CAN overflow in the
triggering burst. They come from the mower's own log clock. Record numbers
refer to the closed Main debug logs. The PC receipt clock is separate.

| Elapsed | Records | Observation |
|---|---|---|
| −40.888 s | 74739–40 | Loop reliability changed to false. Travel continued. |
| 0–19 ms | 75000–13 | Port 1 reported 62 dropped CAN frames. The boundary supervisor ran after 406 ms against an expected 113 ms. The charger proxy became unavailable, wheel events were late, the charger interface reported lost and wheel permission dropped. |
| 21 ms | 75014–15 | Leaving reported an unexpected charger connection in MOVE_TO (8) and entered PREPARE_UNDOCKING (2). The nearest telemetry sample showed 550 mm/s about 16 m from the dock. |
| 34–63 ms | 75018–27 | Position fusion reported a 480 ms gap. Charger power changed from connected to disconnected. Another 92 CAN frames dropped. |
| 167–257 ms | 75031–34 | No-loop counter started. The charger proxy became ready and wheel permission returned. The Leaving state did not return to MOVE_TO. |
| 100.313–100.317 s | 75428–58 | After counts 1 through 100, the no-loop check failed at 101. Leaving ended with result 5, the point-of-interest task exited and Main entered error 161. |

Path tracking continued during the wait. The stop occurred about 34 m
from the station. Treating that distance as the trigger would locate the
problem roughly 20 m from where the unexpected transition occurred.
These records do not resolve the earlier incident by the house.

### Timing evidence and next check

Three read-only captures retrieved 24 consecutive closed debug files
(107520–107543, 7,019 timestamped entries across 47 minutes). We decoded
source module and line against the matching Main log dictionary.
We matched monotonic timestamps to the actual sample order within each
12-sample file in one boot. No alignment used the time a file reached the PC.

* All 54 late boundary checks reported 305–523 ms against 113 ms expected.
  Each fell 368–645 ms after sample two. The 107 CAN overflow records
  (11,000 reported drops in total) all fell within 150 ms of one of these
  warnings. Some preceded the maintenance command while still docked.
* All 53 position fusion gaps over 300 ms lasted 382–646 ms. Each began
  between 4 ms before and 42 ms after sample two. The final file ends
  during the last overflow. Do not infer a 54th fusion gap.
* The saved maintenance receipt marks a flush request and acceptance at
  sample one. Socket 2 was disconnected before the triggering gap and
  reported connecting 683 ms after the first overflow. No direct task
  timing separates file maintenance, storage waits and connection setup.
* Older telemetry also shows delayed samples. In complete 12-sample
  files received December 13–14 UTC, 19 of 1,550 had an internal interval
  above 5.3 s. On December 16–27, 1,377 of 3,859 exceeded 2.8 s. In both
  windows every such interval was between samples two and three. The
  windows differ in operating conditions. They cannot establish a rate
  effect or confirm CAN loss on earlier trips.

The logger is a leading suspect. The retained survey image contains
the verified reconnect build. In `onboard_logger/native_log_reconnect.c`,
`rmlt_tick` can perform up to 16 synchronous delivery polls before asking
to open a connection. The [pull logger candidate](440IQ_SURVEY_2500.md#timing-correction-for-error-161)
removes file work from this callback. Before further travel, compare
stationary timing and check for CAN drops, charger state glitches and
missed boundary deadlines during delivery. No change to motion, error
handling or firmware was made during capture. Suppressing error 161 would
leave this issue intact.

### State after the stop

Two identity-checked Bluetooth snapshots used public getters only. The
second confirmed 161 before and after each of four observations. The
station connection flag stayed true, yet all five loop quality indices
read zero. The first snapshot lacked an RTK fix. All four later readings
had fixed RTK with 16–17 satellites and 31 mm reported position accuracy.
The wheel safety snapshot had no active restriction, including no loop,
outside boundary or STOP. The application still reported an error that
could not be directly confirmed. These later readings cannot establish
what was received at onset or authorize movement.

### Comparison within the same trip

Run `python -B check_station_161.py` in `firmware-research` with the
private December archives. This replay checks the two public captures
separately from the Main clock. The closed files are consecutive but
some record numbers are absent. Silence cannot establish switch release.

| Charger proxy offline → ready | Duration | Main observations |
|---|---|---|
| 74550 → 74608 | 246 ms | Remained in MOVE_TO in the available records. Loop reliability briefly dropped and returned. |
| 74780 → 74825 | 246 ms | Loop reliability was already lost. No logged Leaving transition. |
| 75004 → 75032 | 245 ms | Loop still unreliable. Unexpected connection and MOVE_TO → PREPARE_UNDOCKING after 9 ms, 18 ms before the first logged power fall. |

Each interval contains two PowerConnected 1 → 0 records. On each return
to ready the safety supervisor logged charging false. Neither proxy loss
duration nor lack of loop reliability distinguishes the second interval
from the third. A plausible cause is when Leaving sampled charger state
relative to proxy availability. There is no direct record of that input's
age, validity or an independent physical contact at the decision.

The station task entered synchronize loop period (8) then enable loop
signal (7) on both departure and after the fault. Departure logged one
enable request and returned to idle. After 161 the task logged four
requests (75480, 75550, 75594, 75672). PositionFusion resumed using RTK
at 75677. **9.741 seconds later** the station explicitly logged failure
to enable loop signals (75690), 40.515 seconds after Main raised 161.
Station communication was available in both later captures. This does
not prove the loop was usable. The four fixed RTK rounds still showed
zero quality on all five loop inputs and error 161 at both ends.

Only the first fixed round measured software STOP and both two-action
flags, all inactive. Physical STOP was unobserved. The owner reported
pressing STOP later while handling the fault. The [subsequent Stopped
state](#december-29-follow-up-after-the-timing-update) is a separate
event. No STOP release or GNSS-only retry follows from these findings.

### Charger decision observer, offline only

The Main 112.3 decision is event-driven. It compares a connection event
and the Leaving state, logs line 1390 and requests state 2. The branch
does not read the charger directly. The bridge can read the cached power
flag to choose the event. A successful Charger.GetStatus reply supplies
bit zero to that flag. A conditional path after proxy loss can also write
**true to the very same flag**. The power getter, the flag update and
the conditional default use the same storage. A true value therefore
cannot establish fresh charger contact.

The [offline check](../firmware-research/onboard_logger/check_charger_watch.py)
compares the relevant code and constants in the accepted Main archive
and both logger images. Short instruction fragments verify reply routing,
the common flag destination, event selection and the state 8 decision.
Each stops before external calls or state changes. The fragments do not
recreate the scheduler. Whether the fallback actually ran, which source
the bridge selected and the time spent in the event queue remain unknown.

The [Cortex-M4 observer](../firmware-research/onboard_logger/charger_watch.c)
freezes the first unexpected connection and pairs it with the next
Leaving transition. It distinguishes the last reported power change,
last successful status receipt, proxy availability and a fallback write.
Read elapsed times only when the corresponding SEEN flags are present.
Proxy loss, a new ready interval or a fallback invalidates prior status.
A reply received during an outage cannot validate it. No timeout policy,
contact inference, motion request or STOP reset is implemented.

Replay kept the original relative millisecond timestamps and record order
on ties. Both earlier outages ended without a capture. At record 75014
the proxy had been unavailable for 9 ms. The last reported power change
was to zero 30,789 ms earlier, **not** the age of the last status reply.
Records 75014 and 75015 share the same logged millisecond. The next
power fall at +18 ms did not change the saved result. Reply age, fallback
execution and physical contact were unknown. Separate fixtures covered
fresh and missing replies, invalidation, clock wrap, time reversal,
conflicting transitions and a late reply.

Run `python -B onboard_logger/check_charger_watch.py` from
`firmware-research` with the private archive and existing ARM tools.
The saved standalone ELF in `private/station-161/charger-watch-01`
has 254 bytes of code, 48 bytes of state and 12 bytes of observed stack.
Text SHA-256 is `364bc7e4d1f5bf92e1a3c3f3204abc22044a9aaca1bfcd1fdc63a45cefa20743`.
The test restricts stores to the observer and stack. It supplies a
serialized stream on one clock, a condition still unverified on hardware.

**Keep this separate from the signed logger.** There is no verified
read-only subscription for all these events, protected RAM allocation,
cross-task ordering guarantee or path to export the snapshot. Public
stationary getters cannot date a past status reply. Before integration,
verify these interfaces and compare instrumented and original decisions
and timing in replay. A later build needs its own exact restore and
qualification. An authorized, supervised stationary check could compare
ordinary stable docked and parked records and confirm no new CAN or
timing errors. It cannot prove an in-transit race. Do not provoke a
connection loss, release a gate or induce motion for this check.

#### What the charger interface can establish

The Main 112.3 model exposes only IsReady publicly in the Charger family.
The periodic Status event carries a single 32-bit word. Its sender and
the status getter both read the cached word written by the response
handler. The conditional loss path sets the separate power flag without
writing that word. A mismatch is a useful diagnostic but could also occur
during an update. Matching values do not establish that a new response
arrived. The Charger timestamp belongs to GetChargingResistance.
The model has no ChargerProxy or high-precision Leaving event exposing
the missing provenance. No verified joint read-only observation point
was found. The firmware subscription methods were not invoked.

Run `python -B onboard_logger/check_charger_review.py` from
`firmware-research` to check the interface evidence and exercise the
[separate ARM classifier](../firmware-research/onboard_logger/charger_review.c)
with the original observer. Its only outputs are reasons for unknown
data or a report of electrical power present or absent. Physical contact
and permission to move remain independent and unknown.

* The connected and disconnected controls use synthetic ground truth.
  A time-qualified report needs a coherent snapshot, an independently
  timed source after the most recent ready transition and fallback,
  receipt at or after acquisition, and agreement among the observations.
  The test uses a 25 ms illustrative age budget. No field limit is known.
* The 30 cases included delayed pre-outage replies delivered after
  reconnection, a fallback while connected, missing provenance, a
  mismatched notification, and clock rollover. The existing archive
  cannot supply the positive inputs. Neither a periodic callback nor
  fresh PC receipt can supply the missing source time.
* The standalone code is 208 bytes with a 20-byte input beside the
  existing 48-byte observer. The compiled branch graph is acyclic and
  bounded by 75 instructions per review, with 28 bytes of observed
  stack. This excludes acquisition and dispatch. Task timing is untested.
  Text SHA-256 is `6a90cc44ea4a8467df389eff78b5172eb3631bcbbe6bf6e57248828f214688fb`.
  The private ELF and report are in `private/station-161/charger-review-01`.

Reopen onboard integration only with a supported source identifying
successful replies and fallback execution, a common clock and sequence
through dispatch, and a verified passive tap for the decision. Keep
the signed logger independent. No field action can substitute for
these interface requirements.

### EPOS signal recovery and boundary fix confirmation

The earlier fix observer checks geometric consistency and gates. The
[standalone EPOS review](../firmware-research/onboard_logger/epos_review.c)
adds a different check. Can we distinguish a return of correction data
and a confirmed position from a merely available RTK solution?

In the December 28 Main archive, 125 changes at BoundarySupervisorHirep.c
line 1321 reported position trust and fix confirmation together. In 48
the trusted flag was true while confirmation was false. These are event
counts, not elapsed time or a rate. At record 75630 this happened during
error 161. Records 75656, 75662, 75668 and 75674 then showed the boundary
supervisor going through wait for reset, no fix, float and confirmed.
Confirmation came 6,849 ms after the wait state. The corresponding fix
was close to the predicted position (75673). The separate station loop
attempt still failed. No universal ten-second reset timer was inferred.

| Evidence | Diagnostic meaning |
|---|---|
| Receiving explicitly false | Feed absent at the observation. It does not identify a failed station or satellite link. |
| Receiving true but unused or unstable | Correction reception alone is insufficient. |
| Old or repeated acquisition time, clock reversal or sequence break | Evidence is stale or discontinuous. A new PC receipt does not reset age. |
| Local readiness, reliability or trust lost | Local positioning degraded, recorded separately from feed status. |
| RTK fixed with an unconfirmed boundary fix | Continue holding the signal diagnosis open. |
| Missing or conflicting data | Inconclusive. Do not fill missing fields with false or reuse prior confirmations. |

The isolated ARM classifier requires a prior observed problem followed by
three coherent, fresh and confirmed observations in one stream for its
signal-recovered result. Four consistently good frames are classified
separately. Recorded field observations are never joined across polls to
create a positive result. Simulation uses 400–750 ms spacing, 250 ms local
and GNSS freshness and a 1,000 ms example correction age limit. These
are test assumptions. No field thresholds were calibrated. No output
authorizes movement, releases a gate, validates a route or clears 161.

Run `python -B onboard_logger/check_epos_review.py` from
`firmware-research`. It checks the Main dictionary and replays both
private captures and closed logs. All five public observations lacked
correction reception, use and stability readings. The first lacked
RTK fix and the next four showed fixed RTK. The classifier reported
unknown correction evidence for all five. Synthetic tests included a
positive recovery, cached data, reset, clock wrap, inconsistent status
and missing inputs. The separate ELF in `private/station-161/epos-review-01`
has 600 bytes of code and used 52 bytes of stack in emulation. Text
SHA-256 is `71edbc35ab984f1f46e45d7bafa0d8775f8d38a53b40159bdde671c42707bfaa`.

**Next stationary check.** Once authorized and reachable, compare the
existing public diagnostic's correction receipt, use and stability flags
with reference availability, RTK solution and successive GNSS epochs.
The model defines CorrectionDataAge in milliseconds and provides FX state
in GetTrustedPositionStatus. Both getters and the correction event
subscription require Advanced access. Public reads alone cannot qualify
the positive path. That needs synchronized source times, fresh FX state,
and an uninterrupted stream identity across all four frames. No signed
logger change is required for the public check.

#### Which timestamps can actually be joined

I checked the pinned Main 112.3 dictionary from `inspect_bindings.load()`
against the saved survey schema in `app/server/collector_decode.py`. The
following numbers are method family and command IDs.

| Evidence | Available observation | Limit on interpretation |
| --- | --- | --- |
| Collector clock | Each record has `ms_raw`, local seconds `st_raw` and sometimes `sc_raw`. The receiver tracks boot, reset, epoch and cycle. Public uptime is 4470/0. | A record tick orders samples within a continuous stream. No field dates the acquisition of each getter or binds it to an uptime read. |
| Local position | 5242/5 has coordinates, heading and accuracy. 5242/8 and /9 report ready and reliable. | Neither the record nor PositionUpdate or FilteredCoordinateUpdated carries a fix time. GetCoordinateAt takes a point on the chassis, not a time. |
| GNSS and fusion | Public 4950/16 supplies GNSS `unixTime` in seconds and `iTow` in ms. Advanced 5336/1 and /5 expose pairs of 32-bit and 16-bit times. Advanced 5564/0 and 5844/6–9 have a 32-bit `time`. | No verified epoch, unit and conversion joins the filter or channel times to the logged local fix. A GNSS solution time alone cannot date a fused estimate. |
| Corrections | Public 6358/11, /17 and /25 report receipt, use and stability. Advanced 6358/18 and CorrectionDataAgeUpdated expose age in ms. | No age in survey files. Age alone lacks the acquisition tick and fix ID needed to identify which correction the filter used. |
| Boundary supervisor | The survey has 5844/1 trust only. Advanced 5844/2 includes `stateFX`. Advanced 5844/0 reports `inside` separately. | The archived 1321 and 1861 log lines report changes. They do not establish continuous confirmation. A confirmed fix also cannot establish clearance or a safe route. |

The receiver brackets the 6746/5 seconds reading after upload. For a
recent file tail (0–300 s), `CollectorStore.record_clock` bounds the UTC
offset in ms between `request_start - 1000*local_seconds - 999` and
`request_end - 1000*local_seconds`. In the December 30 archive from
17:30 to 17:36 UTC, 11 anchors in one stream spanned cycles 33887–34007.
Collector ticks advanced 303,759 ms and local time advanced 304 s.
Each offset interval was 1,006–1,074 ms wide. Neither a narrower clock
estimate nor faster polling could supply the missing per-fix association.

No verified read-only hook provides all three inputs. Reopen when an
authorized trace can associate a boot and acquisition sequence with the
local fix, the correction age at use and the independent FX decision,
including reset and clock-wrap behavior. Check against the native
transition log while stationary before considering instrumentation.
No EPOS patch was staged. The signed logger remains separate.

The private captures and replay stay local. `capture_station_fault.py`
checks the fixed public getter schema offline by default. Live collection
requires a matching cloud fault, configured mower, exact native identity
and native fault checks. `capture_mow_start.py` supplied the closed logs.
No PIN, acknowledgement, forced log save, restart or movement was sent.

### How the message is selected

Offline inspection of the accepted Main 112.3 reference used the image and
model verified by `inspect_recovery_policy.inputs()`. The following is a
static trace of normal error handling, not a recording of the running task.

* The point-of-interest mode maps Leaving result 5 and Going Home result 2
  to its own result 2. All three enums name these outcomes NO_LOOP.
* The message selector reads the point-of-interest result. For result 2
  the EPOS mode flag selects 161 (no charging station signal) instead of
  2 (no loop signal). This selection does not check distance to the dock,
  field strength or GNSS quality. A separate result reports position loss.
* In the high-precision Leaving state machine, a line-follow completion
  event in Undocking can yield result 5. There is also a path through the
  retry limit and the stored line-follow result. The state machine has
  separate move, guide, exception and position-confirmation states. A
  reported Going Out activity does not identify the internal state.
* The [440 iQ manual](https://www.husqvarna.com/hbd/tdrdownload/v2/pub000104398/doc000258616/OM/7XCxrMRUh66jBVklx73c05gOPes?httproute=True)
  describes the signal for finding the station in the docking area. Nothing
  in this trace proves a continuous beacon requirement during EPOS transit.

The evening trace confirms the separate PREPARE_UNDOCKING timeout path.
The numeric POI result was inferred from the static mapping. The closed
logs directly recorded the Leaving result and the resulting Main error.

## Satellite search near a wall, December 28

**REC-GNSS-01 · PC simulation available. Field recovery open.** Trigger on a
prolonged satellite search or repeated loss of trusted positioning in a
known poor-reception area. This can happen with error code zero. Include
startup, mowing, maintenance parking and the trip home. A heat-map reporting
threshold of ten minutes should not dictate how long to wait before recovery.

After the owner rescued the mower from the rock border, it reported going
home and searching for satellites with 12% battery. More than 22 minutes of
consecutive Wi-Fi samples reported zero speed, with position trust absent.
The earlier [rock-border excursion](440IQ_WHEEL_STUDY.md#rock-border-by-the-house)
and station-signal fault 161 are related observations. Neither establishes
the cause of this wait. Reflections are plausible and unconfirmed.

1. Prefer routes and waiting points with a history of good fixes. Check
   battery reserve for recovery and docking before entering a weak spot.
2. If stranded, compare the last trusted pose and recent clear inbound
   track with nearby known good reception. Evaluate a short straight reverse
   first when it moves away from the wall. A reception map alone cannot
   establish clearance or the current pose.
3. Keep blades off. Fuse calibrated wheel motion and inertial heading,
   and grow uncertainty with time, turns, slip and gaps. Require the swept
   body, uncertainty and stopping margin to fit the verified corridor.
   Hold on an unknown startup pose, lost history after restart, obstruction,
   interlock, excessive slip or insufficient reserve. Bound time, travel
   and attempts. Report why the mower stopped.
4. Stop and require repeated trustworthy fixes consistent with the estimate
   before resuming. Preserve the original objective. On a Home request,
   success requires confirmed charging. A cleared search message alone
   is insufficient.

The [PC recovery simulation](YARD_SIMULATOR.md#satellite-loss-and-recovery)
tests the retreat against waiting, including false fixes, wheel spin, a
blocked track, exclusions, missing history, failed reacquisition and low
reserve. It can act early in a short outage. It holds after the observed
22-minute wait because no trustworthy recent track is available.

In the separate 42-pair moving study, median receipt intervals were 737 ms
for the left wheel and 735 ms for the right wheel and orientation. All 41
intervals on each stream exceeded the trial's 250 ms limit. Orientation
arrived a median 345 ms after the left wheel. Yaw was present but the IMU
sample time and reliability fields were missing throughout. These are PC
receipt timings. Onboard acquisition speed is unknown. The next check needs
synchronized onboard readings with demonstrated timing and independent
motion evidence. No recovery controller has been deployed.

## Natural failed-start incident, November24

**REC-START-04 — owner-reported recurrence; failed native transitions captured;
cause and fix unverified.**

The owner returned the mower nearby, awake and described as paused, with phone
Bluetooth off. Its screen responded, but local Start and other commands did
nothing; the phone displayed Manual action required. A Lifted error preceded
the failure. The owner had not power-cycled it or cleared errors. We preserved
this state instead of continuing the logging installation work.

Public read-only captures returned native **Stopped2, error0**, no current lift,
tilt, collision or upside-down signal, and no planner/driver restriction.
Software STOP and both two-action requirements were active; all motor gates
were closed. HMI reported **StateEnteringPin / PIN-entry view**, local operator
false, while the owner's saved Require PIN preference remained **off**.
The diagnostic link's trusted-PIN flag is per-link; it is not evidence that
the mower globally needs a PIN. Physical STOP input requires privileged access
and was not read. The owner later confirmed pressing STOP while trying to
recover, then carrying the mower here, both after it had become unresponsive.
Those actions can account for present latches; they do not establish the
initiating cause. A blocked STOP-deactivation flag was also seen in
a historical working capture, so that flag alone does not identify the defect.

We backed up48 closed onboard telemetry files with553 complete samples,
including290 consecutive In Operation samples spanning1456.302seconds
(24min16s) at5029–5072ms intervals. Pitch, roll, position, speed and blade
feedback were recorded. These are Bluetooth file backups, not authenticated
Wi-Fi deliveries; no new logging acceptance criterion is claimed.

The retained sequence is:

| Boot identity | Sample cycle | Native state | Error |
| --- | --- | --- | --- |
| 13716 | 1056–1345 | In Operation6 | 0 |
| 13716 | 1346 onward | Fatal Error3 | Lifted15 |
| 13717 | 1–30 | Fatal Error3 | Lifted15 |
| 13717 | 31 | Stopped2 | 0 |
| 13717 | 40 → 42 | Pending Start4 → Stopped2 | 0 |
| 13717 | 43 → 45 | Pending Start4 → Stopped2 | 0 |
| 13717 | 52 → 56 | Pending Start4 → Stopped2 | 0 |
| 13718–13720 | retained samples | Stopped2 | 0 |

The transitions establish that Main entered Pending Start repeatedly and fell
back to Stopped, beyond a disabled phone UI. They do not record the initiating
actor or exact rejection reason. Boot-identity changes do not establish crashes
or user power cycles. Native calendar time was about4h50m behind the PC;
monotonic sample ordering is retained without assigning absolute event times.

Four closed native debug logs, cloud status/message history, security/clock
state and the26-getter start snapshot are preserved locally with hashes.
The full firmware matched baseline `1ba82722` in128/128 block reads.
The backup verified exact EOF, closes and unchanged selected directory entries.
No Start, fault acknowledgement, PIN login, keep-awake/power, settings, firmware
or motion command was sent. The saved start report is also available in the
PC app's existing Recovery view with its original capture time.

**Next check:** distinguish a remaining physical STOP condition, local HMI
authentication state and a stale two-action acknowledgement after the cleared
Lifted fault. First obtain the owner's screen/handling observation without
changing controls. Then inspect the corresponding native admission transition
offline before selecting a controlled recovery test. Do not suppress the
active safety checks or install a speculative patch into this preserved state.
No vendor security vulnerability has been established.

[Capture evidence and limitations](verification/manual-start-failure-2026-11-24.json).

### Older debug logs identify the failed stage

A further bounded read of16 older closed debug logs completed through ordinary
public access. It sent no PIN, control, settings, keep-awake or firmware command.
Six offline selection/EOF/cleanup cases passed before this read; the existing
128KiB total limit and90-second capture deadline remain unchanged.
The reader now accepts an exclusive numeric file boundary and count1–16;
its default remains the newest four files. This avoids losing the relevant
sequence behind later standby/wake logs.

The logs contain four local Start requests, each followed by internal
**Stopped2 → Waiting for STOP release5 → Stopped2**. All four opened view548,
`IViewPressStart_ID`. Their waiting intervals were9977,9999,9983 and9961ms.
The five-second telemetry sampled only three Pending Start intervals; the debug
log resolves a fourth short attempt. The inspected MowerApp code span is
byte-identical between the historical baseline and current logging firmware.
The owner confirmed pressing the separate physical START button too.

This narrows the observed failure to completion of the start acknowledgement;
Main received and processed the Mow/Start requests. It does not distinguish an
unrecognized physical START input from a later safety/acknowledgement gate.
No explicit START-button edge was found in the saved logs; absence of that
record does not prove a hardware fault. Raw StartButton getters require Advanced
access and were not called. The owner report and these records do not yet
establish that the defect is in firmware rather than the button/input path.

After one local PIN entry without Start or reset, another public26-getter
capture showed HMI Main menu and local operator true. STOP and both two-action
requirements remained active, error0, with no present lift/tilt/collision.
That is a controlled authentication comparison, not a failed new Start test;
the latches can normally remain active while Stopped. The owner confirmed
the mower is on the ground in a clear area where a start is safe. One normal
local Mow-plus-START attempt has been requested, with no retries or resets.

[Older logs and authentication comparison](verification/manual-start-rejection-2026-11-24.json).

A subsequent public read and16 newest closed debug files still show Stopped2,
error0, HMI Main menu and local operator true, battery29%. No new Start request
appears in those closed files; the active log is excluded. The owner has not
yet reported the requested single local attempt's outcome. This is a read-only
follow-up, not a new failed-start reproduction or a reason to replay Start.
[Follow-up capture](verification/manual-start-followup-2026-11-24.json).

### Later local Start succeeded

The owner subsequently reported selecting Mow and pressing physical START;
it started. A fresh public26-getter read verified **In Operation6**, searching
for satellites, error0 and MowerApp driver ownership. HMI showed the status
screen. Software STOP and both two-action requirements were now false; wheel
and height start gates opened. The blade gate retained warning-sound and
standstill-timeout requirements. STOP deactivation blocking remained true,
confirming again that this flag alone does not identify the failure.

This is verified start admission, not actual cutting or a tested firmware fix.
The PC sent no reset, authentication, acknowledgement, settings, firmware or
motion command. Local PIN entry had previously authenticated the operator
without releasing the latches; this later normal Start released them. That
sequence does not prove PIN entry caused recovery or explain why earlier
physical START presses failed. Standby/wake and elapsed time remain possible
confounders. The16 newest closed debug files ended before the successful
attempt. A later four-file read returned the same hashes while status remained
In Operation/searching for satellites, battery27%. These files do not provide
the successful internal transition trace; no further read is being repeated.

The successful snapshot is saved in the app's Recovery cache with its original
timestamp. Earlier failed-state captures and raw logs are unchanged. Current
battery was28%. The PC Wi-Fi receiver is waiting with no connections in its
current session; that separate delivery failure remains open. Resume that
investigation without deliberately recreating this fault or interrupting the
accepted start. No recovery firmware patch is selected.
[Successful gate comparison](verification/manual-start-success-2026-11-24.json).

Later dated cases below identify their own observation windows. They do not
extend the original condition catalogue to other firmware versions.

## Reported November 24: remote mowing failed in both apps

**REC-START-03 — owner report; physical-start fix unverified.** With the assembled
mower on the verified `1ba82722` baseline and native Require PIN off, the owner
could not start mowing from Automower Connect or RoboMower. Local controls
started mowing successfully. No pre-start native latch/HMI snapshot was captured;
do not identify STOP, PIN, satellites or a firmware regression as the cause yet.

RoboMower recorded `ResumeSchedule` at07:30 and07:54 Central. Both received
HTTP202. Verification matched an inactive schedule override, while activity was
`NOT_APPLICABLE`; those records do not establish a mowing start.

The recorded pre-command reports were Stopped with error0, no planner restriction,
and an already-inactive override. Subsequent reports changed to In operation
with activity still Not applicable. These cloud fields do not identify a native
STOP/PIN/start gate.

Its Mow panel defaulted to Resume schedule. The PC UI now defaults to the existing timed Start
command and describes schedule-override verification explicitly. This UI fix
does not establish that a native manual-action latch can be released remotely.
Verify an immediate timed Start during a later normal stopped-state check;
do not interrupt the current logging/mowing acceptance run to reproduce it.

## Reported November 23: maintenance-point command blocked by PIN screen

**REC-PIN-02 — owner report; cause and fix unverified.** After charging and
returning the assembled mower near the PC, the owner reports that Automower
Connect could not send it to its maintenance point. The mower repeatedly gets
stuck at a PIN screen although Require PIN was previously saved off. The owner
reports that phone control seems less reliable than before this work. Record
this as a possible regression; neither vendor firmware nor our logging changes
have been established as its cause. The logging image last fully verified on
November22 was `1ba82722`; no later diagnostic has been installed.

The first November23 PC attempt connected over BLE but Main did not answer
LinkManager.Connect. It read no native state/image, sent no PIN, removed no file
and did not restart the mower. Separate radio discovery then announced Main40;
a fresh cloud report showed100%, Home, Parked in charging station and error0.
Those cloud fields do not prove its current physical position or PIN state.
The next public readiness reached Main and read95% battery, Stopped2,
error0/driver0, Active power, idle/disconnected FOTA and stop protection enabled.
The installer stopped on that setting before fingerprints or file operations.
The subsequent file-only cleanup verified all128 `1ba82722` blocks and again
read the preference on before and after removing only archived obsolete test
packages. No new firmware, security setter, PIN, restart or motion was sent.
The re-enabled preference is measured; its trigger remains unknown. Require PIN
after STOP is not a promise that every other native startup PIN path is disabled.

Known low filesystem allocation headroom is a separate measured issue. Old
signed test uploads are backed up for fixed cleanup; maps/settings/logs and
recovery packages are excluded. Whether storage pressure contributes to the
reported control/PIN behavior is unknown. Do not change authentication, clear
latches or attribute a vendor vulnerability from these observations.
[Live cleanup and fresh state](verification/logging-storage-cleanup-live-2026-11-23.json).

For later acceptance, capture the actual PIN preference, HMI view, STOP/start
gates and phone command result before clearing the state. Verify ordinary wake,
charge/resume and maintenance-point dispatch without a local PIN when Require
PIN is off. The requested maintenance-point control over Wi-Fi remains queued
behind the single onboard-logging/Wi-Fi-delivery target.

## Remove the STOP latch: remote Park blocked, November 19

**REC-STOP-01 — requested, open and untested as a fix.** The owner explicitly
requested **"remove the STOP latch"** after this repeat failure. The intended
outcome is remote Park or resume without visiting the mower to re-arm it or
enter a PIN after the physical stop condition has cleared. This belongs to the
broader removal of required manual actions. Implementation remains queued behind
the single active onboard-logging/Wi-Fi-delivery target. This documentation
update sends no mower command or firmware change.

### December 29 follow-up after the timing update

The strongest explanation for the first lockout is the owner's reported
STOP press while handling error 161. The identity-checked capture starting
at 04:02:29 UTC showed error 161 with software STOP inactive, no wheel
block and both two-action flags clear. Release blocking alone was true.
The fault was still present at cycle 17052. Just 2.532 seconds later,
cycle 17053 reported Stopped with error zero. Every sample through 17868
remained Stopped, covering another 34 minutes 43.581 seconds before reboot.
The installer also read Stopped before writing.

In Main 112.3 the only direct internal transition from Error to Stopped
is STOP activation. The survey samples application state and can miss
intermediate states. They cannot distinguish a button press from software
activation. A prior measured press in log 99978 included sensor displacement
and threshold records alongside the status change. Look for that sequence
or an explicit forced activation record when processing the missing interval.

* At boot, Main log 107587 recorded initial STOP activation (StopButton.c
  line 364, value 1). Log 107588 recorded saved internal state 2 and selected
  Stopped because STOP was active (MowerApp.c lines 861 and 885).
* The single Park request changed mode to Home. The new boot's samples
  694–697 reported Pending start. Sample 698 returned to Stopped, 10.122 s
  after sample 694. Speed stayed zero. A separate nearby read identified
  STOP as the only reported wheel block. Both two-action flags were clear.
* The app subsequently reported the mower offline with a last battery
  reading of 1%. Home mode did not establish a return to the charger.

This case is consistent with a prior STOP surviving restart. It does not
establish that startup generated a new STOP. The survey records application
state but has no physical button history. The saved debug files skip
107544–107584, which could contain the original transition. If retained,
check those closed logs for a press or forced activation before requesting
a new reproduction. Compare a normal Pause with no button press separately.
Keep physical STOP, fault handling and restart interlocks intact.

### Subsequent maintenance-point request, December 29 evening local time

Do not assume the original STOP persisted unchanged. An intervening boot
recorded error 10 (Upside down) for samples 1–15. The first sample had
81.1 degrees pitch. The next was near level. Sample 16 reported Wait for
safety PIN with error zero and sample 19 reported Stopped. These readings
do not identify what moved the mower or establish a faulty sensor.

After another boot, one maintenance-point request changed Home to POI.
The cloud reported Stopped and manual action. The Wi-Fi log captured
Pending start at cycles 14227–14230 and Stopped at 14231, 10.159 seconds
after the first pending sample. Neither wheel travel speed nor blade speed
was reported above zero. This resembles the earlier Park timeout. Bluetooth
timed out at the charger before identity, so there is no corresponding
wheel-gate reading for this request.

### December 30 · Remote stop diagnosis

Open **Recovery → Onboard stop history** on the PC or a paired phone.
It reads saved Wi-Fi files for the selected account mower and serial.
The panel refreshes every 30 seconds and shows the latest upload separately
from cloud status. The PC distinguishes the mower's report time from the
last successful cloud poll. Neither reading grants permission to move.

For up to three recent motion requests, compare uploads received between
30 seconds before and three minutes after submission. A sample sequence
must be complete and consecutive within one boot, with increasing mower
ticks and at most five seconds between samples. Duration uses mower ticks
between the first Pending start sample and the next Stopped sample.
Receipt time can be delayed. The sequence cannot establish which command
or interlock caused it, and a missing sequence does not rule out a timeout.

Replaying the live inbox found both 10.122 s and 10.159 s sequences above.
The stationary mower kept logging during a PC restart. Three files arrived
on reconnection. Cycles 33516–33635 covered the interruption with no gap,
speed zero and error zero. No mower command, restart or install was used.

The PC adds an alert to History for a fresh Stopped or Paused report
10 seconds to 15 minutes after a Park request with no reported arrival.
It also warns at 20%, 10% and 5% if charging is unconfirmed. These are
advisory thresholds. They do not establish a safe travel reserve. The
warnings were tested with synthetic observations and historical replay.
No live low-battery trial was requested. No automatic restart, fault
acknowledgement, motor command or interlock change is part of these checks.

### Early docking warning while return is blocked

The offline return policy must hold when any required safety evidence
is absent. That hold alone says nothing about battery urgency. The
standalone ARM candidate `onboard_logger/dock_watch.c` reads the policy
result and reports an independent warning. It has no motion output.
In simulation it flags a due return or 20% remaining, asks for help on
insufficient reserve or a blocked or searching return at 20% or less,
and escalates at 10% and 5%. These are advisory thresholds. They cannot
guarantee a return with 5% left. No route cost was inferred from percent.

The peak persists in RAM. A higher percentage, an accepted Home command
or a cloud Parked activity cannot clear it. A provisional or historical
warning carries the unknown flag. Clearing the warning requires three
consecutive fresh samples in one stream showing station presence and
agreement from both charging getters. Simulation assumes 400–750 ms
spacing, at most 250 ms age, no search and a return review of Hold or
Charging. Even a confirmed charge leaves STOP and the return decision
unchanged. Resetting RAM loses the history.

The Main model exposes Battery.GetBatteryLevel (4106/20), IsCharging
(4106/21), IsChargingRaw (4106/24) and ChargingStation.GetMowerInCS
(4692/27) publicly. None is in the saved survey profile. Verify common
acquisition timing and what the indications mean during normal docking
before integration. Two battery flags may share a source. No physical
charge was inferred from their names.

Run `python -B onboard_logger/check_dock_watch.py` in the private
firmware research environment. The December 28 replay used 20 cloud
activity changes in two windows. The first showed Going home at 17%,
Stopped at 7% and Planning at 5%. The second ended Parked at 2%.
All remained unverified. The replay never interpolates between events.
Only simulated inputs established sustained charging. Each missing
return prerequisite kept the original Hold while the warning remained
visible. A prior build disagreed under emulator write tracing. After
simplifying the peak update, all 154 return values and watch states
matched with tracing on and off. The traced run allowed stores only to
the 20-byte watch state and stack. The separate ELF in
`private/station-161/dock-watch-01` used 324 bytes of code and 28 bytes
of observed stack. Text SHA-256 is
`b3557e426fcbe7c34d91f194b48640f554c2d00fd7b400690c36d546db983d31`.

### When to reopen the STOP investigation

Main 112.3 can accept a task change while motion stays blocked. In the
saved state machine, a start from Stopped enters `WAIT_FOR_STOP_RELEASE`.
Software STOP must be inactive and the wheel two-action requirement clear
to advance to startup checks. A timer or abort returns to Stopped. The
November 24 logs show four waits of 9.977, 9.999, 9.983 and 9.961 seconds.
The December waits fit this pattern but lack the internal transition trace.
The first had a nearby STOP block. The second has no matching wheel reading.
Neither proves an unresponsive communications task or a spurious STOP.

Reopen on a saved trace from a normal authorized attempt if that wait
times out despite independently confirmed physical release, inactive
software STOP, cleared wheel acknowledgement and satisfied authentication
and safety checks throughout the wait. Preserve the request, reply, sensor
and gate changes, state transitions and timer in the same boot. Missing
readings stay unknown. A separate reason to investigate communications
is a reachable link and advancing independent heartbeat with missing
status or diagnostic replies. A mode change without travel is insufficient.
No change to the firmware or its restore image follows from this evidence.

### Captured scenario

On November 19 local time (November 20, 02:34–02:37 UTC), the owner asked the PC
to send the nearby mower to Park so it could recharge. The chassis was assembled
and the Pico disconnected. The last verified installed image was `0cf514`, the
logger connection-owner candidate; this attempt verified the mower identity and
Main `40.16_Main-App-P21NA_112.3`, without a fresh full-flash read.

| Observation | Recorded result |
| --- | --- |
| Before the command | Cloud connected; Stopped, Main area, no activity, error 0. |
| Command | Exactly one `ParkUntilFurtherNotice`; Husqvarna returned HTTP 202. |
| Transition | Briefly In operation/Home, then Stopped/Home. Twelve cloud observations over about two minutes showed no Going home or Charging result. |
| Fresh native state | Home, Stopped, no activity, error 0; no driver owner or planner restriction; no active integrity error. |
| Software STOP | `StopButton.IsActivated=true`, `IsDeactivationBlocked=true`. |
| Wheel gate | `wheelsOkToStart=false`; `stopButtonActive=true`. Every other returned wheel-blocking flag, including `pinCodeNeeded`, was false. |
| PIN/UI state | HMI `StateEnteringPin` (5), PIN-entry view (551); Require PIN/STOP protection off; no local operator logged in. |
| Two-action latches | Wheel and blade `active=false`. |
| Other blade flags | Lift, tilt, collision and upside-down flags false; `needWarningSound` and `standStillTimedOut` true. These are separate from the observed wheel STOP block. |
| Charging/battery | Charger gate permitted charging, but actual charging was false. Cloud reported 25%; the later native reading was 21%. Keep these readings distinct. |
| Actions actually taken | One Park command and a 26-getter public Bluetooth capture. No PIN, fault clear, latch reset, firmware change or second movement command. |

The active software STOP is a measured wheel blocker. **The physical STOP input
was not read**, so this does not establish a stuck switch, a released physical
button or a stale software latch. `IsDeactivationBlocked=true` alone is also not
proof of a defect: the earlier working Start comparison reported it true.
The PIN-entry view despite Require PIN off needs investigation, but the wheel
gate explicitly reported `pinCodeNeeded=false`.

The latest phone banner and a failed local Mow command were not captured.
Keep this case separate from the original intermittent unrecoverable Start bug.
The earlier November 15 Park attempt showed the same software STOP/PIN-screen
combination; repeated symptoms do not establish their trigger or root cause.

[Full November 19 evidence and private-capture digests](verification/park-command-live-2026-11-19.json),
[November 15 comparison](verification/park-command-live-2026-11-15.json).

### Future reproduction and acceptance test

1. Begin with an assembled, charged mower and a usable route to its charger.
   Save Require PIN off. Record how it entered Stopped: physical STOP/release,
   normal Pause, or startup/wake are distinct cases to compare. Capture the
   physical STOP input separately from software activation; preserve denied or
   unavailable readings as unknown.
2. Capture before/transition/after timestamps, native logs, mode/state/activity,
   driver/planner, physical and software STOP, wheel gate reasons, two-action
   latches, HMI view and PIN preference/operator state. Determine which event
   sets STOP and which condition prevents its release; check whether entering
   PIN or a local menu action changes it even with Require PIN off.
3. From the app or PC, send one Park request with no local keypad/PIN/Start
   action. Preserve failure without retrying. Verify actual departure, travel,
   arrival and charging; HTTP 202, Home mode or a brief In operation state do
   not pass. Repeat the matched case with the eventual fix enabled.
4. Confirm STOP still immediately stops motion while pressed. Once physically
   released and other motion conditions are clear, a new explicit remote Park
   must work without a local re-arm. Verify ordinary remote Park from a working
   state too, so the fix does not break an already working path.
5. Repeat after startup/wake and a normal charge cycle. Qualify remote mowing
   resume separately in a valid work area. Preserve a specific explanation when
   a physical condition remains active, and avoid duplicate commands after an
   uncertain reply.

**Pass:** this captured class of stop no longer needs a visit to the mower;
remote Park reaches charging and remote resume works in its separate trial.
Require PIN off does not lead to a local PIN requirement for these actions.
Immediate physical STOP behavior remains effective. No fix, physical-switch
diagnosis or field pass is claimed yet.

## Reported November 17: docked and awake, but app requires manual action

**Open case for the remote-recovery work.** The owner reports that the mower was
sitting at its charging station, awake and displaying its normal menu, while
Automower Connect showed "Manual action required". It still required a visit
to the mower to press a button. The owner specifically wants this local-button
requirement removed. The button and its before/after effect were not recorded.

The preceding cloud read reported 100% battery, `PARKED_IN_CS`, `RESTRICTED`
and error 0. The PC could not establish Bluetooth or see the known mower's
advertisement, including after phone Bluetooth was disabled. Those are separate
observations from the readiness investigation, not a simultaneous native capture
of this incident. No native latch or physical STOP reading establishes the cause.
The November 15 STOP/PIN capture below belongs to an earlier observation window.

**Requested behavior:** while docked and awake, allow the owner to resume or
dispatch the mower from the app without a local button press solely to clear
this generic state. Show the actual blocking condition and an appropriate
remote recovery action instead of an unexplained "Manual action required".

**Acceptance case:** start with the mower docked, awake at the menu and the app
showing this message. From the PC or phone, complete the requested recovery and
subsequent normal action with zero local button presses. Record the app/cloud
state and native reason/gates before and after, and verify the requested result;
an accepted API command alone is insufficient. The root cause and fix remain
unverified. This case joins the roadmap's automatic/app-based recovery stage.

[Owner report and related evidence](verification/manual-action-docked-awake-report-2026-11-17.json)

## November15: requested return to charging station

One owner-requested `ParkUntilFurtherNotice` was sent through the existing cloud
client. Husqvarna returned202. A fresh report briefly showed In operation, then
Stopped with Home mode and no error. No Going home or Charging report followed
within the52-second observation. No second movement command was sent.

The following exact-version public Bluetooth read completed all26 getters:
Home mode, Stopped, no activity, error0, no driver owner and no planner restriction.
`StopButton.IsActivated` and `IsDeactivationBlocked` were true, and the wheel
gate was closed with `stopButtonActive=true`. The HMI reported Entering PIN /
PIN-entry view. The wheel gate's `pinCodeNeeded` was false and STOP protection
was off; this is not proof that a safety PIN was the wheel-gate blocker.
Wheel/blade two-action latches were false. Current lift, tilt and collision
flags were false. The physical STOP input was not read by this public capture.

Native battery was21%; cloud battery still reported27%. The charger gate was
open. No firmware, PIN entry, fault clear, latch reset or safety override was
performed. Local unlock and normal STOP release are the current requested
prerequisite; no chassis opening or Pico is required. This does not reproduce
or fix the original unrecoverable Start bug, nor prove a stale software latch.

[Park command and current native block](verification/park-command-live-2026-11-15.json)

## Every direct condition for this app message

The dashboard secondary-text renderer has two references to the resource `mower_state_secondary_manual_action_required`. They cover the following cases.

| App state or combination | Meaning and qualification |
| --- | --- |
| Off | Mower application reports off. This is not necessarily a firmware fault. |
| Waiting for safety PIN | The safety authentication state is not satisfied. This is separate from the saved Require PIN preference. |
| Pending start | Also covers the native waiting-for-start, waiting-for-STOP-release and start-integrity-check phases. A brief appearance can be normal. |
| Stopped | Includes manual STOP/latched STOP and startup states. The text does not explain which input or acknowledgement is missing. |
| Unknown | The app has no recognized application state. It is not a specific native fault code. |
| In operation or Restricted, activity Stopped in garden, mode other than Point of interest | Produces this message unless the higher-priority inactivity reason is Planning or Searching for satellites. |

Before these branches, a forced firmware update or installation guide suppresses secondary text; a pending command substitutes progress text; disconnection substitutes disconnected text except in Error/Fatal error. Error and Fatal error normally display the error-code description instead. Thus a motor fault and this exact dashboard wording are related through state transitions, not a one-to-one error-code mapping.

Inspected source locations: `yo/b.java:274` (state mapping), `yo/b.java:177` and `:300` (stopped-in-garden branch), `qo/e.java:428` (resource ID), plus the app resource declaration. Source hashes are retained in the [machine-readable catalogue](verification/manual-action-catalogue-2026-11-01.json). Decompiled/OEM inputs stay private.

## What the current mower actually reports

A read-only, service-authenticated capture returned all 33 declared getters successfully, then logged out. It sent no PIN, Start, error confirmation, latch reset, keep-alive, settings or firmware operation. The owner had woken the mower and reported the home screen.

| Item | Observed |
| --- | --- |
| Main application / internal state | Stopped / Stopped |
| Active mower error / active integrity errors | No message / zero |
| Driver owner / planner restriction | None / none |
| HMI | In menu, Main menu view |
| Physical STOP status | Released (`false`) |
| Software STOP activated / deactivation blocked | Both `true` |
| Wheel and blade two-action latches | Both active |
| Recorded lift/tilt/collision/upside-down latch reasons | All `false` |
| Current lift/tilt/collision inputs in blade gate | All `false` |
| Wheel/blade/height start gates | Closed |
| Require PIN preference / local operator | Off / logged in |
| Diagnostic link's permission to enter safety PIN | False; not a claim that the global safety PIN is unsatisfied |
| Charging connection / charging power | Both disconnected |
| Battery | 42% |

This proves that a released physical STOP input is distinct from the software STOP and two-action latches. It does **not** prove those latches are stale: they can be normal pending-start requirements. An actual failed command and its transition/log sequence are still needed. Startup logs independently show native startup selecting Stopped because both two-action latches are set.

One initial hypothesis was eliminated: `Hmi.GetRemoteControlAvailable` is **hardcoded true** in this build, at handler `0x081A3CCA`. It reports a capability used by the app, not a dynamic safety permission. Its true value does not mean the motors are allowed to start.

Raw capture: `firmware-research/private/restart-analysis-20261024/recovery-gates-20261102T043314504587Z/result.json`. An earlier attempt timed out during Bluetooth connection before any identity/query read; it is retained separately and is not a reproduced mower lockup.

## Working Start comparison

The owner confirmed the app showed Stopped/manual action and offered no Start
action. That is an app admission restriction, not a transmitted failed Start.
The owner then selected the normal local Mow sequence and reported that it
attempted to start/search for satellites. The next complete33-getter capture
showed internal Running a mode, application In operation, no error, and the
MowerApp driver owner. Software STOP and both two-action latches were now false.
The wheel and height start gates were open. STOP deactivation blocking remained
true even in this working state, so it must not be treated alone as a stuck gate.

The precise captured inactivity reason was Planning, with activity None. This
proves Start admission and normal latch release; it is not a field mowing pass
or a reproduced satellite fault. The native log records one Start and internal
transitions `2 -> 5 -> 9 -> 7` (Stopped, waiting for STOP release, startup checks,
running a mode), consistent with the public reads.

The complete working capture is
`firmware-research/private/restart-analysis-20261024/recovery-gates-20261102T044908406808Z/`.
A separate four-log request timed out at its90-second budget after preserving
all19 status fields and two complete closed logs. One of those logs contains
the Start sequence. It remains a **partial log capture**, not a completed one.
`capture_mow_start.py --logs --fast-logs` now has a log-prefix-only listing and
the already-qualified1800-byte read size with EOF/close checks. Four offline
failure/cleanup cases passed; this new log-list path is not yet live-qualified.

See the [before/after verification](verification/recovery-start-comparison-2026-11-01.json).

## Saved STOP and Start comparison in the app

Open **Recovery → Saved STOP and Start comparison** to view the two saved
capture windows. The PC shows the physical STOP input, software STOP, release
blocking, wheel and blade latches, and each start gate separately. After local
Start, the wheel and height gates opened during Planning. The blade gate was
closed in both captures. Each reading belongs to its displayed capture window.

The local import checks the original file digests against the saved witness
record and preserves the UTC timestamps. It copies only the displayed readings
and capture metadata. The saved app map supplies the local mower association.
The private reference is served for that selected mower and stays separate
from current status and the recovery dry run.

To verify or recreate this archive from the repository root, use the saved
map file for the mower. Add `--save` to store the checked comparison on the PC.

```powershell
.\app\server\.venv\Scripts\python.exe -B -m app.server.recovery_reference --capture-root 'firmware-research/private/restart-analysis-20261024' --site-map '<saved mower map latest.json>'
```

[Archive and browser verification](verification/recovery-reference-2026-11-10.json)

## Native start requirements in the app

Open **Recovery → Native start requirements** for the selected mower's most
recent public start-state capture. **Read nearby start requirements** collects
one sample while the mower is awake within the PC's Bluetooth range. The
reader uses the existing nearby-device configuration and shares the location
and sensor reader lock. A paired phone can view the saved sample.

Each motor card shows the reported start gate and the reasons returned by
its getter. The expandable lists retain inactive and unavailable flags.
Software STOP, the two-action latches, operator status, planner restrictions,
and system readings are shown in their own groups. The physical STOP switch
and Main's internal-state getter require service access. Their rows show
**Service access required**. The public motor-gate STOP flags are displayed
as reported.

The report retains each successful getter's timestamp. Getters run in sequence
during the displayed capture window. The freshness badge expires after 90
seconds from the oldest successful reply. A failed capture retains the last
accepted report. Start admission still depends on the mower's current state.
[Husqvarna start and stop guide](https://www.husqvarna.com/au/support/automower-won-t-start-or-keeps-stopping-ka-01503/)

The reader supports Main `40.16_Main-App-P21NA_112.3`. It checks the expected
serial and version before the 26 public, zero-input getters. Their scalar
widths, units and enum mappings are in
[`start_requirements_schema.json`](../firmware-research/start_requirements_schema.json).
The frame guard allows these getters and link setup/close. Total capture time
is limited to 50 seconds. A Bluetooth read can wake a reachable processor.

`GET /api/start-requirements?expected_mower_id=…` reads the PC cache.
`POST /api/start-requirements/read` accepts only `expected_mower_id` from the
PC app. Raw captures stay in ignored
`app/private/start-requirements/captures/`. The report cache is bound to the
account mower, serial, firmware and schema.
[App and reader verification](verification/start-requirements-2026-11-10.json)

The November 10 public read reached the owner mower and returned all 26 getters
successfully. It reported Stopped, software STOP active, and both two-action
latches inactive. Wheel, blade and height gates were closed, each with its
STOP-active flag set. The blade gate also reported warning-sound and standstill
timeout flags. Battery level was 45%. The original unrecoverable Start bug
remains unresolved. The sample is saved in the PC cache with its original times.

## Charging reproduction and the EPOS-cloud prompt

November 2 update: the owner reports that charging completed and the mower is
mowing correctly. Deliberate reproduction is on hold at the owner's request;
resume diagnosis when the failure next occurs naturally. This is a working
charge/mow observation, not a verified fix. Automatic/app fault recovery remains
a separate requested improvement in the [roadmap](440IQ_FEATURE_ROADMAP.md).

During the preceding trip to the charging station, the PC lost Bluetooth
reachability; a15-second scan did not see the mower, and
temporarily disabling the phone's Bluetooth did not restore the PC connection.
That does not establish a mower crash, and no reset was requested.

The owner also reported an EPOS-cloud activation update prompt and did not apply
the update. The inspected app's `CheckFirmwareUpdateRequireUseCase` reads
`EposService.getAvailable2`. For P21NA, false means update required; **a failed
read is also converted to false**. A later unsupported-cloud-host result can
also request an update. Thus this prompt alone is not proof that a newer package
was downloaded, that the installed EPOS setup stopped working, or that the
custom patch caused a failure. Current FOTA/EPOS flags at the dock remain unread
because the PC cannot connect; those possibilities are unresolved.

Husqvarna documents cloud corrections and a local reference station as separate
iQ installation options. [Official iQ FAQ](https://www.husqvarna.com/us/discover/how-tos-and-guides/wireless-automower-faqs/).
No official update, EPOS setting change or map reset was requested. An official
image could replace the owner-update extensions; inspect the offered package
and preserve the qualified baseline before any installation decision.

## Remote Park returned to Stopped

On November 7, 2026, the PC companion sent one `ParkUntilNextSchedule` request.
The mower reported `STOPPED` at 22% with error code 0 before the request.
Husqvarna accepted it with HTTP `202`. The mower briefly reported `IN_OPERATION`
with the `FORCE_PARK` override, then returned to `STOPPED`. Both reports had
`NOT_APPLICABLE` activity. The three-minute check ended with `STOPPED` as the
latest report and docking unconfirmed. The owner saw "Manual action required"
in Automower Connect. The native reason for returning to `STOPPED` remains
unknown.

The owner identified this as a local-only action to eliminate. When the route
and motion checks pass, a single remote Park command should send the mower to
the charger without a visit to the mower. Confirm arrival or charging during
the [recovery acceptance test](440IQ_FEATURE_ROADMAP.md#2-automatic-and-app-based-fault-recovery).
The [Park result](440IQ_APP_CONTROLS.md#park-status) now separates the override,
travel, stops and charger reports on the app's command card.

## Direct Pause without a physical STOP

On November 14, the mower was parked nearby in POI mode but reported native
Operating (6) with driver owner 1. One cloud Pause received HTTP 202; a
subsequent native read still showed those values. That acceptance did not
establish a stopped state.

One direct `MowerApp.Pause` (`4586/5`) with Service access then returned success.
Three native snapshots showed Paused (5), driver owner 0 and no active error.
Public logout was verified. No operator PIN, local button action, Start,
error clearing or firmware request was part of the helper. The complete
baseline subsequently matched all 128 public image fingerprints while paused.
[Owner-device evidence](verification/native-pause-live-2026-11-14.json)

The [one-shot helper](../firmware-research/native_pause_once.py) defaults to an
offline metadata check. It rejects Start, installer, endpoint and arbitrary
read operations before transport and preserves its live claim. Do not repeat
that claim. This establishes remote Pause on this owner Main 112.3 device;
it does not establish Stopped (2), a general fault recovery or an app control.
The older installer and connection candidate still require Stopped. The
separate Paused-aware pair subsequently passed a complete diagnostic write and
exact restore with driver release, no physical STOP, no PIN and no Pico.
[Live qualification](440IQ_ONBOARD_LOGGING.md#november-14-live-paused-write-and-restore)
does not turn Paused into Stopped or establish a general recovery command.

## All motor-start gate fields exposed by this firmware

These are underlying inhibitors to inspect, not additional claims that each one directly displays the exact phrase. A cleared physical input may coexist with a latched requirement.

| Native gate field | Applies to |
| --- | --- |
| `pinCodeNeeded` | Wheel, Blade, Height |
| `stopButtonActive` | Wheel, Blade, Height |
| `onOffSwitchInactive` | Wheel, Blade, Height |
| `memoryFailure` | Wheel, Blade, Height |
| `powerModeLedFailure` | Wheel, Blade, Height |
| `twoSeparateActionsNeeded` | Wheel, Blade |
| `noLoopSignal` | Wheel, Blade |
| `outsideBoundary` | Wheel, Blade |
| `tiltSensorFailure` | Wheel, Blade |
| `upsideDown` | Wheel, Blade |
| `isCharging` | Wheel, Blade, Height |
| `collisionSensorFailure` | Wheel, Blade, Height |
| `isSpeedAboveLimit` | Wheel |
| `childFootWheelBlocked` | Wheel |
| `lifted` | Blade |
| `tilted` | Blade |
| `collision` | Blade |
| `childfoot` | Blade |
| `needWarningSound` | Blade |
| `standStillTimedOut` | Blade |

Two-action detail getters separately expose wheel `active`, `lift10s`, `upsideDown`, and blade `active`, `lift10s`, `tilt10s`, `collision10s`, `upsideDown`. The STOP interface separately exposes physical status, software activation and deactivation blocking. The read-only capture decodes each field independently using this exact model, preserving denied/unknown responses as unknown.

## Existing recovery paths

- A start in native Stopped enters waiting for STOP release. It advances only when software STOP is inactive and the wheel two-action latch is clear; timeout returns it to Stopped.
- A start can also be rejected because another module owns the driver mutex. The native rejection log is `MowerApp.c:480`. No such owner exists in the current snapshot.
- Error can automatically return through startup checks when `HasLastErrorBeenResolved()` succeeds. The native policy table alone does not prove that a particular physical error will resolve.
- For a confirmable error in Error state, `MowerApp.ConfirmError` (`4586/9`) can move to Paused; Start is a separate operation. `IsErrorConfirmable` (`4586/8`) reports admission. Service authentication permits confirmation, while normal Start (`4586/4`) requires operator/advanced authentication.
- Fatal error has no equivalent direct confirmation transition in the published state machine; STOP activation returns it to Stopped. That does not by itself repair a defect or release safety latches.

Husqvarna also documents local recovery after STOP, tipping or collision, and an app Reset Error action for some other faults. Those are current vendor behaviors, not decisions about which restrictions this project should retain. [Official recovery guidance](https://us-support.husqvarna.com/en/automower/KA-01096).

## App recovery dry run

Open **Automations → Recovery policy dry run**, or follow **Open recovery dry
run** from **Recovery**. Choose the current cached cloud report or use **Load
saved reports** for the selected mower. Choose scenario assumptions for the
cause and for STOP and interlocks, then run the checks.

The picker shows up to 100 saved observations and 200 archived transition
records. When both record the same PC receipt and mower status time, it shows
the observation. A transition can preserve state or fault evidence even if a
full observation was never saved. New transitions capture connection, battery
and cloud acknowledgement capability from the same report. Older transitions
display unknown fields and any recorded observation gap.

The model checks the selected mower, confirmed connectivity, ordered PC
receipt and mower status times, Error state, and cloud acknowledgement flags.
It uses a three-minute freshness limit. A saved report is evaluated as of its
original PC receipt and keeps earlier attempt evidence unknown. Stopped with
code zero calls for STOP and start review. Fatal, lifted and other selected
local safety conditions are shown separately.

The first cause checks cover Trapped, Empty battery, Stuck in charging station
and Charging station blocked. A hypothetical cleared cause and clear interlocks
can pass a current scenario. A previous accepted or uncertain acknowledgement
requires a verified newer clearing report before a later occurrence can pass.
The app clears the scenario when its report or command evidence changes.

The result is a read-only simulation. Physical clearance and actual recovery
need independent verification. Automatic recovery also needs a qualified
condition detector and retry policy.
[Software and browser verification](verification/recovery-dry-run-2026-11-10.json)
[Saved report verification](verification/recovery-saved-reports-2026-11-10.json)

### Draft a recovery rule

Under **Recovery rule drafts**, select **New rule draft**. Choose an error
code, an optional minimum battery level, an action and a lifetime of 1 to
168 hours. Use code zero for a Stopped notice. That trigger also requires
the report's state to be `STOPPED`.

**Preview rule draft** can test an unsaved edit against the current report
or a saved observation. A notice needs a matching, fresh report. An
acknowledgement also needs the cause, STOP, interlock and prior-attempt
checks above. A saved observation keeps prior attempts unknown. Its freshness
uses the original receipt, while draft expiry uses the time of the preview.

Save or delete a draft on this PC for the selected mower. Saving starts its
selected lifetime, and the editor protects changes from other windows. The
preview describes the proposed action and the checks it would need. Actual
rule execution remains a separate qualification.
[Rule draft verification](verification/recovery-rule-drafts-2026-11-10.json)

## Complete native message-policy inventory

The native table at `0x0809EDD8` has 89 explicit rows: 35 fatal, 38 confirmable (including neutral No message), and 16 nonfatal/nonconfirmable. The shared API enum has another 81 codes without an explicit row. If one of those is actually raised as an application error, the default is fatal/nonconfirmable with the override off. Many enum codes are informational or belong to accessories/other platforms; their presence is not proof this 440 iQ can emit them.

The fatal and confirmation functions were executed as unchanged ARM instructions for all 170 enum values and two unknown values, with both values of the existing all-errors override: **688 executions passed**. This validates the lookup interpretation only. It does not validate recovery, mowing, sensor behavior or changing the override. The override was not changed or assumed to be readable at service level.

Classification below uses the override **off**. The choices for future automatic recovery or app acknowledgement remain open; confirmable means the existing native API accepts confirmation in the correct state, not that an active physical problem is gone.

| Code | Condition / message | Native policy | Future recovery decision |
| --- | --- | --- | --- |
| 0 | No message | Neutral entry; no fault | Not a fault |
| 1 | Outside working area | Fatal; no direct confirmation | Pending |
| 2 | No loop signal | Nonfatal; not directly confirmable | Pending |
| 3 | Wrong loop signal | Default fallback; applicability unproven | Pending |
| 4 | Front loop sensor defect | Fatal; no direct confirmation | Pending |
| 5 | Rear loop sensor defect | Default fallback; applicability unproven | Pending |
| 6 | Left loop sensor defect | Default fallback; applicability unproven | Pending |
| 7 | Right loop sensor defect | Default fallback; applicability unproven | Pending |
| 8 | Wrong PIN | Default fallback; applicability unproven | Pending |
| 9 | Trapped | Confirmable in Error state | Pending |
| 10 | Upside down | Fatal; no direct confirmation | Pending |
| 11 | Low battery voltage | Default fallback; applicability unproven | Pending |
| 12 | Empty battery | Confirmable in Error state | Pending |
| 13 | No drive | Confirmable in Error state | Pending |
| 14 | Temporary lifted | Default fallback; applicability unproven | Pending |
| 15 | Lifted | Fatal; no direct confirmation | Pending |
| 16 | Stuck in charging station | Confirmable in Error state | Pending |
| 17 | Charging station blocked | Confirmable in Error state | Pending |
| 18 | Rear collision sensor | Fatal; no direct confirmation | Pending |
| 19 | Front collision sensor | Fatal; no direct confirmation | Pending |
| 20 | Right wheel motor blocked | Confirmable in Error state | Pending |
| 21 | Left wheel motor blocked | Confirmable in Error state | Pending |
| 22 | Right wheel drive system | Confirmable in Error state | Pending |
| 23 | Left wheel drive system | Confirmable in Error state | Pending |
| 24 | Cutting motor drive defect | Fatal; no direct confirmation | Pending |
| 25 | Cutting means blocked | Confirmable in Error state | Pending |
| 26 | Invalid sub-device/mower ID | Fatal; no direct confirmation | Pending |
| 27 | NVRAM data set to default | Default fallback; applicability unproven | Pending |
| 28 | Unsolved NVRAM fail | Fatal; no direct confirmation | Pending |
| 29 | Too steep slope | Confirmable in Error state | Pending |
| 30 | Charging System Problem | Fatal; no direct confirmation | Pending |
| 31 | Failed Start/Stop button | Fatal; no direct confirmation | Pending |
| 32 | Failed Tilt sensor | Fatal; no direct confirmation | Pending |
| 33 | Max tilt angle reached | Fatal; no direct confirmation | Pending |
| 34 | Cut means turn off in slope | Default fallback; applicability unproven | Pending |
| 35 | Right wheel overloaded | Fatal; no direct confirmation | Pending |
| 36 | Left wheel overloaded | Fatal; no direct confirmation | Pending |
| 37 | Too high charging current | Fatal; no direct confirmation | Pending |
| 38 | No connection with slave mcu | Fatal; no direct confirmation | Pending |
| 39 | Cutting means overloaded | Default fallback; applicability unproven | Pending |
| 40 | Limited cutting height range | Default fallback; applicability unproven | Pending |
| 41 | Cutting height drift | Default fallback; applicability unproven | Pending |
| 42 | Cutting height limited | Default fallback; applicability unproven | Pending |
| 43 | Cutting height drive system | Confirmable in Error state | Pending |
| 44 | High cutting height current | Default fallback; applicability unproven | Pending |
| 45 | Running in opposite direction | Default fallback; applicability unproven | Pending |
| 46 | Cutting height blocked | Confirmable in Error state | Pending |
| 47 | Undefined cut height problem | Confirmable in Error state | Pending |
| 48 | Problems when com with cs | Confirmable in Error state | Pending |
| 49 | Error reported from US | Default fallback; applicability unproven | Pending |
| 50 | Guide 1 not present in system | Default fallback; applicability unproven | Pending |
| 51 | Guide 2 not present in system | Default fallback; applicability unproven | Pending |
| 52 | Guide 3 not present in system | Default fallback; applicability unproven | Pending |
| 53 | Problem with GPS map signal | Default fallback; applicability unproven | Pending |
| 54 | Weak GPS map signal | Default fallback; applicability unproven | Pending |
| 55 | Follow boundary around detect | Default fallback; applicability unproven | Pending |
| 56 | Guide calibration success | Default fallback; applicability unproven | Pending |
| 57 | Guide calibration failed | Default fallback; applicability unproven | Pending |
| 58 | Bat type sensor NOK for bat A | Fatal; no direct confirmation | Pending |
| 59 | Bat type sensor NOK for bat B | Default fallback; applicability unproven | Pending |
| 60 | Bat temp sensor NOK for bat A | Fatal; no direct confirmation | Pending |
| 61 | Bat temp sensor NOK for bat B | Default fallback; applicability unproven | Pending |
| 62 | Too high/low temp for bat A | Nonfatal; not directly confirmable | Pending |
| 63 | Too high/low temp for bat B | Default fallback; applicability unproven | Pending |
| 64 | Too low voltage for bat A | Fatal; no direct confirmation | Pending |
| 65 | Too low voltage for bat B | Default fallback; applicability unproven | Pending |
| 66 | No valid battery found | Fatal; no direct confirmation | Pending |
| 67 | Too many batteries | Default fallback; applicability unproven | Pending |
| 68 | Few batteries for this device | Default fallback; applicability unproven | Pending |
| 69 | Alarm Main switch to off | Default fallback; applicability unproven | Pending |
| 70 | Alarm Stop button pressed | Default fallback; applicability unproven | Pending |
| 71 | Alarm Lifted | Default fallback; applicability unproven | Pending |
| 72 | Alarm Upside down | Default fallback; applicability unproven | Pending |
| 73 | Alarm Motion of mower | Default fallback; applicability unproven | Pending |
| 74 | Alarm Outside geofence | Default fallback; applicability unproven | Pending |
| 75 | CS communication OK | Default fallback; applicability unproven | Pending |
| 76 | CS communication failed | Nonfatal; not directly confirmable | Pending |
| 77 | Com board not available | Default fallback; applicability unproven | Pending |
| 78 | Slipped | Confirmable in Error state | Pending |
| 79 | Invalid battery combination for this device | Default fallback; applicability unproven | Pending |
| 80 | Imbalanced Cutting Disk Detected | Default fallback; applicability unproven | Pending |
| 81 | Safety Function Faulty | Fatal; no direct confirmation | Pending |
| 82 | Rear right wheel motor blocked | Confirmable in Error state | Pending |
| 83 | Rear left wheel motor blocked | Confirmable in Error state | Pending |
| 84 | Rear right wheel drive system | Confirmable in Error state | Pending |
| 85 | Rear left wheel drive system | Confirmable in Error state | Pending |
| 86 | Rear right wheel overloaded | Default fallback; applicability unproven | Pending |
| 87 | Rear left wheel overloaded | Default fallback; applicability unproven | Pending |
| 88 | Invalid values from the angular sensor | Fatal; no direct confirmation | Pending |
| 89 | Invalid setup of nodes in the system | Fatal; no direct confirmation | Pending |
| 90 | No power in Charging Station | Nonfatal; not directly confirmable | Pending |
| 91 | Invalid values from the switch cord sensor | Fatal; no direct confirmation | Pending |
| 92 | Programmed working area (site map) does not exit or is not valid | Default fallback; applicability unproven | Pending |
| 93 | Hi-resolution positioning system has no valid position | Nonfatal; not directly confirmable | Pending |
| 94 | Reference station communication disturbed | Nonfatal; not directly confirmable | Pending |
| 95 | Cutting deck folding mechanism is not locked | Confirmable in Error state | Pending |
| 96 | Too high current on right wheel brush motor | Confirmable in Error state | Pending |
| 97 | Too high current on left wheel brush motor | Confirmable in Error state | Pending |
| 98 | No communication, error or test fail on ultrasonic sensor 1 | Default fallback; applicability unproven | Pending |
| 99 | No communication, error or test fail on ultrasonic sensor 2 | Default fallback; applicability unproven | Pending |
| 100 | No communication, error or test fail on ultrasonic sensor 3 | Default fallback; applicability unproven | Pending |
| 101 | No communication, error or test fail on ultrasonic sensor 4 | Default fallback; applicability unproven | Pending |
| 102 | Cutting motor 1 has fault in drive electronics or motor | Confirmable in Error state | Pending |
| 103 | Cutting motor 2 has fault in drive electronics or motor | Confirmable in Error state | Pending |
| 104 | Cutting motor 3 has fault in drive electronics or motor | Confirmable in Error state | Pending |
| 105 | One of the lift sensors are defect | Fatal; no direct confirmation | Pending |
| 106 | One of the collision sensors are defect | Fatal; no direct confirmation | Pending |
| 107 | Docking sensor is defect | Confirmable in Error state | Pending |
| 108 | The sensor checking locked position of cutting deck release lever is defect | Confirmable in Error state | Pending |
| 109 | One or more loop sensors are defect | Fatal; no direct confirmation | Pending |
| 110 | Mower is jammed or collision sensor is defect | Fatal; no direct confirmation | Pending |
| 111 | Hi-resolution positioning system has no confirmed position | Default fallback; applicability unproven | Pending |
| 112 | Major imbalance in cutting disk | Confirmable in Error state | Pending |
| 113 | Working area contains too many waypoints | Confirmable in Error state | Pending |
| 114 | The discharge current from the battery is too high | Confirmable in Error state | Pending |
| 115 | The current between parts in the mower is too high | Fatal; no direct confirmation | Pending |
| 116 | The power loss from the PSU to the battery is too high. Checked during charging | Fatal; no direct confirmation | Pending |
| 117 | The power loss P = I*( U1 - U2 ) between two boards in the mower is too high | Fatal; no direct confirmation | Pending |
| 118 | Charging System Problem | Nonfatal; not directly confirmable | Pending |
| 119 | Mobile Loop fault detected | Fatal; no direct confirmation | Pending |
| 120 | Voltage tolerance error detected | Default fallback; applicability unproven | Pending |
| 121 | Temperature out of range detected | Nonfatal; not directly confirmable | Pending |
| 123 | Error, mower failed to reach destination | Confirmable in Error state | Pending |
| 124 | Warning, Mower failed to reach destination | Default fallback; applicability unproven | Pending |
| 125 | Warning, Battery needs replacement | Default fallback; applicability unproven | Pending |
| 126 | Battery is near end of life | Confirmable in Error state | Pending |
| 127 | BMS FET error | Fatal; no direct confirmation | Pending |
| 128 | Multiple Reference stations seen | Default fallback; applicability unproven | Pending |
| 129 | Edge motor blocked | Confirmable in Error state | Pending |
| 130 | Edge motor imbalanced | Default fallback; applicability unproven | Pending |
| 131 | Lifted in link arm | Fatal; no direct confirmation | Pending |
| 132 | EPOS accessory is missing | Confirmable in Error state | Pending |
| 133 | Bluetooth communication with CS failed | Nonfatal; not directly confirmable | Pending |
| 134 | Invalid SW configuration | Nonfatal; not directly confirmable | Pending |
| 135 | Error reported from Radar | Default fallback; applicability unproven | Pending |
| 136 | The reference station and/or charging station has been moved | Default fallback; applicability unproven | Pending |
| 141 | One of the Wheel brushes lost connection | Confirmable in Error state | Pending |
| 142 | Self-diagnostic error detected, e.g. some sensor malfunctioned | Confirmable in Error state | Pending |
| 143 | One of e-fuses triggered fault flag, e.g. overcurrent, under- or overvoltage | Default fallback; applicability unproven | Pending |
| 144 | Loop wire broken | Default fallback; applicability unproven | Pending |
| 145 | No correction data available | Nonfatal; not directly confirmable | Pending |
| 148 | Chassis collision | Default fallback; applicability unproven | Pending |
| 149 | Camera view is limited (dirt on lens, wet, vision malfunction) | Nonfatal; not directly confirmable | Pending |
| 151 | Poor vision performance | Default fallback; applicability unproven | Pending |
| 152 | Vision system error | Nonfatal; not directly confirmable | Pending |
| 153 | Charging aborted | Default fallback; applicability unproven | Pending |
| 154 | Water hose found in working area | Default fallback; applicability unproven | Pending |
| 155 | PIN code changed | Default fallback; applicability unproven | Pending |
| 156 | WiFi Setting e.g SSID added/changed/deleted | Default fallback; applicability unproven | Pending |
| 157 | Bluetooth paired device/ device name added/changed/deleted | Default fallback; applicability unproven | Pending |
| 158 | Cellular setting e.g modem on/off added/deleted/changed | Default fallback; applicability unproven | Pending |
| 159 | Mower installation position changed | Default fallback; applicability unproven | Pending |
| 160 | Firmware has been updated | Default fallback; applicability unproven | Pending |
| 161 | No charging station signal | Nonfatal; not directly confirmable | REC-CS-161 simulation only |
| 162 | Wet camera glass | Nonfatal; not directly confirmable | Pending |
| 163 | Blemished camera glass | Nonfatal; not directly confirmable | Pending |
| 20001 | Temperature outside operating range | Default fallback; applicability unproven | Pending |
| 20002 | Hardware error | Default fallback; applicability unproven | Pending |
| 20003 | Sky view partially obscured | Default fallback; applicability unproven | Pending |
| 20004 | No satellites detected | Default fallback; applicability unproven | Pending |
| 40001 | Temperature outside operating range | Default fallback; applicability unproven | Pending |
| 40002 | Hardware error | Default fallback; applicability unproven | Pending |
| 40003 | Charging current outside operating range | Default fallback; applicability unproven | Pending |
| 40004 | Current in boundary loop outside operating range | Default fallback; applicability unproven | Pending |
| 40005 | Current in guide 1 loop outside operating range | Default fallback; applicability unproven | Pending |
| 40006 | Current in guide 2 loop outside operating range | Default fallback; applicability unproven | Pending |
| 40007 | Current in guide 3 loop outside operating range | Default fallback; applicability unproven | Pending |
| 40008 | Current in near field loop outside operating range | Default fallback; applicability unproven | Pending |
| 40009 | Current in far field loop outside operating range | Default fallback; applicability unproven | Pending |
| 40010 | Input voltage outside operating range | Default fallback; applicability unproven | Pending |

## Next controlled checks

1. Preserve the November24 failed-state and successful local Start comparison. The later attempt released STOP/two-action latches and reached In Operation/searching for satellites. Do not treat that recovery as a firmware fix or deliberately recreate the fault. If its successful internal trace becomes available in a closed log, compare it with the four earlier acknowledgement timeouts.
2. Compare the captured failed sequence with the historical successful Start path. Distinguish physical STOP, pending two-action acknowledgement and HMI authentication from a stale cleared-fault latch. The November2 successful charge/mow cycle did not establish a fix. No additional deliberate reproduction is requested.
3. Reproduce the identified faulty transition in an offline regression before a targeted firmware change. Any changed sector needs its own matched installer, exact restore and recovery qualification; the accepted fixed sector6/23 worker is not a general updater.
4. Choose automatic recovery or explicit app acknowledgement per cleared-fault class. Preserve active STOP/lift/tilt/blade/wheel interlocks; current local acknowledgement requirements are not assumed necessary. No blanket error bypass or fault-code suppression has been selected.

Tools: `firmware-research/capture_recovery_state.py` (33 fixed zero-argument getters, optional service read access) and `firmware-research/inspect_recovery_policy.py` (offline catalogue and native lookup verification). PIN-free/Pico-free installation remains qualified as documented in [the update protocol](440IQ_WIFI_FIRMWARE_PROTOCOL.md).
