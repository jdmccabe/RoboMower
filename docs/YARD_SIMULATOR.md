# Yard simulator

Open **Simulator** in the PC app, or go to [the local simulator](http://127.0.0.1:8321/#/simulation).
Choose the same work area, spacing, target speed and terrain policy for each comparison.
Run parallel stripes at different bearings and compare them with concentric contours.
**Recorded tracks** replays moving mowing segments across saved sessions for context.
**Play** runs from 1× through 3,600×. Scrub to a time, press **Finish** to see the
entire run, or select a row in the comparison table to switch trials. **Reload yard**
reads newer saved data and starts a fresh comparison. Results stay in memory.

## Scope

The PC executes Cortex-M4 machine code compiled from the project's portable
[logger](../firmware-research/onboard_logger/logger.c) and the experimental
[pattern controller](../firmware-research/simulation/pattern.c). It does not
boot the production mower image or run Husqvarna's navigation algorithm.
The recorded track is evidence of past movement. The two planned patterns
are candidate strategies. Neither is installed on the mower.

The simulator has its own page and local endpoints. It only needs saved data
and works offline with one registered installation. It never uses the mower
command queue, credentials, phone connection, Bluetooth, updater or live inbox
write path. Synthetic samples remain outside real observations. The API accepts
geometry and settings, never an executable, file name or device command.

## How it works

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
  rings and fitted stripe turns. Each closed contour is independent. Stripes
  use 395 mm clearance and a 250 mm turn radius. Contour inset starts at
  400 mm. Spacing and speed are adjustable. Unfitted spans are reported.
- The host divides paths at one-metre grid lines, projects downhill bearings
  onto the mower axes and supplies position, heading, slope, roll, pitch and
  target speed. Missing direction uses magnitude only. The ARM controller
  sets speed for each leg, advances a virtual clock and logs each endpoint.
  Rotations are charged at 60°/s, including small changes between chords.
  Slope derating is experimental. The model follows the path exactly.
  No slip, dynamic avoidance, charging or transfer time is simulated.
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
python firmware-research/simulation/build.py
Set-Location app
.\server\.venv\Scripts\python.exe -m unittest server.test_simulation
npm.cmd test
npm.cmd run build
.\start.ps1 -NoOpen
```

Restart an already running PC service after changing Python endpoints.
The build creates only a private emulator artifact. After editing the controller
or logger, rebuild before the next trial. Each trial runs in a new isolated
Python process with an instruction budget, a wall-time limit and a bounded
input. The worker rejects a build from different source files. ARM-dependent
tests skip when the local artifact has not been built.
