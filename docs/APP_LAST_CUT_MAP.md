# Automatic last-cut map

The PC app derives estimated cutting strips from saved native Wi-Fi logs. Enable
**Cutting coverage** on the map. Color shows age; point at or tap the map for the
last-cut date at that location. Gray ground has no dated cutting evidence.
The open layer refreshes every 30 seconds and
its age colors refresh every minute. No nearby Bluetooth session, PIN, or new
firmware installation is required for this PC feature.

## Evidence and limits

- The known 440 iQ uses its specified 240 mm cutting width. The receiver reads
  the cutting-disc offset using the existing public Dimensions.GetCoordinate
  getter, rather than placing the blade at the GNSS reference point.
- Only complete samples with matching origin, reliable/trusted/ready position,
  mowing state/activity, no active fault, running blade feedback and measured
  blade speed at least 1000 rpm qualify. Position accuracy must be at most
  100 mm and heading accuracy at most one degree.
- Consecutive cycles can form a strip when their interval is 1–6 seconds,
  distance 50–2000 mm, speeds agree with the displacement, heading change is
  at most 12 degrees and both headings agree with travel direction within
  12 degrees. A gentle-bend sagitta allowance narrows the estimated strip.
  Stops, missing cycles, sharp turns, poor fixes and suspected sideways slip
  break the connection. Unconnected qualifying samples contribute only their
  estimated cutting-disc footprint.
- Each 25 cm display tile retains separate 5 cm squares. Only squares wholly
  within a modeled strip and current mowable geometry are filled. Boundary
  contacts and narrow stay-out slivers are excluded. The newest cut wins,
  including after delayed uploads. Gray ground is unknown, not necessarily
  uncut. The resolution does not imply 5 cm physical accuracy.
- These are **estimates**. Intermediate trajectories and grass removal are not
  directly measured. They are separate from the existing measured-reference
  footprint layer and do not grant routing or firmware control authority.

## Source time, persistence and outages

Native `st` is not assumed to be Unix UTC. After durable file import and ACK,
the already image-verified Wi-Fi session reads public Clock.GetLocalTime and
Dimensions.GetCoordinate(CUTTING_DISC). The RPC allowlist adds only these exact
getters; clock setters, other selectors and authentication changes remain
blocked. No time setting or encryption changes are made.

The PC records a bounded UTC observation around the source-clock read. A recent
tail (at most five minutes behind that read) binds the reference to the exact
device, boot, recording segment and file/cycle. References and cutter offsets
are stored in the existing private SQLite inbox. A failed optional read leaves
already acknowledged logs intact, disables further probes until service restart
and reports clock unavailability.

The map splits source-clock discontinuities, interpolates small observed drift,
and rejects inconsistent references. Its time uncertainty includes integer-second
quantization, observation duration and a 1000 ppm extrapolation allowance.
Displayed dates follow the app timezone preference. They are acquisition-time
estimates, never substituted upload times.

Delayed files from an anchored continuous segment keep their original dates.
Older boots/segments without a clock reference remain undated. That history is
preserved for future investigation; no timestamps are invented. All anchored
segments are read without the terrain preview's 200,000-row limit. Same-frame
area edits reclip saved evidence; changed frame/anchors block placement.

Back up `app/private/onboard/received.sqlite3` with the existing private backup
procedure. It contains original logs, decoded samples and clock references;
the map is reconstructed from these after PC restart. Private maps and receiver
profiles remain private. No private logs or screenshots belong in Git.

## Verification

Offline checks cover dated strips, cutter offset rotation, delayed older data,
missing clock references, clock jumps/drift, geometry clipping, lift faults,
bad fixes, blade-off samples, sharp turns and sideways displacement. Receiver
tests verify persisted/deduplicated identity-bound references and successful
durable log delivery even if the optional clock getter fails.

The isolated `scripts/map-refresh-browser-smoke.js` test uses synthetic API
replies to verify automatic position/strip updates, age coloring, date lookup
and incident overlays. It sends no mower commands. Real saved-log/API and
read-only owner-page checks verified dated tiles, date lookup, retained
references across a PC restart and continuing Wi-Fi arrivals. Physical strip
edges and per-square grass removal have not been independently measured.
