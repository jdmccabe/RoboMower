# Yard simulator

Open **Simulator** in the PC app, or go to [the local simulator](http://127.0.0.1:8321/#/simulation).
Choose the same work area, spacing, target speed and terrain policy for each comparison.
Run parallel stripes at different bearings and compare them with concentric contours.
Each planned trial starts at the saved charger, drives to the selected work area,
cuts, finishes remaining strips and returns to the same charger. Green shows
cutting, purple shows transfers with the blade off, and orange shows the return.
**Recorded tracks** replays moving mowing segments across saved sessions for context.
**Play** runs from 1× through 3,600×. Scrub to a time, press **Finish** to see the
entire run, or select a row in the comparison table to switch trials. **Reload yard**
reads newer saved data and starts a fresh comparison. Results stay in memory.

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
  Rotations are charged at 60°/s, including small changes between chords.
  Slope derating is experimental. The model follows the path exactly.
  The model excludes slip, dynamic avoidance, battery limits and recharge time.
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
.\server\.venv\Scripts\python.exe -m unittest server.test_simulation server.test_continuous_route server.test_route_optimizer
npm.cmd test
npm.cmd run build
.\start.ps1 -NoOpen
node scripts/run-browser-check.mjs scripts/simulation-browser-smoke.js
```

For the full saved-yard check on a PC with recorded tracks in each area,
run `node scripts/verify-saved-routes.mjs --compare` from the app directory with the
updated service on port 8321. This checks both patterns in each area at
the defaults against the original planner and plays recorded tracks. It
requires full reachable coverage and improvements in pivot count, summed
steering, repeated cutting, distance, transfers and elapsed time per pair.
Steep pivots must fall or remain zero and unknown pivots must not increase.
This is a regression gate for the reference yard, not a guarantee for all maps. It blocks requests outside the local
static app and the two simulation endpoints. Compare the printed trace
digests only when geometry, terrain data and settings are unchanged.

Restart an already running PC service after changing Python endpoints.
The build creates only a private emulator artifact. After editing the controller
or logger, rebuild before the next trial. Each trial runs in a new isolated
Python process with an instruction budget, a wall-time limit and a bounded
input. The worker rejects a build from different source files. ARM-dependent
tests skip when the local artifact has not been built.
