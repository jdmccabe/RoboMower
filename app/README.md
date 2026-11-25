# RoboMower companion

A PC-first responsive web app, with the same interface designed for an eventual
Android phone. React + TypeScript + Vite on the frontend; Python + FastAPI +
SQLite on this PC. See the [platform decision](../docs/440IQ_APP_PLATFORM.md) and
[complete screen feature list](../docs/440IQ_APP_FEATURES.md).

## Open the app

From the repository root in PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\app\start.ps1
```

The launcher opens `http://127.0.0.1:8321/#/overview` and starts the PC service in
the background. Run with `-NoOpen` to leave the browser alone. Compatible browsers
can install it from their app menu. Phone network access is not configured yet.

The app starts with a clearly labeled example workspace. **Its lawn, progress,
heat maps and schedule are synthetic.** Connect your own account from
**Connections**, using the developer application key and secret described in
[the existing cloud setup](../connect/README.md). The mower PIN is not the cloud
application secret. Do not paste credentials into chat or source files.

## Overview map and controls

Overview is the main map screen. The map is 660px high, with a scrolling object
list sorted by type and name. Selection follows between the map and list.
The top key changes layer visibility; the object checkboxes change mower enable
state. North points up and east points right, including position markers and
overlays. Scroll over the map to zoom at the pointer, or drag to pan.

Work-area changes and synchronized stay-out-zone changes use fresh cloud reads,
exact object IDs, installation checks and typed expected enable states. A queued
request keeps the reported checkbox state until readback confirms it. Use
**Check status** for an uncertain result; no failed mutation is replayed.
**Refresh zone states** updates zone metadata without changing the mower.
The owner mower currently advertises zone support but returns an unavailable
zone response: all 111 zone boundaries remain visible, with their controls
disabled. Transport paths and other connections have no implemented enable
control. The parking menu includes **Park at Maintenance Point**, explicitly
unavailable until its command route is qualified. Cutting-path display is also
unavailable without a saved time-ordered trace.

Coverage, steepness and incident overlays share this map. Their saved evidence
and calibration requirements remain unchanged. **Map tools, calibration &
planning** contains the retained sensor, position, terrain, coverage, recovery
preview, corridor, contour, work-area editing and map-revision tools. The old
Lawn & paths, Terrain & incidents and Cutting coverage URLs redirect here.
The duplicate overview area list, second mobile control panel and mower-page
area editor have been removed.

Desktop and phone browser fixtures verify selection, wheel anchoring, layers,
fresh work-area/zone commands, synchronization failures, pending-state display
and redirects. A read-only check loaded the owner's 117-object cached map;
no actual area/zone setting was changed. The zone PATCH contract is from the
[official OpenAPI](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml),
checked November 23, 2026. See the [verification record](../docs/verification/overview-consolidation-2026-11-23.json).

## What works in this starter

- Twelve navigable screens, a searchable feature plan and responsive navigation.
- Example map layers for layout, incidents, steepness and last-cut age.
- Cloud account connection with encrypted saved login, automatic reconnect,
  visible success/failure, mower selection and observation refresh.
- Separate public Wi-Fi/cellular status, signal, native owner role and connection
  totals on **Connections**. The PC reads explicitly; phones view saved data.
  Owner execution remains unrun. See [connection report](../docs/440IQ_APP_CONNECTIVITY.md).
- Reported status, battery, capabilities, schedule and stop details.
- Saved firmware-job history, durable one-attempt ownership and PC-only review,
  start and unstarted-cancel controls for the fixed diagnostic/restore pair.
  The executor reuses sealed no-PIN workers and holds its own native file lease.
  App-driven owner execution remains unrun. PC-only read-only inspection keeps
  interrupted jobs unresolved while reporting the image and current conditions.
  A qualified worker that stopped before any activation claim can be closed
  locally under its released OS lease. Separate PC reviews now support scoped,
  authenticated Wi-Fi delivery with optional encrypted PIN reuse and independent
  Bluetooth file readback. Failed deliveries retain numeric write replies and
  storage counters in **Transfer details**, including an explicitly unknown
  outcome after a lost reply. This app path remains owner-unrun; post-stage recovery
  is pending. See
  [firmware jobs](../docs/440IQ_APP_FIRMWARE.md#job-ownership-and-history).
- Firmware compatibility checks for the qualified local diagnostic/restore
  pair, with signature verification, a 25% battery floor, before/after state
  checks and complete image fingerprints. Owner execution is pending; this
  panel does not install firmware. See [firmware checks](../docs/440IQ_APP_FIRMWARE.md).
- Public security, GeoFence, Unicode mower name and clock snapshots on
  **Settings & security**. PC reads are explicit; phones view the saved report.
  Owner execution is pending. See [security report](../docs/440IQ_APP_SECURITY.md).
- Scoped schedule editing with add/copy/disable/remove and protection against
  overwriting newer edits. Supported area, cutting-height and headlight settings
  have matching current-value checks. Actual data loading and synthetic saves
  passed; physical setting changes remain unrun. See
  [editor behavior](../docs/440IQ_APP_EDITORS.md).
- Mow, timed area start, resume schedule, pause and park controls, with explicit
  API results and a separate status check. Recovery offers acknowledgement only
  for the same currently confirmable fault. These paths have synthetic contract
  and browser coverage; owner execution tests remain unrun.
- Recovery policy dry run on Automations, linked from Recovery. Review the
  cached report or a saved observation with separate cause and interlock
  assumptions. [Recovery checks](../docs/440IQ_MANUAL_ACTION_AND_RECOVERY.md#app-recovery-dry-run)
- Saved STOP and Start comparison on Recovery. Inspect the two captured
  windows and compare STOP inputs, latches, and wheel, blade and height gates.
  [Saved comparison](../docs/440IQ_MANUAL_ACTION_AND_RECOVERY.md#saved-stop-and-start-comparison-in-the-app)
- Read-only EPOS site-map download and display on Overview:
  exported work-area boundaries, exclusions and all route lines, with zoom,
  pan, layer toggles and object inspection.
- Contour fill preview in Overview’s Map tools. Choose a work area on a registered
  EPOS map, set the first-loop inset and spacing, and see the separate loops.
  Enable forward turns to connect selected levels with rounded passes and
  clearance-checked links. Compare with stripes to see modeled cut, repeated
  passes, planned travel and separate runs using the same cutter width,
  spacing and clearance. Field checks still need to establish cutter coverage
  and executable turns. [Contour fill](../docs/440IQ_FEATURE_ROADMAP.md#concentric-contour-fill)
- Verified nearby mower, charging-station and installed EPOS reference markers,
  with source, age and accuracy. Manual or optional 30-second Bluetooth reads
  need no PIN or Pico. Unreliable RTK uses a timestamped approximate GPS point
  and accuracy circle; the previous precise point remains separate.
- Saved-map version comparison with added/removed/changed geometry and route
  objects. It reuses accepted private downloads and leaves the installation
  unchanged. Coordinate-frame alignment across versions is explicit. See
  [comparison behavior](../docs/440IQ_APP_MAP_REVISIONS.md).
- Ground notes for wet spots, roots and temporary hazards, placed on the map
  with radius and optional expiry. Notes persist on the PC and require explicit
  repositioning for a different map export. See
  [ground-note behavior](../docs/440IQ_APP_GROUND_NOTES.md).
- Explicit observation recording, SQLite persistence, history and JSON export.
- Complete-history export, source-separated maintenance records and due dates,
  plus a hashed installation reference backup without login credentials or
  firmware. See [local data and backup limits](../docs/440IQ_APP_LOCAL_DATA.md).
- Reported current area/progress, next start and available charging estimate,
  with an attention card that preserves an observation without clearing faults.
- Actual mower-message history, severity and reported coordinates; searchable
  Main 112.3 fault reference and manual-action conditions; formatted mowing and
  charging totals. All 50 owner messages were downloaded and rendered. See
  [data sources and limits](../docs/440IQ_APP_DATA.md).
- Persistent event timeline, alert inbox and observed mowing windows, with
  duplicate reports, gaps and unknown starts kept explicit. Optional desktop
  notifications have category switches and quiet hours; they default off.
- Saved distance/time/timezone preferences, interface size and reduced motion.
  These change the companion display only. See
  [events, alerts and preferences](../docs/440IQ_APP_ACTIVITY.md).
- Cloud diagnostic capture, an allowlisted redacted download and browser-local
  file replay with integrity checks and explicit observation gaps. No imported
  data becomes a live workspace. See
  [diagnostic behavior](../docs/440IQ_APP_DIAGNOSTICS.md).
- Source-bound history usage, previewed position redaction and explicit
  observation/event cleanup, preserving command submission IDs. No background
  cleanup is enabled. See [history privacy](../docs/440IQ_APP_HISTORY_PRIVACY.md).
- Reported Main/package versions and board inventory on the Firmware screen,
  with a fixed public nearby read and a separately dated research image
  reference. See [firmware inventory](../docs/440IQ_APP_FIRMWARE.md).
- Fixed public battery and sensor readings on Mower & maintenance, including
  charge/health distinctions, cycle count, signed current and correctly scaled
  temperatures. See [health report](../docs/440IQ_APP_HEALTH.md).
- Dated public nearby snapshots for lighting, automatic timer, automatic spot
  cutting, ECO and mower-house configuration. Seven PC controls include lighting,
  timer, ECO, mower-house and spot sensitivity, with fresh preflight and readback.
  Operator controls have optional Windows-encrypted PIN storage. Owner spot
  sensitivity write/restore passed; operator execution and mowing effects remain
  pending;
  see [settings protocol](../docs/440IQ_NATIVE_SETTINGS.md).
- Separate demo records and real-mower records. A failed cloud read stops the
  recorder; no automatic command or authentication retries are implemented.
- A PWA manifest and an offline notice; no offline command queue or API caching.

Cloud controls run only when selected by the user. Firmware endpoints accept
only the fixed reviewed pair; there is no arbitrary-image or native RPC endpoint.
See [command behavior](../docs/440IQ_APP_CONTROLS.md).
The many planned features are marked accordingly. The owner has connected the cloud;
display of its cached three work areas and three schedule tasks is now verified.
The schedule parser accepts the real `{tasks: [...]}` envelope as well as the
original example array. Continuous live recording, Android setup on the owner's
phone, general Bluetooth controls and whole-lawn telemetry still need their own
validation. The fixed public location reader is integrated; fixed firmware-job
and delivery adapters are software-qualified but owner execution is unrun.

Application credentials are saved after a successful connection using Windows
current-user DPAPI in ignored `app/private/credentials/cloud-login.dpapi`.
They never enter browser storage or SQLite and are never returned by the API.
The same Windows account can reconnect automatically after the service restarts.
**Disconnect cloud** ends the session and retains the saved login;
**Forget saved login** disconnects and deletes it. A failed replacement login
keeps the previous working connection and saved credentials. A storage failure
is shown explicitly. See [connection details](../docs/440IQ_APP_CONNECTIONS.md).

Exact lawn observations are private and ignored by Git under `app/private/`.
Disconnecting stops recording and attempts token revocation.
This release uses the client-credentials grant
for a personal developer application; a general consumer login remains future
work.

The map downloads automatically on first use after cloud connection. Use
**Overview → Refresh map** after editing the installation in Automower
Connect. Later visits use the saved export and show its download time. Original
SVG and parsed geometry are stored under ignored `app/private/maps/`, separately
for each mower. Failed downloads keep the last accepted map. Browser API caching
is disabled. Nearby mower/station markers are verified; editing remains planned.

Use **Read nearby positions** while the mower is awake in this PC's Bluetooth
range. **Live nearby updates (30s)** is off by default, waits 30 seconds after
each completed read and pauses on failure. Saved positions older than 90 seconds
are labeled last known. The reader is already configured privately for the
owner's exact Main 112.3 device. See [protocol, setup and location quality](../docs/440IQ_MAP_LOCATION_READ.md)
and [live verification](../docs/verification/map-locations-2026-11-03.json).

The export's coordinate system and orientation are preserved. Source colors
identify work areas, exclusions and blue transport routes; additional route or
boundary objects remain visible in separate layers. No raw SVG markup is
inserted into the page. Unknown geometry produces an explicit import failure
rather than a silently incomplete map. See
[the map import design](../docs/440IQ_EPOS_MAP_VIEWER.md).

The first owner-account map download and actual browser display passed: every
exported polygon, route, label and point was retained. See
[the live map result](../docs/verification/epos-map-2026-11-02.json).

## Set up a fresh checkout

Python 3.14 and Node 24 were used for this build. Install dependencies:

```powershell
py -3.14 -m venv app\server\.venv
.\app\server\.venv\Scripts\python.exe -m pip install -r app\server\requirements.txt
npm --prefix app ci
npm --prefix app run build
```

Dependency versions are retained in `package-lock.json` and
`server/requirements.txt`. Nothing under the local environments is committed.

For development, run the service from `app/`:

```powershell
.\server\.venv\Scripts\python.exe -m uvicorn server.main:app --host 127.0.0.1 --port 8321 --no-proxy-headers
```

In another terminal, run `npm --prefix app run dev` from the repo root. Vite
proxies `/api` to the loopback service. The launcher keeps the PC app on
localhost. Phone access uses a separate HTTPS listener.

### Phone access

1. Open the PC app and go to **Settings & security → Phone access**. Enter the PC's
   private IPv4 address and choose **Start phone access**. `ipconfig` shows the
   address of the network adapter your phone can reach. The default HTTPS port
   is 8443. If Windows asks about network access, choose your private network.
2. Download the trust certificate from this panel and transfer the `.cer` file
   to your phone. On Android, install it as a **CA certificate**. Open the HTTPS
   address shown in the panel on the same private network. The certificate
   identifies that PC address. [Android certificate settings](https://support.google.com/pixelphone/answer/2844832)
3. Enter a device name on the PC and choose **Create pairing code**. Enter the
   code on the phone. A code is valid for five minutes and one successful use.
   Five failed entries invalidate it.

Paired phones can use the mower controls, schedule, maps and history. Manage
the Husqvarna login, device access, nearby capture, calibrations and history
deletion on the PC. **Revoke access** ends a device session for subsequent
requests. Phone settings also has **Sign out of this phone**. Sessions expire
after 30 days. Stopping phone access closes its listener. The next PC service
start leaves phone access off until you start it again.

The phone listener binds to the selected private address and checks the HTTPS
origin before accepting changes. It stores token hashes and uses secure,
HTTP-only cookies. The local CA signing key is generated in memory. The server
key is encrypted with a Windows-protected password. When the PC address or
certificate changes, install the new certificate on the phone.
[Secure cookie configuration](https://developer.mozilla.org/en-US/docs/Web/Security/Practical_implementation_guides/Cookies)
[Verification](../docs/verification/phone-access-2026-11-10.json)

To stop it from the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\app\stop.ps1
```

The stop helper verifies the recorded process, its Windows interpreter child
and loopback listener, disconnects the cloud, then stops only that service.
The process record and logs are in `app/private/runtime/`.

## Checks

From the repository root:

```powershell
.\app\server\.venv\Scripts\python.exe -m unittest app.server.test_native_telemetry app.server.test_native_telemetry_service app.server.test_blade_counter app.server.test_fault_map app.server.test_history_privacy app.server.test_diagnostics app.server.test_ground_notes app.server.test_map_revisions app.server.test_activity app.server.test_preferences app.server.test_activity_service app.server.test_map_locations app.server.test_map_location_service app.server.test_local_data app.server.test_editors app.server.test_details app.server.test_commands app.server.test_credentials app.server.test_service app.server.test_site_map -v
npm --prefix app run build
npm --prefix app run lint
npm --prefix app test
.\connect\.venv\Scripts\python.exe app\scripts\feature-docs.py --check
```

On this managed Windows environment, Python's internal loopback test sockets
require the normal desktop execution context. A sandbox socket hang is not a
mower failure. The backend tests use a fake cloud client and send no mower
requests. The current Starlette test client emits a deprecation notice for its
HTTPX compatibility path; the tests still execute successfully.

For the mocked firmware-delivery browser check, use a static preview. From
`app/`, run this in one terminal:

```powershell
npm run preview -- --host 127.0.0.1 --port 48324 --strictPort
```

In another terminal also in `app/`:

```powershell
node scripts/run-browser-check.mjs --base-url http://127.0.0.1:48324 scripts/firmware-delivery-browser-smoke.js
```

The fixture intercepts its API requests and does not need the companion
backend. The browser runner accepts a localhost preview origin only.

`feature-catalogue.json` is the shared source for both in-app screen plans and
`docs/440IQ_APP_FEATURES.md`. Regenerate the document with
`python app/scripts/feature-docs.py` after changing the catalogue.

Overview’s Map tools includes the [reported-fault GPS map](../docs/440IQ_APP_FAULT_MAP.md).
It maps saved manufacturer messages, not inferred radar impacts or measured outage duration.
[Clock field rules](../docs/440IQ_APP_CLOCKS.md) preserve raw source values while handling
the message API seconds/milliseconds discrepancy.

[Native sensor capture](../docs/440IQ_NATIVE_TELEMETRY.md) is available in Overview’s Map tools. The same tools include a [stationary steepness map](../docs/440IQ_NATIVE_TELEMETRY.md#stationary-steepness-map)
from checked slope references and registered stopped captures. The coverage tools
has a [last-cut layer](../docs/440IQ_NATIVE_TELEMETRY.md#last-cut-history) for
calibrated, registered cutter observations.

Both screens also show tilt and sample timing from previously verified
[collector files copied over Wi-Fi](../docs/440IQ_NATIVE_COLLECTOR.md#review-a-saved-wi-fi-log-in-the-app).
These come from the selected mower's local PC archive.

[Onboard logging and Wi-Fi upload](../docs/440IQ_ONBOARD_LOGGING.md) now have
offline C buffering/journal components and an authenticated PC receiver. They
are not installed, launched by this app or shown as working whole-lawn logging.
Native task/storage/network bindings and device qualification remain pending.
