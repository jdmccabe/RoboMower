# Yard simulator

Open **Simulator** in the PC app, or go to [the local simulator](http://127.0.0.1:8321/#/simulation).
Choose the same work area, spacing, target speed and terrain policy for each comparison.
Run parallel stripes at different bearings and compare them with concentric contours.
Each planned trial starts at the saved charger. A complete trip reaches
the work area, cuts the planned passes, finishes remaining strips and
returns to the same charger. Green shows
cutting, purple shows transfers with the blade off, and orange shows the return.
**Recorded tracks** replays moving mowing segments across saved sessions for context.
**Play** runs from 1× through 3,600×. Scrub to a time, press **Finish** to see the
entire run, or select a row in the comparison table to switch trials. **Reload yard**
reads newer saved data and starts a fresh comparison. Results stay in memory.

## Charging station signal and error 161

Open **Simulator → Charging station signal · Error 161**. The default
example holds after the recorded charger interface interruption and
unexpected return to undocking preparation. A subsequent reliable fix
does not explain the dropped messages. The earlier stop lacks a reliable fix. Both examples use
summarized observations. The remaining trials supply synthetic evidence.
See [the fault investigation](440IQ_MANUAL_ACTION_AND_RECOVERY.md#charging-station-signal-during-maintenance-travel-december-28).

Compare waiting with one blade-off attempt to finish a maintenance trip.
Either the station recovers and the fault clears, or an independent
diagnosis must establish a docking-only fault. Only the simulator supplies
that diagnosis. A green LED, distance or good EPOS fix alone cannot do so.
Require virtual boundaries, clear interlocks, reserve energy, a clear route
and three consistent stationary fixes before travel and again at arrival.
Reject Home, mowing, uncertain causes, a second attempt and an unverified
arrival. No fault is confirmed on the real mower.

**Yard example** compares a shortcut with a bend around an exclusion.
The public fixture uses rounded dimensions and synthetic geometry. A
separate offline run used the owner's registered map, the first evening
fault fix and the previous parked fix as the destination estimate. The
straight segment passed 256 mm from a keep-out. The 592 mm model envelope
includes body radius, position uncertainty, rounding, reaction and braking.
A waypoint 600 mm left of the direct line at 70% of its length gave
763 mm minimum centreline clearance. The 9.394 m route took 49.293 s
including turns and 52.293 s including stationary checks. The observed
interface interruption rules out assuming docking-only loss on either route. The detour succeeded
only with simulated additional evidence.

The model uses a 6 m docking exclusion, up to 200 mm/s, 30°/s turns, a
50 s transit limit, 250 ms motion observations and a 5 Wh reserve. These
are experimental assumptions. Position checks model progress along the
route. Real braking, lateral slip, obstacles, slope, turn traction and the
ability to isolate this fault remain unverified. Run
`node --test tests/stationRecovery.test.ts tests/recoveryPreview.test.ts`
in `app` to check the policy and separation from real acknowledgement.

## Satellite loss and recovery

Open **Satellite loss and recovery** to compare a single retreat with waiting
up to 60 seconds. Select the interrupted task, the fault and the distance
travelled past the last trusted position. The shaded band shows the estimated
position error. Clearance includes the footprint, uncertainty and stopping
allowance. Energy uses an illustrative 50 Wh pack, 30 W in motion and 8 W
stationary. Compare elapsed times alongside energy because each trial ends
at its own outcome.

This is a synthetic straight lane with a known clear approach. Positive
distance leads toward the wall. The good side includes 10 cm of previously
traversed track beyond the last trustworthy fix. The known-shadow case
chooses the clear side before entry. The simulator assumes that route is
available. It does not learn a radio map or reconstruct the real excursion.

1. Integrate signed wheel speeds and clockwise inertial heading increments
   at 100 ms intervals. Grow error with time, turning, slip and disagreement.
   Stop on a missing reading, a gap over 250 ms or inconsistent sensors.
2. Stop with blades off and check for signal recovery for 1.5 seconds.
   If unsuccessful, check the entire retreat and verification interval
   before reversing once. Keep checking during travel. Reject an expired
   track, uncertain rear path, insufficient reserve or active interlock.
3. Require three fresh, mutually consistent fixes while stopped in the same
   coordinate frame. Each must agree with the estimated position and heading.
   Compare each with an independent range of travel along this straight
   lane. Project signed ground speed with ±6 mm/s error, initial heading
   uncertainty and 1 degree/s of inertial drift. In the 40 cm trial three
   fixes shifted by 17 cm fit the wheel estimate but fail this extra check.
   A smaller shared bias may still fit both estimates.
4. Mow and Maintenance end at handoff. Home checks the swept lane for
   each half-second leg and requires another consistent fix at its end.
   Fix error limits are 50 mm and 3 degrees throughout. Recheck interlocks,
   path clearance and energy every 100 ms during retreat and return.
   Budget for the retreat, remaining distance at half nominal speed,
   two minutes of docking at 30 W and an 8% reserve. Arrival requires
   separate simulated charging confirmation.

For a 40 cm loss, the clear trial reverses 50 cm, confirms position at
7.5 seconds and confirms charging at 17 seconds. Waiting stays unresolved
at 60 seconds. In the 10–100 cm sweep at 2 cm intervals, the clear trial
succeeds through 52 cm and holds before retreat from 54 cm onward.
These thresholds depend on the fixture. **Do not use them as field limits.**

The 32 Home scenarios at 46 depths give 1,472 trials. Charging is expected
in 136 cases (46 each for brief loss and known shadow, 22 each for clear
and light slip). At 40 cm depth a second outage, conflicting fix or 120 mm
reported uncertainty ends travel 40 cm into the return leg. STOP, a new
obstacle or a drop to 9% battery ends it at 28 cm. The model retains
distance already travelled and makes no second attempt. A reserve hold
does not guarantee that the mower will reach its dock.

Try **Undetected common wheel spin**. A faulty ground reference that follows
both spinning wheels can let the estimate drift outside its own bound.
The virtual receiver still sees the stationary mower in the shadow and
the trial ends without resuming. An inertial turn reading alone cannot
detect this failure. Repeated, similarly biased satellite fixes can also
agree with one another. Field use needs independent validation of ground
motion, sensor timing, reception quality, braking and rear clearance.

Run `node --test tests/deadReckoningReplay.test.ts tests/satelliteRecovery.test.ts`
from `app`. No live mower connection is used.

## Automatic detours and turn sites

Use an optimized route with **Traction control** and **Automatic detours**
enabled. Compare the same area, grip and pattern with just the detour
box cleared. The browser enables detours by default. API callers opt in
with `detours: true`. Recorded tracks and ideal-grip comparisons stay unchanged.

The [PC planner](../app/server/detours.py) checks the current grip budget
before ordering passes. It tests the minimum drive speed uphill and the
minimum pivot speed across the slope. This is deliberately conservative
because the same pass may run in either direction.

- **Pink** marks tiles excluded from travel at this grip. The planner clips
  strokes, follows the accessible rim and reconnects them through the
  remaining navigation surface. A transfer detour counts when a previously
  clear straight link now needs a bypass. The registered dock rail stays fixed.
- **Teal** marks ground where the mower can drive but cannot count on making
  a turn. The planner tries straight passes spaced 200 mm apart with both
  ends on ground suitable for turning. A confined tile may lack such a pass.
- **Blue circles** show alternative turns at transfer endpoints. The search
  considers short forward and backing extensions on known terrain at least
  2° gentler and below 10°. It checks the adjacent turn, added distance and
  clearance. A short blade-off reverse transfer can also eliminate two
  near reversals. The ARM controller rejects backing while cutting or on
  the station rail and caps backing speed at 150 mm/s. The PC bounds each
  backing maneuver at 1.5 m and uses travel direction for uphill demand.
- **Berry** outlines the actual grass left after a return. These polygons
  are simplified for display only. Coverage still uses the original work
  area, exclusions and every executed blade-on swath. A return with
  deferred grass is incomplete. Costs can rise when slopes split passes.

Select **Slick** to stress the planner. To simulate later improvement, check
**Finish remaining grass on a second, damp trip** (`finish_on_damp: true`).
Only a completed station return with missed grass triggers that second trip.
The simulator carries forward the first cut and tile ages and plans against
the original target. Each trip has its own playback row. The combined time
excludes waiting and charging. Saving the second trip includes the first
and the played portion of the second. Just running the comparison leaves
saved progress unchanged. Without this option grip stays constant. Resuming
a saved cut with no new reachable grass reports the remainder without
replaying the same rim.

## Traction and slip

Choose **Ground grip** and run a fresh optimized trial. Switch **Traction
control** off and repeat with the same pattern and settings to compare.
The PC screen starts with Damp and control on. Ideal preserves the earlier
no-slip experiment and remains the default for callers that omit the field.
Recorded tracks always replay the original observations.

- **Traction** marks reduced commands in amber and simulated slip in red.
  Select a marker to jump there. The layer summarizes the whole executed
  trip with one example per tile and phase, preferring the largest loss.
  The ring shows the blocking segment. **Show stop** goes to the position
  reached. A hold can be upstream of the ring.
- A spin or hold ends the trip with the blade off. Only completed movements
  earn distance or coverage. Save the reached cut to continue from the charger
  under different conditions. Detours are computed before motion. A hold
  on the resulting route ends that trial without a retry.
- The table compares achieved motion. Potential stalls are separate counts
  over the complete proposed plan at unrestricted rates. They describe
  locations to investigate, not an observed number of real incidents.
  Slip delay excludes intentional slowing. Peak loss covers moving phases.

The [ground model](../app/server/traction.py) uses measured one-metre slopes
at each pivot and in each traversed grid segment. A missing downhill bearing
uses the least favorable direction. Missing slopes use an adjustable 8°
assumption by default and retain their unknown status. Provisional terrain
requires opt-in. The survey lacks independent wheel speeds and labeled
traction failures, so these are stress scenarios. Their force ratios,
slip curve and thresholds need field calibration.

| Assumed surface | Grip relative to normal load |
|---|---:|
| Firm | 0.60 |
| Damp | 0.46 |
| Slick | 0.30 |

Drive demand combines the grade vector with rolling resistance and a
speed-squared load. A pivot uses the worst cross-slope heading swept,
the turn angle and the square of yaw rate. Loss grows quadratically above
86% utilization. Below 1% progress the model treats the motion as stalled.
Otherwise the endpoint stays fixed and the clock advances by the time
needed to cover the segment or finish the rotation at reduced ground speed.

The portable ARM rate limiter targets 84% utilization. When necessary
it tries a crawl of 50 mm/s or a pivot at 12°/s. If either exceeds 98%
utilization, the PC stops at a preceding leg boundary at least 600 mm
upstream along the route, or at the start if closer. This avoids counting
near-total wheel spin as useful forward motion. The PC supplies terrain
loads, integrates motion and implements lookahead. The ARM controller
selects rates independently for the two phases.

## Optimize and continue after map edits

**Optimized · fresh trial** uses the new route policy. **Original route**
keeps the previous algorithm available for direct comparisons. Leave the
area, pattern, spacing, bearing, target speed and terrain policy unchanged
when comparing them. The table includes sharp pivots on grades of at least
10° and pivots with no terrain evidence. This is a comparison threshold,
not a physical operating limit. With provisional terrain off, only measured
tiles count as known. Classification uses the pivot position itself.

1. Pause playback or scrub to an interruption. Choose **Save progress here**.
   This explicitly saves the simulated cut through that instant. Comparing
   hypothetical results without saving leaves the active history alone.
2. Switch work areas, reload a revised installation or use **Place test
   keep-out** and click the map. The test square is 2 m on each side and
   exists only on the simulator page. Removing it restores the saved map.
3. **Continue saved cut** plans a new trip from the charger. It subtracts
   the saved cutter swaths from the revised reachable surface. Blade-off
   transit and future portions of the previous plan get no credit. Saving
   a continuation extends the same cut. Once coverage is complete no new
   trip is generated. An edited edge can still require some overlap.
4. **New cycle · oldest first** keeps the age history but deliberately
   cuts the entire reachable area again. Saving a new cycle or a fresh
   comparison replaces the active cut. The simulator retains age evidence
   by location even when a patch is temporarily excluded.

The PC keeps the simulated centerlines and virtual last-cut times in
`app/private/simulation`, keyed by the registered coordinate frame. A
different origin cannot inherit credit. This is independent of real visits.
There is no assumption that passing through a tile proves it was cut. The
one-metre last-cut index orders passes. The actual swept disks determine
coverage. The oldest tile along each pass sets its priority. Never-cut passes
come first, then the oldest dated passes, then the remaining passes grouped
in four-hour bands to limit backtracking. Within each band nearby passes
are grouped spatially and ranked by the embedded controller. The simulator
does not move a physical mower, save EPOS edits or resume from a live pose.

## Scope

The PC executes Cortex-M4 machine code compiled from the project's portable
[logger](../firmware-research/onboard_logger/logger.c), the shared
[route policy](../firmware-research/routing/route.h) and the experimental
[pattern controller](../firmware-research/simulation/pattern.c). It does not
boot the production mower image or run Husqvarna's navigation algorithm.
The recorded track is evidence of past movement. The two planned patterns
are candidate strategies. Neither is installed on the mower.

The simulator has its own page and local endpoints. It only needs saved data
and works offline with one registered installation. It never uses the mower
command queue, credentials, phone connection, Bluetooth, updater or live inbox
write path. Synthetic samples remain outside real observations. The API accepts
geometry and settings, never an executable, file name or device command.

## One continuous route

The saved tower and docking entry must match a two-point installation
connection to within 1 mm. The route uses that line to leave and return,
always with the blade off. If the station itself is inside a stay-out zone,
the simulator reports the length of that crossing in the results. This
exception applies only to the continuous overlap at the tower. A second
zone obstructing the line, ambiguous overlap or missing entry fails the run.
A strictly zero-crossing route is impossible from inside an exclusion.

Transfers use the connected part of the union of mapped work areas minus
all stay-outs. Saved transport lines never override exclusions. The PC finds
a corridor through adjacent triangles, then checks shortcuts against the
inset surface. It does not run a straight line through a barrier or
teleport between passes. An area with no route from the entry fails.
A disconnected island in an otherwise reachable work area is reported separately.

The PC uses TypeScript to fit stripe or contour geometry, and Shapely to
clip and connect the passes, find gaps and audit the executed route. A
perimeter pass and 200 mm finishing grid target gaps left by the first pattern.
The optimized compiler avoids duplicate outer contours and fits a single
short cutting stroke to narrow gaps before using the grid on larger ones.
A large pass spacing can therefore produce many short finishing strokes.
The result measures the entire strategy, including those strokes.

### Shared firmware code

The same freestanding C11 sources can be linked into an embedded build.
They have no operating system, peripheral, heap or simulator dependency.
The simulator executes the compiled ARM routines, including the pass
ordering routine, rather than using a second implementation of those rules.

- `rm_rank` ranks alternative directions using a bounded integer score for
  distance and the two transition pivots. Steep pivot costs are higher than
  unknown costs, which exceed level costs. Age rank takes precedence over
  travel cost. The PC checks the permutation and age order, routes the
  actual transfers around obstacles and checks the result. The score is
  a local heuristic, not a global shortest-path guarantee.
- `rm_order` (original route) receives an origin and up to 128 clipped pass descriptors at
  a time. It selects the nearest endpoint and direction, carrying the cursor
  across batches. The high bit of the returned index means reverse the pass.
- `rm_advance` takes a zero-initialized cursor for a new mission, then the
  same cursor across all batches. It consumes one bounded leg with coordinates,
  speed and sensor inputs, verifies phase and continuity, and computes
  steering change, travel time, speed and cutting state. A rejected leg
  invalidates the mission. `rm_at_home` requires the return phase and an
  exact match to the starting coordinates.
- An embedded implementation would need the PC-prepared paths, a sensor
  adapter and closed-loop tracking under the existing mower safety controls.
  The geometric planner is PC-side. The shared library does not authorize
  physical motion. There is no firmware upload or hardware acceptance here.

### Measurements

- Reachable grass is fixed before generating passes. The model insets the
  selected area minus exclusions by 400 mm, keeps connected center regions
  and expands them by a centered 120 mm cutter radius. The 395 mm minimum
  clearance gives a small rounding and finishing allowance. The final
  checks include every rounded segment after terrain grid splitting.
- Missed area is reachable grass minus the union of blade-on swaths.
  The app separately reports remaining grass outside the modeled reach,
  including disconnected islands. Stay-outs count toward neither.
  Repeat cut integrates the 240 mm swath over cutting distance, adds a disk
  at each blade-on start and subtracts unique swept area. Each extra pass
  counts again. These are geometric estimates with polygonal disk approximations.
- Elapsed time includes travel, pivots and docking. Pivot count includes
  individual heading changes of at least 30°. Total turning includes smaller
  changes, including those around curves. These are different quantities.
  Visit age retains the separate mower-position definition, even in transit.

## Inputs and timing

- The yard snapshot uses the saved EPOS work areas and exclusions, checked
  installation frame, and the same terrain processing as the app. The terrain
  reader has a 200,000-record window. Unregistered or mismatched maps fail closed.
  An unknown slope stays unknown. Under the default policy only steady readings
  affect speed. Enable provisional terrain to include labelled estimates.
- Recording replay splits on boot, epoch, cycle gap, rejected fix, fault,
  non-moving state, impossible jump and area or exclusion crossings.
  Pauses, gaps and travel between runs do not add time. Multiple sessions
  can be present. The default cruise speed uses the median of moving mowing
  records, or 300 mm/s without those records.
- The existing TypeScript geometry planners handle work areas, holes, inset
  rings and fitted stripe turns. Stripes
  use 395 mm clearance and a 250 mm turn radius. Contour inset starts at
  400 mm. Spacing and speed are adjustable. Unfitted spans are reported.
- The host divides paths at one-metre grid lines, projects downhill bearings
  onto the mower axes and supplies position, heading, slope, roll, pitch and
  target speed. Missing direction uses magnitude only. The ARM controller
  sets speed for each leg, advances a virtual clock and logs each endpoint.
  Nominal pivots run at 60°/s, including small changes between chords.
  The traction pass retimes or truncates the checked ARM trace before
  playback and coverage accounting. The model follows a fixed centerline
  and excludes lateral drift, rut formation, dynamic avoidance, battery
  limits and recharge time.
- The existing PC record parser checks every 96-byte logger record, including
  sequence and CRC validation by the simulation adapter and parser. Playback
  interpolates position and heading on this timeline. Virtual visit colors use
  the app's age scale, sampling every 2.5 seconds and at run endpoints.
  Distances across terrain categories, total heading change and motion times
  are comparison aids. They do not certify cutting, safety or route feasibility.

## Rebuild and test locally

With the PC app dependencies, Arm GNU Toolchain on PATH and Python Unicorn
2.1.4 in the app environment or the existing offline tool directory, run
from the repository root in PowerShell.

```powershell
.\app\server\.venv\Scripts\python.exe -m pip install -r app\server\requirements.txt
python firmware-research/simulation/build.py
Set-Location app
.\server\.venv\Scripts\python.exe -m unittest server.test_simulation server.test_continuous_route server.test_route_optimizer server.test_traction server.test_detours
npm.cmd test
npm.cmd run build
.\start.ps1 -NoOpen
node scripts/run-browser-check.mjs scripts/simulation-browser-smoke.js
```

For the full saved-yard check on a PC with recorded tracks in each area,
run `node scripts/verify-saved-routes.mjs --compare` from the app directory with the
updated service on port 8321. This uses ideal grip and checks both patterns in each area at
the defaults against the original planner and plays recorded tracks. It
requires full reachable coverage and improvements in pivot count, summed
steering, repeated cutting, distance, transfers and elapsed time per pair.
Steep pivots must fall or remain zero and unknown pivots must not increase.
This is a regression gate for the reference yard, not a guarantee for all maps. It blocks requests outside the local
static app and the two simulation endpoints. Compare the printed trace
digests only when geometry, terrain data and settings are unchanged.

Run `node scripts/verify-saved-routes.mjs --traction` for the reference
yard traction gate with detours disabled. The damp trials use the same optimized routes in
pairs. At least one uncontrolled run must stall on a measured steep pivot.
Every controlled run must return with zero missed reachable area and
less than 75% peak moving loss. A separate slick trial must hold before
the difficult grade and report missed grass. Both modes check trace continuity,
playback and visits. The traction gate also exercises marker navigation.

Run `node scripts/verify-saved-routes.mjs --detours` to compare damp
trips with and without detours and exercise slick trips with an explicit
damp follow-up. Both patterns must return continuously, with no grip
halts or near-stalls. Damp comparisons require zero missed grass, unchanged
cut distance, no additional sharp, steep or unknown turns, at most 1%
extra blade-off distance per trip and fewer steep turns overall. The
reference slick trips must leave less than 2% after the first return
and zero after the optional follow-up. A second trip must cut less than
3% of the original cutting distance. The browser checks the return,
signed backing speeds, deferred overlay and separate trip playback.

Restart an already running PC service after changing Python endpoints.
The build creates only a private emulator artifact. After editing the controller
or logger, rebuild before the next trial. Each trial runs in a new isolated
Python process with an instruction budget, a wall-time limit and a bounded
input. The worker rejects a build from different source files. ARM-dependent
tests skip when the local artifact has not been built.
