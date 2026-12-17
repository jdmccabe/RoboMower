# Coverage: time since the mower last visited each tile

The Coverage overlay colors **whole 1 m tiles** by the latest mower visit.
It does not display blade-on events, cutter discs, cut strips, or measured
blade footprints. This follows the owner's December 16 clarification: use
where the mower has been as the coverage proxy, regardless of blade state.

The visible scale distinguishes under one hour, 1-6 hours, 6-24 hours, 1-3 days,
3-7 days and seven days or more. Gray means no dated visit. Hover or tap anywhere
in a tile for elapsed time and the most recent visit date. All mowable ground
is shown; work-area boundaries and stay-out zones clip the display exactly.

## Shared terrain grid

Visit and incline tiles share the same one-metre grid and origin. The newest
dated position or crossing wins in each tile. This is a coarser display of the
same stored positions and can hide small missed strips.

Tilt needs a healthy sensor, a reliable position, the correct installation,
a valid operating state and sufficient motion evidence. Acceleration and
turns can bias the reading. The normal layer also shows dashed provisional
tiles when steady evidence is unavailable. A conflicting group can supply a
majority estimate only when at least three observations and at least two
thirds of the group lie within one degree of the median. Short steady tracks
can supply estimates between agreeing observations without crossing an
area boundary or exclusion. The confidence view retains the original gaps
and conflicts. These extras never count as steady measurements.

## Position history

Reliable, ready and trusted native positions with reported horizontal accuracy
at most 250 mm count in any operating mode. Blade state, RPM, heading, fault
state and mowing activity do not filter visits. The original position is used,
without adding the cutter offset. A position colors its entire tile.

Consecutive cycles in the same boot/recording/clock segment can fill every tile
crossed by a short interpolated position track. Missing cycles, invalid fixes,
intervals over six seconds, non-monotonic dates and implausible position jumps
break tracks. The newest visit wins even when older files arrive later.
Interpolation is an estimate of travel between samples, not proof of cutting.

## Dates and automatic updates

The existing image-verified Wi-Fi receiver saves source-clock references in
`app/private/onboard/received.sqlite3`. Source `st` is translated using those
references; upload time is never substituted for visit time. Older recording
segments without a reference remain undated and preserved in the archive.
Within one boot/recording segment, native elapsed milliseconds carry dates
back to earlier positions even if the adjustable source wall clock changed.
Counter resets split this mapping; it never crosses an unreferenced reset.
Disagreement over five seconds between wall-clock and elapsed-time steps also
splits it, so a possible suspended counter is not used to backdate old data.
Conflicting clock references split the usable timing windows. Established
windows remain dated; an isolated later conflict and its transition gap stay
undated instead of blanking the entire recording.

The map refreshes saved position history every 30 seconds while visible and
updates age colors/elapsed labels every minute. Same-frame area edits reclip
history; a changed coordinate frame still blocks placement. No measured cutter
calibration, Bluetooth visit, PIN entry, or firmware installation is needed.
The old cutter-footprint engine remains available for separate research and
planning; this overlay never falls back to its data.

## Verification

Offline tests verify whole tiles and crossed cells, blade-off/fault visits,
missing heading/other sensor fields, delayed older data, unknown clocks,
negative/reverse coordinates, broken tracks, exclusions and registration.
The browser fixture supplies conflicting old blade/footprint data and checks
that only full visit tiles are rendered. It verifies automatic updates,
different hourly age colors, elapsed/date lookup and phone-width interaction.
Live checks use the owner's saved logs and read-only app display. Private maps,
positions, screenshots and clock references remain excluded from Git.
