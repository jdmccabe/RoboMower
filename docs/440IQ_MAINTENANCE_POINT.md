# Park at Maintenance Point

Open **Overview → Park → Park at Maintenance Point**. This asks the mower to
follow its saved maintenance route and park there until another mode is selected.
The account must be connected and the mower must have a configured maintenance
point, a usable route and EPOS reception. The PC does not need Bluetooth range.
The mower can use its normal Wi-Fi or cellular cloud connection.

## Connection and command

The current public Automower API schema does not expose this action. The vendor
Android app maps `MowerApp.ParkForeverAtPointOfInterest` to an empty normal POST:

`https://amc-api.dss.husqvarnagroup.net/app/v1/mowers/{backend-id}/control/park/poi`

The PC first reads that same backend's normal mower list with the existing owner
application token. It selects exactly one matching serial number; the public API
UUID is not guessed to be the backend ID. It checks reported EPOS/site support,
connectivity, startup requirement and errors before submission. The fixed HTTPS
host and endpoint cannot be supplied by the browser. Redirects and automatic
command retries remain disabled. No vendor app credential, PIN, native operation,
firmware update or new encryption is used. Normal mower interlocks still apply.

This vendor-app endpoint is outside the published developer API contract and
could change. Its access was verified with the owner's existing application
credentials; no alternate identity or authorization workaround is used.

## Result handling

The app stores a durable request ID before submission. Repeating that ID, checking
status or restarting the PC service does not resend the motion command. A timeout
or unexpected response remains uncertain and needs inspection before a new request.

An HTTP acceptance is separate from the later cloud report. The app distinguishes
charger parking, maintenance mode, satellite search, travel, manual stops, faults
and stale reports. Charger parking never counts as maintenance arrival. POI mode
with a stopped-in-garden report is labelled as reported parking, with an explicit
physical-location check. Refresh can observe progress for fifteen minutes; Check
status remains a read-only action. No sensor or authentication latch is cleared.

## Verification

Focused server tests cover account/serial binding, exact normal request, readiness,
rejection, uncertainty, duplicate requests and persistence across restart. Shared
command/scheduling/activity regressions pass. The TypeScript build and isolated
desktop/phone browser checks pass with every API call intercepted. The existing
qualified logging update and restore seals remain valid; firmware bytes are unchanged.

One live request through the PC app received HTTP 200, followed by newer POI-mode
Leaving and Stopped-in-garden reports with no error. The app displays reported
maintenance parking. Physical destination has not been independently confirmed.
No PIN was requested.

Sources: [current public API schema](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml)
(SHA-256 `401ad1a3cefadadf934403d349388e3e0b5c7283e132eb5bbb9594ff0cf28043`),
and the locally inspected vendor Android `MapperActionsToBff` and normal backend
transport. Private account/resource captures are excluded from publication.
