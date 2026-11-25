# RoboMower app platform

November 2, 2026. Decision: a responsive React/TypeScript progressive web app,
built with Vite, backed by a Python/FastAPI service and SQLite on the PC.

This fits the PC-first requirement and keeps one interface for a future Android
phone. The PC service can reuse the existing Python cloud client, qualified
Bluetooth tools and firmware controllers as they are integrated. The browser
does not need to hold mower signing keys or implement platform-specific radio
protocols. [React build guidance](https://react.dev/learn/build-a-react-app-from-scratch).

The frontend uses ordinary browser navigation, a manifest, icon assets and a
service worker with an offline notice. Compatible desktop and Android browsers
can install a PWA as an app. Actual Android installation remains untested.
[PWA installation guidance](https://web.dev/learn/pwa/installation).

## First release boundary

- Local PC access at `http://127.0.0.1:8321`; the server binds only to loopback.
- Responsive navigation, example map layers, schedule display and the complete
  [12-screen feature catalogue](440IQ_APP_FEATURES.md).
- Cloud connection through the existing client. Successful credentials are
  saved with Windows current-user encryption, with automatic reconnect and
  visible success/failure. See [connection storage](440IQ_APP_CONNECTIONS.md).
- Selected-mower observation refresh, local recording, history and JSON export.
- Read-only EPOS site-map import and viewing; source files and geometry remain
  private on this PC. See [the import design](440IQ_EPOS_MAP_VIEWER.md).
- Fixed cloud actions and confirmable-error acknowledgement were added later;
  see [command behavior and verification](440IQ_APP_CONTROLS.md). No firmware,
  pairing or arbitrary native RPC route exists. Existing firmware qualification
  remains separate from the new application.

The shared feature catalogue is data, not an assertion that its planned controls
work today. The application labels implemented, planned and research features.
Example geometry, slopes, incidents and coverage are not actual mower data.

## Phone deployment

The same frontend will call the PC service through authenticated HTTPS. A phone
cannot reach this first loopback-only release over the home network. HTTPS and
device authentication must be added before exposing the service beyond the PC;
PWA installation on a phone also needs an appropriate secure context.
[Installability requirements](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).

The PC must be on for its service, radio bridge and recorder to operate. Browser
background execution on the phone is not the recorder. Whole-lawn telemetry may
need onboard buffering or a separate nearby bridge; responsive layout does not
solve the PC's observed Bluetooth range limit.

A standalone Android app or packaged desktop shell can wrap or reuse this UI
later if a concrete native requirement warrants it. Neither is needed to begin
the shared interface and recorder.

## Data and verification

Observations are stored in ignored `app/private/observations.sqlite3`, keyed by
source and mower. A record contains receipt time, the vendor metadata timestamp
without changing its clock meaning, and reported position history. Missing
values stay unknown. The inspected cloud schema has no per-position timestamps,
so the records cannot yet establish synchronized cutter footprints or terrain.

Only explicit connection/refresh/recording operations call the cloud. UI polling
reads the service's cache. Continuous recording defaults to one observation per
minute, stops on a failed read, and does not resume without another user action.
Demo records never merge with real mower history. Exports currently include the
latest 100 observations for the current source and selected mower.

The service worker caches only an offline notice and icon. It does not cache
credentials, API responses, mower status or commands, and has no command queue.
Credentials are cleared from the form after submission and are not written to
SQLite. Application errors do not echo request credential bodies.

Validate the production build, HTTP boundaries, persistence and actual browser
behavior. Live cloud/mower acceptance needs the owner's account connection;
unit tests with a fake cloud transport cannot provide that acceptance.

The owner subsequently connected the account. Cached actual cloud observations
include three work areas and three schedule tasks. A real-schema display failure
was reproduced: the Calendar is an object containing `tasks`, while the first UI
expected an array. The corrected frontend renders all 16 weekly windows and lists
the three areas on Lawn & paths without restarting the authenticated service.
This validates display of reported cloud data, not fresh radio telemetry or
continuous recording. This was the state before the subsequent EPOS viewer
implementation. See the [focused display result](verification/app-cloud-display-2026-11-02.json)
and [map import design](440IQ_EPOS_MAP_VIEWER.md).

The subsequent owner EPOS map download also passed. All 117 exported objects
and 990 points are present in the rendered map, including all three work areas,
their boundaries, exclusions and route lines. This adds read-only map viewing;
editing remains separate work.

On November 3, nearby read-only position integration also passed on the owner
mower: registered mower, dock and installed EPOS reference markers, manual and
30-second reads, explicit freshness and timestamped approximate GPS fallback
when precise RTK is unavailable. No PIN, Pico or mower command was used. Cached
map-location polling does not contact the radio. See
[the location protocol and limits](440IQ_MAP_LOCATION_READ.md). This is a fixed
public-getter bridge, not general Bluetooth control or whole-lawn telemetry.
