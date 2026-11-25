# Saved EPOS map versions and comparison

November 3, 2026. **Lawn & paths → Saved map versions & comparison** lists
retained cloud map downloads and compares their exported objects. It never
edits the mower, restores a map or replaces the current viewer's accepted map.
See [verification](verification/app-map-revisions-2026-11-03.json).

The existing map downloader already retains each accepted raw SVG privately.
The new view reuses those files; it does not create another copy of the map or
scan unrelated backups. Open the panel to read the list. **Refresh map** obtains
a new cloud export; **Refresh saved version list** only rereads the local files.
Identical raw SHA-256 downloads are grouped as one saved version. The bounded
history covers the newest 50 downloads, with a 32 MiB read budget. Truncation and
unreadable downloads are reported explicitly.

Choose Before and After, then **Compare saved maps**. The view shows added,
removed, changed and unchanged objects. Old geometry is red/dashed; new geometry
is green; unchanged geometry can be hidden. Directly changed transport/docking
route objects are counted. Labels and coordinates are preserved as data, never
executed as SVG markup. A failed comparison retains the previous accepted view.

Comparison does not use generated `object-N` row numbers as stable identity.
It matches unique original source IDs first, then unique names within the same
kind/shape, then exact geometry while preserving duplicate multiplicity.
Polygon starting vertex, traversal direction, a repeated closing vertex and
polyline reversal do not manufacture changes. Unnamed changed shapes with no
stable identity remain removed/added; their correspondence is not guessed.

Coordinates are compared as exported. Different exports may use a changed
origin, so their coordinate-frame alignment is explicitly unverified. The
viewer does not fit or guess a transform. A comparison cannot establish route
validity, migrate cutting history or describe the effect of an edit on real
coverage. Those operations remain separate research.

The service accepts only:

- `GET /api/site-map/revisions`: cached versions for the account-selected mower.
- `POST /api/site-map/compare`: expected selected mower ID and two lowercase
  64-character SHA-256 hashes. Both versions must exist in that mower's bounded
  private download history. Caller-supplied files, URLs and mower addresses are
  not accepted.

Each source passes the existing strict map parser again before comparison.
Reads follow no symlinks, stay within the selected cache directory, and do not
replace `latest.json`. No cloud/radio call occurs in either comparison endpoint.
The installation reference backup still exports the current accepted map, not
every historical raw download; the originals remain in ignored `app/private/maps/`.

Synthetic tests cover reordering, changed and unidentified objects, duplicate
IDs, source separation, malformed revision IDs, unchanged current-map storage,
failed-comparison retention and phone layout. The owner-data check compares an
actual retained export with itself and verifies all 117 objects unchanged.
An actual changed owner installation has not been created for this test.
