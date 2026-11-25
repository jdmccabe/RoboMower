# Reported-fault GPS map and message archive

Open **Terrain & incidents** in the connected app. It uses the saved EPOS map
and archived manufacturer messages. Opening the screen reads local caches;
**Refresh mower messages** explicitly makes one cloud message read. The account
recorder remains under its existing separate control.

The map provides 5 m report-density cells, optional individual reported GPS,
category filters, inclusive mower-clock dates, inspection and fit-to-reports.
Unknown/conflicting locations stay in the report list. Reports outside the
export bounds are counted and can be included with Fit map & fault reports.
Counts are reports, not risk per visit, measured obstacle footprints or routing
instructions. Collision-sensor failures are excluded from collision counts.

| Category | Inspected Main 112.3 message codes |
| --- | --- |
| Trapped | 9 |
| Stuck in charging station | 16 |
| Chassis collision | 148 |
| Position-fix problem, duration unknown | 93, 111 |

Labels come from the committed
[manual-action catalogue](verification/manual-action-catalogue-2026-11-01.json).
These reports do not cover every radar avoidance or physical impact. Satellite
faults supply no measured duration; this is not the planned ten-minute outage
layer. Tilt, heading, blade-footprint coverage and exposure rates need separately
qualified telemetry.

Geographic points are projected only after the saved registration matches the
selected mower, serial, Main 112.3 frame and exact map hash, with geographic
verification accepted. A different map requires registration again. Reported
GPS has no accuracy bound or per-fix timestamp, so density can reflect position
error. The page does not replace those coordinates with an apparent precise fix.

The optional [report-based detour](440IQ_NATIVE_TELEMETRY.md#trapped-and-collision-reports)
uses current registered on-map trapped and chassis collision cells selected
by these filters. The 5 m cells represent reports with unknown location
accuracy. The comparison leaves dispatch and field acceptance separate.

Downloaded messages are archived in SQLite before replacement of the recent
message cache. Existing cached messages are indexed on the first local read.
Identity is the pair of code and raw mower-clock value, so repeated reads do not
multiply counts. Two differing valid GPS pairs for that identity make its
location ambiguous; the report is retained without plotting either point.
Different physical events with identical code/time cannot be distinguished.
Raw clocks remain unchanged; see [clock rules](440IQ_APP_CLOCKS.md).

The map uses the latest 2,000 archived messages; its filters apply to that
bounded set. A truncated archive is labeled. **Export saved messages** streams
the complete private archive as JSON Lines, including reported coordinates and
PC first/last-seen times. These are not redacted diagnostics. Reference backups
include `archived-messages.json` with the existing manifest hashes. A 32 MiB
archive limit stops the reference backup and directs the user to the streaming
export; no records are deleted. History cleanup leaves this separate archive
intact, as it leaves message caches and private captures intact.

Automated checks cover cache rotation/restarts, deduplication, invalid and
conflicting coordinates, source/mower/map isolation, projection, export bounds,
date/category filtering and browser layout. The detour checks include stale
registration, filter changes and mixed search and report cells. Owner archive
checks and source hashes are recorded in the verification records.
