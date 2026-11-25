# History privacy and cleanup

November 3, 2026. **Settings & security → History privacy & cleanup** shows
selected-workspace observation/event counts, logical payload size and oldest
observation. It supports three explicit, age-limited local changes:

- Remove coordinate arrays from recorded observations, retaining status and
  original timestamps and marking that position history was removed.
- Delete recorded observations.
- Delete event/alert history.

Choose an age or all history up to preview time, then **Preview history change**.
The preview states the exact operation, cutoff, selected count, payload size and
whether more records lie outside the bounded batch. Applying needs the shown
confirmation checkbox. Changing the selection invalidates the preview. A failed
apply also removes its confirmation and requires a new preview; no request is
automatically retried. A reference-backup link is available before applying.

The server fingerprints the selected source/mower, operation, frozen cutoff,
matching count, row IDs and exact payloads. Apply recomputes that fingerprint in
one SQLite write transaction. A different selected workspace or changed target
history is rejected before any write. New reports after the frozen cutoff are
outside the change. Each batch is bounded to 10,000 records and 32 MiB of payload.
Further batches need another preview and confirmation.

These controls do not clean up every private file. Current status/location
cache, saved maps/nearby positions, ground/maintenance notes, message cache,
private diagnostic captures and existing exports remain. They can still contain
precise owner data. Command submission IDs and their ledger remain to prevent
an old command from submitting again. The event cursor remains to prevent
repeated unchanged faults from becoming new alerts after history removal.
There is no automatic retention schedule or background cleanup in this release.

Changes are logical database edits, not secure disk erasure. SQLite file size
need not decrease, and old backups are unaffected. The original full-history
export and hashed reference backup remain separate available actions.

The fixed routes are `GET /api/privacy`, `POST /api/privacy/preview`, and
`POST /api/privacy/apply`. Preview/apply require the expected selected source
and mower. Apply additionally requires the preview operation/cutoff/hash and
explicit confirmation value. The operation is a fixed enum; no caller-supplied
SQL, table name, file or URL is accepted. These routes make no cloud, Bluetooth
or mower control request.

Synthetic SQLite/HTTP/browser tests cover age/source isolation, stale previews,
preserved status/timestamps, bounded batches, retained command nonces/cursor,
explicit confirmation, failed-apply invalidation and phone layout. Actual owner
acceptance only previews and cancels; no owner history is deleted or redacted.
See [verification](verification/app-history-privacy-2026-11-03.json).
