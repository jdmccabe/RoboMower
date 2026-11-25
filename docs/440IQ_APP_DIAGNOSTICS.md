# Diagnostic capture, redacted export and browser replay

November 3, 2026. **History & diagnostics** now has **Diagnostic export & replay**.
**Recovery** also offers the same capture button, so a failed state can be saved
before a reset or acknowledgement. See
[verification](verification/app-diagnostics-2026-11-03.json).

## Capture a report

**Capture current cloud report** reads cloud status once, records that
observation in SQLite, then attempts one message-history read. It does not clear
a fault, enable ongoing recording, send a Start/reset or use Bluetooth. A failed
message read retains the snapshot and previous message cache, with an explicit
partial result. The selected source/mower is checked before capture.

The private timestamped report is saved under ignored `app/private/diagnostics/`
and includes the normalized snapshot and cached messages. This full private
report can contain precise owner data, like the existing observation database.
Its bound is 8 MiB. The app returns success only after the report saves; if the
file write fails, it explains that the observation itself was already recorded.
Native closed logs, start gates and hardware inputs are not captured by this
cloud-only route. A cloud receipt is not proof of a new physical sensor fix.

## Redacted download

**Download redacted diagnostics** uses the selected workspace's existing cache;
it makes no mower/cloud request. The exporter copies only declared fields. It
does not attempt to scrub arbitrary free text after copying it.

Included: observed UTC times, unconverted vendor status/message clock values,
reported states, fault codes/confirmability, battery, anonymous area aliases and
progress, bounded event fields, app command kind/outcome/HTTP status, and message
code/severity/time. Mower/area identifiers become per-bundle aliases. Known model
family may be included as a constant; unexpected enum strings become UNKNOWN.

Excluded: credentials, serial/Bluetooth/cloud IDs, mower/area names, all
coordinates and map geometry, command parameters/free-form results, ground
notes, maintenance notes and other arbitrary source text. Exact observation
times and operational patterns remain; this is a diagnostic export, not a claim
of complete anonymity. Nothing is uploaded or published automatically.

Bounds are 500 observations, 200 events, 100 command outcomes and 100 messages,
with truncation flags; each observation has at most 100 area summaries. The
current cached snapshot is included even if recording has never been enabled.
Full private history remains available through its separate existing export.

The JSON envelope has `format: robomower-diagnostic-v1`, an exact `payload_json`
string, and its UTF-8 SHA-256. Hashing the exact string avoids cross-language
number/Unicode serialization differences. The 2 MiB payload hash detects
corruption; it is not a signature or evidence of who produced the file.

## Replay a file

**Open diagnostic file** validates the envelope, hash, field allowlists, types,
bounds and ordered timezone-aware observation timestamps. The outer file limit
is 4 MiB. Invalid input retains the previous accepted replay and shows an error.
Files are parsed in this browser only; they are not uploaded or imported into
the connected mower's database.

The bordered **FILE DATA ONLY** view supports step, scrub and one-second sample
playback. Playback speed is for inspection, not real elapsed time. Gaps over
180 seconds are labeled; no activity is interpolated. It also shows event,
command-outcome and mower-clock message tables. Imported data is rendered as
text. Replay has no mower commands, recording actions or automatic API calls.
Clear replay clears only the in-browser file view. The connected account and
live workspace remain unchanged throughout.

## Fixed endpoints and verification

- `POST /api/diagnostics/capture`: expected selected cloud source/mower only.
  It reuses the existing read/record/message methods and makes no request retry.
- `GET /api/diagnostics/export`: optional expected source/mower guards, always
  supplied by the app's download link; redacted cached content only.

Tests cover identifying/free-text/coordinate exclusion, exact-string integrity,
limits, original clock values, wrong-workspace rejection, GET-only capture,
partial capture, bad-file retention, playback and phone layout. Real owner
acceptance captures one cloud report, checks the redacted download, opens it in
the browser and verifies the mower command count and connection are unchanged.
It does not reproduce or fix the intermittent Start defect or qualify native
fault recovery.

Message dates use the [field-specific clock rules](440IQ_APP_CLOCKS.md). Raw
values remain unchanged in version 1 diagnostic files, including older files.
The viewer handles message seconds and milliseconds without shifting the mower
calendar through the PC timezone. Metadata status timestamps are raw UTC milliseconds.
