# Maintenance and reference backups

November 3, 2026. Mower & maintenance now keeps local records of blades,
cleaning, seals, battery work and service, with an optional next-due date. Due
dates appear as reminders in that panel; they do not enable OS notifications or
automatic mower actions. The log records the owner's report, not verified
physical work, and does not reset the blade-use counter. Counter reset remains
a separate planned operation.

Entries persist in SQLite and remain separated by source and mower. Add/remove
requests include the expected workspace, so a changed selection cannot silently
write to another mower. Retrying a saved entry ID does not duplicate it. Notes
are bounded and rendered as text. Example records never merge with owner data.

History & diagnostics offers both the existing latest-100 JSON export and a
complete selected-source JSON Lines stream. The latter does not stop at 100
records. Each line preserves the source receipt and vendor timestamp fields.

Settings offers an installation reference archive containing the cached parsed
EPOS map, reported snapshot/settings, cached detail documents, local maintenance
and all selected-source observations. A manifest gives each file's SHA-256 and
the observation count. Saved login files, tokens, signing keys and firmware are
not included. The format is a **reference export, not an installable restore**.
It preserves reported timestamps and does not claim every cached document is
from the same instant. The uncompressed archive input is bounded to 32 MiB; an
oversized export fails explicitly rather than silently dropping observations.
The separate full-history stream remains available.

Unit/HTTP checks passed for persistence, wrong-workspace rejection, source
separation, duplicate records, invalid dates, export beyond 100, archive hashes
and excluded credential fixtures. The browser's add/remove path was verified
with synthetic records. The actual owner archive downloaded successfully: all
five manifest file hashes matched, all 117 saved map objects were retained,
and its observation count matched the complete-history download. The owner's
recorder has no cloud observations yet; that zero is not a failed export.
No owner maintenance record, mower setting or command was changed.

Exact owner archives and screenshots stay in ignored `app/test-results/`.
The backup is not published or sent to a third party. See
[verification](verification/app-local-data-2026-11-03.json).

The subsequent event/preferences release also includes `app-preferences.json`,
the bounded selected-source `activity.json`, and cached `nearby-locations.json`
for a cloud mower. The owner archive with these additions downloaded and every
manifest hash matched. A workspace change during capture cannot substitute
another source's activity. See [the updated result](verification/app-activity-2026-11-03.json).

The ground-note release additionally exports the selected workspace's complete
`ground-notes.json`, including expired notes and notes bound to earlier exports.
See [ground notes](440IQ_APP_GROUND_NOTES.md).
