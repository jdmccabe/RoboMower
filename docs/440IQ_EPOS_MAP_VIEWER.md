# Read-only EPOS installation map

Updated November 3, 2026. The companion downloads the authenticated account's EPOS
site-map export and draws its geometry on Overview and Lawn & paths. It does not
edit the installation or command mower motion.

## Download and storage

- `GET /api/site-map` reads the selected mower's saved export, without contacting
  Husqvarna. It exposes no owner map while disconnected or in demo mode.
- `POST /api/site-map/download` performs one authenticated cloud
  `GET /v1/mowers/{selected-id}/maps/site`. This endpoint cannot select an
  arbitrary host, mower or command. The selected ID must belong to the account.
- The first map visit downloads automatically if no saved export exists.
  Refresh map explicitly obtains a new export. Failure is not automatically
  retried; the previous accepted map remains available.
- The existing Python cloud client supplies authentication. Tokens and
  application credentials stay in the PC service. Cross-host redirects are not
  followed. The download has a 30-second timeout and 4 MiB limit.
- Original SVG and parsed JSON are retained under ignored
  `app/private/maps/{sha256-of-mower-id}/`. `latest.json` is replaced only after
  the complete new export validates. Raw exports retain timestamps and SHA-256
  provenance. Exact property geometry is not committed or published.

The inspected official API reference describes the site-map export as containing
work areas, exclusions and paths. It provides no map-editing operation in this
route. Reference provenance is in
[the cloud toolkit](../connect/reference/PROVENANCE.md).

## Conversion and display

The importer converts polygons and polylines into typed coordinates and labels;
it never inserts raw SVG or evaluates its contents. UTF-8/XML, finite coordinates,
point/object limits and supported geometry are checked before acceptance.
Unsupported transforms or drawable objects fail the entire import explicitly,
so an incomplete map is not presented as the full installation.

The observed vendor export encodes work areas as green polygons, exclusions as
red polygons and transport paths as blue lines. Other polygons and route lines
are preserved as separate visible categories, including unnamed connections.
Their function is not guessed from their shape. Labels are escaped React text.

The view includes all exported geometry in its initial bounds. It supports
zoom, drag-to-pan, fit-all, category toggles, names, keyboard inspection and
focusing an exported work area. Geometry remains in the SVG's original coordinate
system and orientation. The subsequent nearby-position check verified the native
east/north millimetre frame and geographic transform. The view now includes
mower, charging-station and installed EPOS reference markers, with **N ↓** to
match this export's orientation. Sources, timestamps and reported accuracy are
explicit; no cutter footprint is inferred. See
[the location protocol and verification](440IQ_MAP_LOCATION_READ.md).

The displayed map is a downloaded installation snapshot. Its timestamp is
separate from the status observation time. Refresh it after editing the map in
Automower Connect. Area settings/progress are still sourced from the mower
resource; similarly named export objects can be inspected alongside those data.

## Verification boundaries

Synthetic parser, cache, HTTP and viewer checks cover preservation of all object
types, malformed content, failure retention, account/source separation, zoom,
fit, pan, filters, keyboard selection and a phone-size viewport. The historical
September export is used only for an additional offline parser check; it is not
silently substituted for a fresh download.

The owner-account download and comparison against its raw SVG passed. The fresh
24,544-byte export contains 114 polygons and three polylines: three work areas,
111 exclusions, two blue transport paths and one additional connection. All 117
objects and 990 points are displayed, with no missing areas or changed
coordinates. The initial view contains the complete bounds. Desktop and
phone-size browser checks passed without uncaught exceptions or horizontal
overflow. Exact coordinates, source identifiers and property labels remain
private. See the [live verification](verification/epos-map-2026-11-02.json).

Nearby location reads and the registered overlays were subsequently verified on
the owner mower, including timestamped approximate GPS when RTK is unreliable.
See [the location result](verification/map-locations-2026-11-03.json).

This work does not qualify map editing, on-device path updates, whole-lawn
telemetry, mowing-on-paths or firmware installation.
