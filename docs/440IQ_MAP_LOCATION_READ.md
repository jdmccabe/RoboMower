# Verified mower, charging-station and EPOS positions

November 3, 2026. The companion now overlays the owner's actual mower,
charging-station tower and installed EPOS reference-station position on the
downloaded EPOS map. Native reads and desktop/phone-size browser checks passed.
No PIN, Pico, settings change or motion command was used. See the
[sanitized verification](verification/map-locations-2026-11-03.json).

## Use in the app

Open **Lawn & paths** or **Overview** with the cloud account connected and its
map downloaded. Saved positions load without contacting the mower. Choose
**Read nearby positions** while the mower is awake within this PC's Bluetooth
range. An existing phone Bluetooth session may need to be disconnected first.

On Lawn & paths, **Live nearby updates (30s)** starts one read immediately and
schedules the next 30 seconds after completion. It defaults off and pauses after
a failed read. Leaving the view stops the loop; an already running bounded read
may finish. The ordinary ten-second UI poll reads only the PC cache.

The panel shows each marker's source, age and reported accuracy where available.
Use **Fit map & positions**, or the individual locate buttons, to bring them
into view. Nearby GNSS/RTK quality and reference signal are shown separately.
Cloud GPS and the previous reliable RTK point are optional overlays, off by
default. These different observations are never averaged into one position.

## EPOS connection and corrections

Open **Connections → EPOS connection and corrections** to see the most recent
saved nearby report for the selected mower. It shows the cloud correction
service's enablement, connection, requests and status, plus the reference
station's availability, channel and reported signal. GPS and RTK fix details
are shown alongside the mower's reported local position reliability. The
public Automower Connect API can report a satellite search and its status
time. It supplies no corresponding correction link or RTK fix fields.
[Public API specification](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml)

**Read nearby EPOS status** uses the same version-checked Bluetooth reader
from the PC, even before an EPOS map has been downloaded. A successful nearby
map read also updates this panel. The phone can view cached reports. The
freshness badge uses the oldest getter receipt time in the sample, with a
90-second window. A failed read retains the last sample and its original
timestamps. Earlier map caches can supply a partial report.

The links report independent states. The getters do not identify which link
supplied the latest correction or expose a verified source selector. The
panel keeps the active source unknown. A reference position is installation
metadata. RTK float is shown separately from a fixed RTK solution.
[Husqvarna correction-signal guide](https://www.husqvarna.com/uk/support/why-does-automower-keep-stopping-epos-wire-free-signal-issues-ka-70353/)
[Verification](verification/epos-status-2026-11-10.json)

## Fixed read protocol

`firmware-research/capture_map_locations.py` supports exactly Main
`40.16_Main-App-P21NA_112.3`. Before location queries, it requires successful
serial-number and version reads matching the configured account mower.
The eleven public, zero-input installation/location getters are:

| Family | Getters |
| --- | --- |
| LocalPosition | IsReady, IsReliable, GetCoordinate2D, GetOrigin, GetOriginAltitude |
| ChargingStation | GetTowerPosition, GetDockingEntryPosition, GetInstallationState |
| ReferenceStation | GetCurrentPosition, GetInstalledPosition |
| Position | GetPosition |

The optional `--quality` mode adds seventeen fixed public getters for GNSS
status, readiness, satellite count, fix and PVT, RTK solution and satellite
count, overall EPOS availability and enablement, EPOS service enablement,
connection, request state, service status and signal, and reference availability,
signal and channel. The exact
operation numbers, scalar widths, units and enums are in
[`map_location_schema.json`](../firmware-research/map_location_schema.json).
The app always uses this quality mode so that a timestamped GPS fallback can be
distinguished from an old precise position.

The schema was compared with the original exact-version metadata, SHA-256
`02854e2f6a71734f86e19d0a6849434e6bc3e3fe7ef35f8717ed7166df9753b6`.
The full original metadata remains private and is not required at runtime.

The reader allows only these getter frames and link setup/close. It accepts no
PIN/authentication, Start, reconnect, fault clear, origin setter, configuration,
file or firmware operation. Its total capture budget is 50 seconds, with no
retry. The PC bridge has a 70-second subprocess limit and one-reader lock.
A read may wake a reachable processor; this is not passive radio observation.

## Position sources and freshness

1. Prefer the nearby local position when ready, reliable and no older than
   90 seconds. Its timestamp is the getter receipt time, since that getter has
   no individual fix time. Accuracy is the mower's estimate.
2. Otherwise use `Gnss.GetPvtData` only for a valid 3D fix with finite geographic
   coordinates and a positive horizontal estimate. The receiver's UTC fix time
   must be within 30 seconds of packet receipt. A fix no older than 90 seconds
   is current; older points are explicitly marked last known. Its reported
   horizontal estimate is drawn as an accuracy circle, not a surveyed error or
   a promised confidence bound.
3. Retain the original timestamp of the last reliable RTK point. It can be shown
   separately while the current marker uses approximate GPS. Reading a new
   unreliable point never makes the old precise point current.
4. Cloud latitude/longitude can be shown separately after geographic registration.
   That API supplies no individual fix timestamp or accuracy; the UI says so.

Installed tower/reference positions are installation metadata, not live tracks.
A valid local `(0, 0)` is not missing data. Missing geographic/station data stays
unknown. Cloud correction availability does not imply a local reference station
exists. GNSS, RTK, overall EPOS and EPOS network-service states are distinct.

## Coordinate registration

The native local system is east/north in **millimetres**. Geographic integers are
**0.1 microdegree units: divide by 10,000,000**. The conversion follows the
inspected Android app's WGS84 surface ECEF/tangent-plane calculation, using
`a = 6378137 m` and `e² = 0.0066943799901413165`; it does not add an invented
altitude correction.

Before accepting an overlay:

- Both native tower and docking-entry points must match the two endpoints of an
  exported charging connection within 1 mm. No scale, rotation or sign is fitted.
- A ready/reliable native local/global pair must agree under the geographic
  transform. The acceptance tolerance is three times the reported local
  accuracy, bounded between 1 m and 10 m. Geographic overlays remain unavailable
  until this check passes.
- Subsequent unreliable samples may retain that verified transform only for
  the same serial, map SHA-256 and origin, after checking the dock endpoints
  again. A changed map hides the old overlay until another accepted read.

For this owner, both dock endpoint errors were **0 mm**, and the initial native
local/global discrepancy was **5.416 mm**. The installed EPOS reference equals
the origin, so its local marker is correctly at `(0, 0)`. The app displays
**north up, east right** by reflecting the SVG viewport vertically. Stored native
coordinates and geographic registration stay unchanged. HTML position markers
use the same reflection; map names remain upright, and pointer actions use the
reflected SVG screen transform. The verified compass shows **N ↑**. These are
internal consistency checks, not an independent survey.

## Service, configuration and private storage

- `GET /api/map-locations` reads cached positions only, for the selected mower
  belonging to the connected account. Disconnected/demo workspaces expose none.
- `POST /api/map-locations/read` accepts only `expected_mower_id`. The account
  selection and map are checked before and after capture. It cannot supply an
  arbitrary address, file, RPC or command. Failure retains accepted data and
  stops the UI's live read loop.
- Raw captures are in ignored `app/private/locations/`. Registered cache files
  are in its `registered/` directory, keyed by the SHA-256 of the cloud mower ID
  and bound to the exact mower, serial and map hash. Writes replace atomically.
- The PC needs Windows Bluetooth, the existing Bleak environment at
  `firmware-research/tools/ble-venv/Scripts/python.exe`, and a private
  `app/private/ble-locations.json` configuration. Its `devices` object maps each
  decimal serial string to `address` (public Bluetooth address) and `version`
  (the exact Main version above). No PIN belongs in this file. The owner setup
  is already configured; no discovery/pairing wizard is implemented.

The live reader used Python 3.14 and Bleak 3.0.2. To create that environment on
a fresh Windows checkout, run from the repository root:

```powershell
py -3.14 -m venv firmware-research\tools\ble-venv
.\firmware-research\tools\ble-venv\Scripts\python.exe -m pip install bleak==3.0.2
```

From `firmware-research/`:

```powershell
.\tools\ble-venv\Scripts\python.exe capture_map_locations.py --quality --check-model
.\tools\ble-venv\Scripts\python.exe -m unittest test_capture_map_locations -v
.\tools\ble-venv\Scripts\python.exe capture_map_locations.py --execute --quality --address <public-Bluetooth-address> --serial <expected-serial>
```

`--check-model` is an optional audit requiring the private original metadata.
Ordinary execution and the app use the committed schema instead.

## Live evidence and limits

The first successful read returned all eleven getters and a reliable local point
with a reported 31 mm estimate. Later samples near the house lost reliable RTK.
The owner reported reflected signals near its wall; this is consistent with the
observed changing quality, but the software test does not diagnose the RF cause.
The final browser test used a current GPS fix with a reported 1.070 m horizontal
estimate and RTK float, preserving the precise earlier point separately.

Manual read, immediate live read and the scheduled live read passed. All three
markers matched the SVG screen transform within 0.014 pixels; all 117 exported
objects and 990 points remained unchanged. Desktop and phone-size views passed
without exceptions or overflow. Public-read allowlist, stale fix, failure
retention, wrong identity/map and HTTP boundary tests also passed.

This qualifies nearby read-only positions on this exact owner device/version.
It does not establish stock-mower compatibility across versions, whole-lawn
telemetry, coverage/terrain reconstruction, correction-source changes, map
editing or any further firmware-installation capability. Phone verification was
viewport emulation; actual Android access is still separate work.
