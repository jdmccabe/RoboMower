# Cloud details and fault reference

The companion reads fixed message, profile, stay-out-zone and work-area detail
routes for the account-selected mower. `GET /api/details/{kind}` reads a private
local cache; `POST /api/details/{kind}/download` performs one cloud read and
replaces the cache only after its response validates. The optional `area_id`
parameter applies to work-area details and the subsequently added calendar
scope. See [editor behavior](440IQ_APP_EDITORS.md). The service accepts no remote host,
HTTP method or arbitrary path. Failed reads retain the last accepted document.

History & diagnostics displays mower messages with code, severity, the mower's
local-clock timestamp and optional coordinates. It does not infer a precise
event time by applying the browser's timezone. Descriptions come from the
previously inspected Main 112.3 reference. Unknown codes stay visible.

Recovery provides the searchable local fault reference and the direct app
conditions that can produce Manual action required. Native fatal/confirmable
policy is reference evidence, not proof that a current fault is clear. The
original intermittent lockup and automatic recovery remain separate work.

Mower & maintenance converts reported time totals from seconds to hours and
labels the mower's estimated distance and collision counter. Absent values stay
unknown; totals are not spatial cutting or incident evidence.

Owner verification on November 2, 2026 passed for 50 downloaded and rendered
messages, one profile and a work area's detailed calendar. The stay-out-zone
route returned HTTP 200 with empty attributes despite an advertised capability.
This means no zone data was supplied. It is not treated as zero zones, and
native map exclusions remain visible in the EPOS export.

Exact messages, coordinates and documents stay in ignored `app/private/`.
See [verification](verification/app-messages-2026-11-02.json). No actual owner
command, fault acknowledgement or setting change was sent during these checks.
