# Ground notes and temporary hazards

November 3, 2026. On **Lawn & paths**, use **Add ground note**, then click or tap
a point on the map. The view brings the map into sight for placement. Enter a
note type, text, radius and optional expiry, then Save. These notes are local
annotations; they never change the mower's allowed areas or route planning.

Types are wet ground, root/uneven ground, temporary obstruction and a general
ground note. Distance display follows metric/imperial preferences. Radius is
bounded to 0.1–50 metres, with the centre inside the exported map bounds; it
need not lie inside a mowing polygon. The expiry input explicitly uses the
browser's local clock and is stored as an absolute UTC timestamp. Displayed
expiry time follows the app's chosen display timezone.

Active notes appear as amber triangle markers with a radius circle, separate
from GNSS accuracy circles. Clicking a saved note opens its editor. During
placement, clicking an existing marker chooses that point instead of switching
the note being edited. Overview shows saved markers and a link to the editor.

Expired notes remain in the list and are hidden from the map unless **Show
expired notes on this map** is selected. Each note belongs to one mower/source
and one exact map export. A different export keeps the old note but hides its
marker. **Place on current map** requires an explicit new point before saving;
no coordinate-origin migration is guessed. Removing a note requires the shown
confirmation and affects only that record.

SQLite retains up to 1,000 notes per workspace. IDs and revisions prevent a
stale browser draft from overwriting or removing a newer edit. An identical
save is idempotent. Successful cache polling cannot dismiss failed-save
feedback. Notes, including expired/old-map entries, are included in the selected
mower's hashed installation reference backup as `ground-notes.json`.

The fixed local API is:

- `GET /api/ground-notes`: selected source/mower's notes and current map binding.
- `POST /api/ground-notes`: expected selected source/mower, exact map SHA-256,
  expected record revision for an edit, and the bounded note fields.
- `POST /api/ground-notes/{id}/remove`: expected selected source/mower and record
  revision. The ID must be a valid UUID.

No cloud or radio operation occurs in these routes. The server checks the
current selected mower and map before storage; it accepts no URL, path or
arbitrary command. Exact notes/coordinates stay in ignored private SQLite and
owner-requested exports. They are not committed or sent to another service.

Tests cover persistence, idempotency, expiry, out-of-bounds/nonfinite points,
source/map/revision conflicts, explicit repositioning, overlapping markers,
confirmed removal and phone layout. See
[verification](verification/app-ground-notes-2026-11-03.json). Actual acceptance
uses a temporary local note, removes it, and checks that pre-existing notes and
the mower command count are unchanged. It does not command or move the mower.
