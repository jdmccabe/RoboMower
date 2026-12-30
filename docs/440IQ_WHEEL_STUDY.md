# Wheel traction study

Stationary and moving Bluetooth captures passed. Opposing wheel speeds
coincided with changes in heading and orientation. The next field check
needs repeatable firm-ground turns to calibrate the model. The suspected
tall grass incident remains unlabelled.

## Wheel and IMU timing, December 28

The earlier moving study received left wheel speed and orientation a median
345 ms apart. The fixed wheel speed getters return signed mm/s without a
timestamp. The local IMU reports yaw and a 16-bit millisecond counter.
The built-in wheel and IMU odometry reports a separate 32-bit time field.
Its increments look consistent with milliseconds in these trials. Its units,
heading scale and absolute clock relationship still need calibration.

Two read-only studies of the parked mower used the same four public getters
after serial and Main version verification. The blade and both wheels were
stationary. IMU readiness, sensor status and the raw reliability flag were
checked before and after each burst. The link closed normally in both runs.

| Read order | Frames | Median IMU interval | Median left / right receipt relative to IMU | Longest accepted segment at capture |
|---|---:|---:|---:|---:|
| IMU, left, right, odometry | 48 | 179 ms | +30 / +90 ms | 8.067 s |
| Left, IMU, right, odometry | 48 | 159 ms | −31.5 / +31 ms | 5.365 s |

Each original run excluded one interval. The first compared two clock
increments directly. The IMU and odometry advanced by 140 and 220 ticks
while the respective receipt intervals were 135 and 196 ms. The second
analysis accounts for this difference by checking each clock against its
own receipts. It still splits on residuals over 60 ms, gaps over 250 ms,
repeated timestamps, readiness failures or session changes. These are
experimental timing checks. Neither study establishes wheel acquisition
times. The stored raw evidence remains separate from driving and map data.

* `firmware-research/capture_wheel_sync.py` checks the schema offline by
  default. With `--execute` it checks the selected parked mower and reads
  48 frames. Adding `--observe-return` requires a fresh trip home and
  observes up to 30 seconds, splitting at periodic reference checks. It
  sends no movement command. Incomplete evidence stays in the private
  telemetry directory. A missed connection is never retried automatically.
* `firmware-research/wheel_sync_profile.py` builds an isolated 100-cycle
  recording at a requested 100 ms period. The 13 fixed reads retain both
  wheel selectors, IMU and odometry clocks, sensor status, aggregate speed,
  blade RPM and positioning references. Manual start only, one file,
  no overwrite or automatic activation. The PC decoder
  `server.wheel_sync_log.decode_study` keeps this outside survey history.
  When sequence numbers are absent it splits at collector intervals outside
  75–150 ms. The existing survey remains installed. This experiment has
  no live channel assignment, onboard timing proof or upload qualification.
* `firmware-research/onboard_logger/wheel_sync.c` aligns two wheel streams
  at the middle IMU sample using three frames of source timestamps.
  It needs a shared monotonic clock and independent evidence of sample
  times. It refuses missing quality flags, session breaks, excessive skew,
  gaps and extrapolation. It cannot infer sensor time from a file timestamp.
  The output lags by one frame and requires a separate latency budget.

Run `check_wheel_sync.py --toolchain <ARM GCC bin directory>` from the
onboard logger directory with the local ARM emulator dependencies installed.
The isolated Cortex-M4 test covered 188 cases. A synthetic variable turn
with wheel samples 20 ms early and 18 ms late reduced mean absolute yaw-rate
error from 1.272 to 0.138 degrees/s after alignment. This evaluates timing
on known inputs. Physical slip, sensor delays and wheel calibration remain
unverified. No recovery movement is enabled.

## Return to the charger, December 28

Use an ordinary trip home as a baseline for straight travel and turns.
Compare wheel speeds, heading changes and displacement during actual
motion. There is no particular reason to expect slip on this route.
Record any independently observed slip separately. Absence of an
observation leaves traction unlabelled.

The afternoon return attempt ended with error 12 (empty battery) at a
reported 5%. Both wheels read zero in all 176 samples and the odometry
pose stayed fixed. The owner carried the mower to the dock. Keep this
capture for stationary timing only. Exclude the manual transfer from
odometry, slip and autonomous docking results.

Before another moving study, check the charge again when the observer
is ready. Minimize time parked away from the dock between tests.

## Maintenance approach and survey replay, December 28

The evening maintenance request was accepted. The mower left the dock and
stopped with fault 161 about 9.3 m from its earlier parked fix. The first
fault sample showed zero speed, zero blade RPM and a trusted, reliable fix
with reported accuracy 79 mm. Position quality later improved while the
fault remained. Neither slippage nor satellite loss has been established.
The app reported no remote confirmation option. No second movement request
was sent. Bluetooth did not reach identity verification during travel.

For another normal maintenance approach, the read-only capture tool supports
`--execute --observe-approach REQUEST_ID`. It requires the latest accepted
maintenance request and a newer travelling report. It waits for three
matching advertisements at or above −78 dBm within five seconds, checks the
trip again and verifies the device before collecting up to 60 seconds.
This discovery threshold is provisional. No movement command is included.
The wheel comparison integrates both speeds over the same IMU receipt
window, trimming the first and last frames and splitting around reference
reads. The 400 mm track is still an assumption. A moving comparison with
the fast getters remains outstanding.

From `app`, run `python -m server.survey_replay FROM UNTIL` with timezone-aware
ISO timestamps delimiting Wi-Fi file receipts. The read-only replay uses
native elapsed times, matching device, boot, epoch and origin, consecutive
cycles 2.2–3.0 seconds apart, fault-free blade-off travel and good position
references at every sample. Each prediction starts at one known fix. It
integrates signed aggregate speed and changes in survey yaw in the local
east/north frame. Intermediate positions and headings never correct the
estimate. The endpoint is used for scoring only.

| Travel evidence | Turns agreeing in sign | Median absolute turn error | Four-step windows | Median / worst endpoint error | Closer than keeping initial fix |
|---|---:|---:|---:|---:|---:|
| Earlier archive | 101/101 | 0.60° | 43 | 466 / 1300 mm | 38 |
| Morning approach | 26/26 | 0.45° | 14 | 436 / 939 mm | 11 |
| Evening approach before fault | 35/35 | 0.70° | 13 | 328 / 902 mm | 13 |

Turns use 10–100° changes in position heading. Four-step windows are
non-overlapping and typically span 10.15 seconds. Across the evening's
60 single intervals, median error was 157 mm. One apparently straight
2.97-second interval predicted 1.59 m of travel against 0.70 m measured.
The older archive also had a 500 mm straight-interval error in 2.55 seconds.
Similar endpoint speeds do not establish constant speed between fixes.

These are consistency checks on related mower sensors during good reception.
Survey orientation and the fast IMU getter are separate sources. Neither
independent wheel scale nor drift during actual signal loss is calibrated.
Keep the survey outside the driving loop. The next comparison needs
individual wheel speeds and IMU yaw during ordinary motion on firm ground.

## Rock border by the house

The owner found the mower roughly one foot beyond the lawn on rocks near
a wall. They returned it to the lawn and sent it home. The earlier log
showed an intervening change of boot identity after parking. Three samples
reported motion with the blade at zero RPM and positioning marked unreliable.
Fault 161 appeared approximately 95 seconds after the last of the three.
The station light was steady green when checked later. A fault about the
station signal does not diagnose a satellite reflection or a boundary
crossing. The original reason for movement, exact track and heading are
unknown. Preserve the owner's account separately from the sensor evidence.

**Simulation → Rock border by the house** defaults to the recorded case.
In the December 28 UTC receipt window, cycles 62–64 reported 325, 104 and
300 mm/s. XY accuracy fields were 100000, 100031 and 105060 mm. These are
unusable reported uncertainties, not measured displacements. Error 161
first appeared at cycle 101, 95.202 seconds after cycle 64 by mower time.
The heading, rear clearance and permitted route are unknown. The simulator
holds here and also holds for an actual outside-boundary position.

Only the **interior grass edge** comparison assumes a known position inside
the original allowed region. A grass edge is not a permission boundary.
The model requires a clear track and enough room around the whole footprint
for four seconds at 150 mm/s, 60 mm for braking, 10% drift and initial
uncertainty. With a 50 mm initial bound this requires more than 776 mm
of clearance. The interior example assumes 800 mm. Its perpendicular
30.5 cm grass overrun on firm ground at 2° slope ends after 45 cm of
straight reverse with 5 cm of margin. No trial changes the boundary,
starts blades, credits cutting or issues commands. Do not recreate the
incident by driving onto rocks.

The owner's subsequent trip home yielded a separate moving study with
42 wheel pairs, 41 usable for position and timing. The detector compares
continuous runs of three or more opposing wheel pairs, including uneven
turns. It integrates each wheel with its own receipt times and compares
the signed model turn to both heading and orientation changes. The two
reported angles may share underlying sensors. One turn showed about 58°
of heading change, 63° of orientation change and 140° from the wheel model.
This merits review, not a slip label. No paired wheel data was recorded
during the original excursion.

## Stationary EPOS evidence, December 30

`firmware-research/onboard_logger/fix_watch.c` is a standalone Cortex-M4
diagnostic candidate. It returns a set of observed problems across three
samples. It has no persistent state, control output, firmware hook or
authority to clear a fault. Zero only means the samples agree. A common
17 cm bias can still pass this comparison. The position limits match the
PC lab (50 mm and 3°, 400–750 ms intervals and 250 ms maximum final age).
Pitch or roll outside the wheel experiment's ±30° range is reported
separately from faults. None of these are field safety thresholds.

The live PC receiver supplied the stationary rows without a new request.
The emulator replay used fixed receipt ranges, each from one device, boot,
reset and epoch, with consecutive cycles. Survey ticks never count as fix
acquisition times. Every recorded window lacked verified source timing,
individual stationary wheels, original boundary and complete interlock evidence.

| UTC receipt and cycles | Three-sample windows | Evidence |
|---|---:|---|
| Dec 28, 61–101 | 39 | Unreliable position throughout. Four windows include movement. The last includes fault 161. |
| Dec 28, 6748–6766 | 17 | Fault 15 cleared for cycle 6753 at 72.2° pitch and returned at 6754. Error zero alone cannot establish recovery. |
| Dec 29, 1–21 | 19 | Pitch changed from 81.1° to −1.2° while error 10 remained through cycle 15. A level reading alone cannot establish recovery either. |
| Dec 30, 33876–34007 | 130 | Speed and blade RPM zero, no error. All reported 61 mm and 9° at 2529–2537 ms intervals. |

Run `check_fix_watch.py --toolchain <ARM GCC bin directory>` from the
onboard logger directory. Add `--archive ../../app/private/onboard/received.sqlite3`
only for this private archive. The synthetic suite runs independently.
The emulator allowed stack writes only and checked the calling convention.
With the public gate observer below, the build used 722 bytes of code and
up to 24 observed stack bytes.
Discarding the temporary executable restores the offline test environment.

**Integration limit.** Main 112.3 exposes `LocalPosition.GetCoordinate`
without a source time. `PositionFusion.GetState` includes a time but the
clock and correspondence to a fresh EPOS measurement are unverified.
`VirtualBoundary.IsOutsideAny` and `WorkingAreaSensor.IsOutsideAnyHardBoundary`
require a selection. Neither alone proves a clear swept route. The present
survey lacks those selectors and separate wheel readings. Driver speed
has no validated independence from wheel spin. A stationary study can
compare clocks and quality reports but cannot prove ground travel, braking
or rear clearance.

Before any live integration, verify the time basis, map selection and
source quality on passive evidence. Start with a finite stationary shadow
comparison on a supported data path, separate from control and safety tasks.
Require explicit approval, stopped and supervised setup, matching image
readback and an exact verified restore of that image. Abort on any timing,
CAN, startup, telemetry or status regression. Verify restore by full
readback and normal startup before concluding the trial. No installable
package or restore has been created for this observer.

### Main 112.3 public observations and build

The separate `rml_gate_observation` function reads 45 decoded boolean
fields from six existing public reports. It never starts a query. It
always reports **unverified**, including if every visible gate is clear.
Missing, malformed or conflicting replies cannot produce clearance.
The existing wheel synchronizer and fix observer cannot exchange clock
or clearance flags with this decoder. Never join captures from different
times as one safety observation.

| Source checked against the exact model | Evidence available | Remaining gap |
|---|---|---|
| WheelController.GetSpeed, each selector | Left and right signed speeds | Neither reply contains source time, sequence or a simultaneous pair. A zero aggregate can conceal a pivot. |
| Imu.GetOrientation and WheelImuFuse.GetPose | 16-bit IMU time and 32-bit fusion time advanced over 264 consecutive pairs in 272 saved frames, including one IMU wrap | Separate clocks. The fused pose time is not an EPOS acquisition time. All 256 continuous three-frame windows were rejected by the ARM synchronizer for missing wheel source times. |
| LocalPosition.GetCoordinate and LocalPosition.IsReliable | Coordinates, accuracy and a separate reliability report | No fix timestamp. GNSS time, wheel pose time and file receipt do not establish local fix age. No verified monotonic fix sequence in the approved survey. |
| StopButton.IsActivated, SafetySupervisor.GetSafeGates, GetWheelGateStatus, GetBladeGateStatus and both Get…TwoSeparateActionsStatus reports | Software STOP, individual gate blocks, boundary denial, lift, tilt, collision, sensor failures and acknowledgement history | Separate sequential reports. No physical switch measurement or proof that the rear path and entire stopping envelope are clear. An inactive denial is insufficient. |

The three November 24 captures reproduced STOP, acknowledgement, wheel
and blade blocks before and after local PIN entry (mask 781). The later
successful start retained a blade block without the wheel block (513).
Every mask includes unverified. The public start schema and motion schema
are checked by digest. Saved replay checks the registered identity,
matching model metadata, method, selector and output layout. Wheel capture
files contain a recorder identity check and serial but no embedded schema
digest. Their provenance is weaker than the start reports.

From repository root with the project Python environment, ARM GCC
14.3.Rel1 and the existing emulator dependencies, run the following.
Omit `--saved` and `--archive ...` for the public synthetic cases.

~~~powershell
$bin = 'firmware-research/private/native-delivery-20261121/dependencies/arm-gnu-14.3/bin'
$python = 'app/server/.venv/Scripts/python.exe'
& $python -B firmware-research/onboard_logger/check_public_sources.py --toolchain $bin --saved
& $python -B firmware-research/onboard_logger/check_fix_watch.py --toolchain $bin --archive app/private/onboard/received.sqlite3
~~~

The isolated Cortex-M4 text digest was
`3e97ad320dc9924524b20baf338bd5a07455213159a3800eabd13d3ace4eab86`.
The harness requires balanced stack use, preserved registers and no writes
outside the stack. It deletes the temporary executable. There is no flash
operation to restore. The previous logger restore would remove the timing
correction and must not be used as the baseline for a future trial.

**Decision**. No further stationary Bluetooth poll or firmware installation
is justified by these results. Reopen when a supported source provides
per-wheel acquisition times and a fresh EPOS timestamp with verified clock
relationships. Validate those first on stationary hardware. Reject dropped
or repeated timestamps, unknown selectors, cross-boot samples, timing or
CAN regressions, and any change to control behavior. Rear clearance and
traction still require independent evidence before any movement trial.

The PC's existing fresh cloud notices now distinguish lift/orientation
from traction/obstruction reports. At 20%, 10% and 5% they distinguish
a return needing review, travel home, a blocked or unknown state, and
parking without charging confirmation. A phase change can trigger a new
notice within one battery band. Only a charging report suppresses the
low-reserve notice on a valid low reading. These are advisory thresholds,
not a range prediction. No fault acknowledgement, retry or motion is sent.

## What runs now

* The existing survey logger delivers aggregate speed, pose, slope and faults.
  It cannot show which wheel spun. A stalled PC inbox was reproduced at the
  old 256 MiB limit. After a verified local backup, the PC resumed accepting
  real files beyond that limit. The new bounds are 4 GiB of counted payloads,
  200,000 files or two million samples, whichever comes first. History is
  retained. Capacity is shown in the saved collector panel. SQLite file size
  also includes indexes and overhead.
* The PC map tools provide **Record wheel motion for 30 seconds**. This is a
  single read-only Bluetooth capture, at most 60 sequential samples. Check
  actual period and pair timing. The wheel counters remain in raw units.
  A missing reading, poor fix or long gap must never count as zero movement.
* The last wheel capture for this mower and map stays visible across routine
  sensor reads. The app recomputes the screen from saved observations without
  changing the recorded evidence. Speed thresholds are 150–1,500 mm/s on at
  least one side, or opposing wheels both at least 100 mm/s and balanced to
  within 20% of peak speed. Gaps, poor fixes and reversals break the window.
* Low progress requires four qualifying observations over at least three
  seconds with position spread at most 180 mm and heading spread at most
  12 degrees. A balanced pivot moving farther than 180 mm plus both endpoint
  accuracies with little yaw is marked for possible drift.
* A separate slow-turn screen integrates differential wheel speed during
  balanced pivots. It needs at least three samples and 45 degrees of expected
  yaw. It highlights measured heading travel plus a six-degree allowance
  below 70% of the model prediction. The assumed 400 mm track needs field
  calibration. Spin, contact, a poor heading estimate and wheel speed errors
  can look alike. None of these screens issues motion commands.
* In **Simulation → Downhill turns and escape maneuvers**, compare the same
  starting pose across five maneuvers. Vary the left and right tread loading
  separately. Check nose-down turns, retreat, rut growth and boundary holds.
  The model is local and uncalibrated. It has no motion or route authority.
* The PC app can reuse a verified owner PIN in one tab for operator settings
  and signed Wi-Fi delivery. Leave the field blank to reuse it. The tab
  forgets the PIN on reload, target/session change, failure or explicit
  removal. Leave the separate persistent-save option unchecked for memory
  only. The standalone installer and mower keypad remain independent.

## Remote checks and remaining blockers

Check the selected mower, charge, activity, error and latest command from
the live PC workspace before asking anyone to move it. If proximity is
needed and travel is allowed, use the normal maintenance-point command once.
Check actual arrival. Never repeat an uncertain movement request.

The initial request was accepted. Fault 62 cleared and the mower travelled
and reported parking. The PC captured 36 speed pairs with 35 usable for
position and timing. Median period was 810 ms. The first sample took about
2.5 seconds. Both wheels read zero, one raw counter varied by one count and
the qualified pose spread was about 2 mm and 0.5 degrees. A subsequent
start lost reliable positioning and reported fault 161, no charging station
signal. A direct read confirmed stationary wheels and no reliable fix.
The signal fault requires checking the station and recovering charge before
supervised motion. These observations do not establish a slip event.

A watch started from the app directory
with `python -m server.parked_wheel_study` only observes the existing request
for up to 12 hours from its submission. It needs an awake PC and running
service. It can request one read after a fresh, fault-free maintenance
parking report. See `app/private/runtime/parked-wheel-study.json` locally.
A claimed read is never resubmitted. This observer sends no movement,
authentication or update commands.

Next qualify repeated straight travel and normal turns under
supervision. Compare video or timed observations with pose, wheel changes,
tread condition and contact. Keep uncertain causes separate. Stop the
experiment for a physical fault, digging, or a risk of crossing a boundary.
Do not deliberately trap the mower. Preserve a firm-ground control.

The proposed 19-command profile in `firmware-research/wheel_logging_profile.py`
and paired decoder have only been exercised offline. Before switching, verify
both selectors and counter semantics on hardware, recording size and timing,
separate profile storage, delivery and exact rollback. Do not replace the
current survey profile in place. No field recovery maneuver is enabled.

At the observed sampling cadence a simulation sweep of 900 maneuvers
flagged 86 slow turns. All had modeled spin and 12 still cleared. In the
11.4-degree tall grass example, pivoting immediately reached the boundary
hold and reversing before the turn cleared. Fast holds can finish before
three samples arrive. This tests the detector on the simulation's assumptions,
including wheel speed following its setpoint. It does not measure field
sensitivity or demonstrate that reversing would have resolved the incident.

## Repeatable offline checks

From `app`, run `node --test tests/*.test.ts`, `npm run build` and
`python -m unittest server.test_wheel_study server.test_parked_wheel_study server.test_wheel_delivery server.test_collector_delivery server.test_collector_http`
using the app Python environment. The wheel suite uses Node's TypeScript
support to replay the simulator with sequential wheel reads. The optional compiled HTTP test needs
`RML_NATIVE_BUILD` pointing to the matching local HTTP build containing
`http_native.c` (revision 02). The later reconnect client has a different
status layout. Do not substitute it for this fixture.
