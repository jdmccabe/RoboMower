# Wheel traction study

The next field check is to measure the timing and sign of each wheel against
independent position and heading. Confirm that a real pivot produces heading
change before using any result to change a route. The suspected tall grass
incident remains unlabelled. Neither its cause nor a successful reverse was
observed.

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
* A candidate needs at least four qualifying observations over three seconds,
  wheel speed magnitude of 150–1,500 mm/s on at least one side, position
  spread at most 180 mm and heading spread at most 12 degrees. This misses
  some sliding turns. It flags low progress for review and cannot distinguish
  contact, bogging and tread slip on its own.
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

The initial request was accepted, then fault 62 appeared with zero speed
near the dock. Battery temperature must return to range. Avoid assuming
which temperature limit was reached. A watch started from the app directory
with `python -m server.parked_wheel_study` only observes the existing request
for up to 12 hours from its submission. It needs an awake PC and running
service. It can request one read after a fresh, fault-free maintenance
parking report. See `app/private/runtime/parked-wheel-study.json` locally.
A claimed read is never resubmitted. This observer sends no movement,
authentication or update commands.

Next qualify a stationary baseline, straight travel and normal turns under
supervision. Compare video or timed observations with pose, wheel changes,
tread condition and contact. Keep uncertain causes separate. Stop the
experiment for a physical fault, digging, or a risk of crossing a boundary.
Do not deliberately trap the mower. Preserve a firm-ground control.

The proposed 19-command profile in `firmware-research/wheel_logging_profile.py`
and paired decoder have only been exercised offline. Before switching, verify
both selectors and counter semantics on hardware, recording size and timing,
separate profile storage, delivery and exact rollback. Do not replace the
current survey profile in place. No field recovery maneuver is enabled.

## Repeatable offline checks

From `app`, run `node --test tests/*.test.ts`, `npm run build` and
`python -m unittest server.test_wheel_study server.test_parked_wheel_study server.test_wheel_delivery server.test_collector_delivery server.test_collector_http`
using the app Python environment. The optional compiled HTTP test needs
`RML_NATIVE_BUILD` pointing to the matching local HTTP build containing
`http_native.c` (revision 02). The later reconnect client has a different
status layout. Do not substitute it for this fixture.
