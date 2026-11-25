# Automower Connect starter

This is the supported cloud-integration path for your Husqvarna 440iQ.
Your Python code runs on your computer and calls Husqvarna's service. The public
API exposes commands and settings; it does not expose firmware upload, custom
navigation algorithms, motor control, or replacement of onboard software.

## Ready locally

Python 3.14 is installed on this computer. `.venv` is set up. There are no
third-party dependencies. From PowerShell:

```powershell
cd F:\repos\RoboMower\connect
.\.venv\Scripts\python.exe automower.py --help
.\.venv\Scripts\python.exe -m unittest -v
# Fully offline command previews:
.\.venv\Scripts\python.exe automower.py action MOWER_ID Park --minutes 120
.\.venv\Scripts\python.exe automower.py work-area-height MOWER_ID 123 50
.\.venv\Scripts\python.exe custom_rule.py MOWER_ID --raining
```

To rebuild the environment: `python -m venv .venv`.

To preserve every read-only mower resource and map type exposed by the public API:

```powershell
.\.venv\Scripts\python.exe backup_mower.py MOWER_ID
```

Backups are written under ignored `private/backups/` and include SHA-256 hashes.
They can contain exact lawn geometry, position history and serial information.
The API has no map-upload or full-restore endpoint, so these files are evidence
and reconstruction aids rather than an importable restore package.

Verify a backup without contacting Husqvarna:

```powershell
.\.venv\Scripts\python.exe verify_backup.py .\private\backups\BACKUP_TIMESTAMP
```

To capture intermittent planner restrictions without recording GPS positions or
serial numbers, run the read-only monitor. This example samples every minute for
one hour:

```powershell
.\.venv\Scripts\python.exe monitor_mower.py MOWER_ID --samples 60 --interval 60
```

Logs are written under ignored `private/diagnostics/`.

## Connect your account

1. In [My Applications](https://developer.husqvarnagroup.cloud/applications), create
   `RoboMower 440iQ`. Description: personal local Python integration. The form's
   default `http://localhost` redirect is fine; this personal client uses the
   client-credentials grant and does not run an OAuth callback server.
2. Connect **Authentication API** and **Automower Connect API** to that application.
3. Use the same Husqvarna account that has the 440iQ paired in the phone app.
4. Run the command below and enter the application key and secret at the prompts.
   Do not paste credentials into chat or source files.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run.ps1 list
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run.ps1 status MOWER_ID
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run.ps1 work-areas MOWER_ID
```

The launcher supplies credentials only to the child process and restores the
previous environment afterward. Tokens stay in memory, are reused until near
expiry, and are revoked on CLI exit. Existing `HUSQVARNA_CLIENT_ID` and
`HUSQVARNA_CLIENT_SECRET` environment variables also work. No secrets are stored.

`list` omits serial numbers and positions. Full `status` can contain location,
serial numbers and other private data. Keep any saved responses under ignored
`private/`; do not commit them.

## Make adjustments

All write commands print an offline preview by default. Replace IDs with values
returned by your account. Add `--apply` to send a deliberate live change:

```powershell
# Preview a pause:
.\.venv\Scripts\python.exe automower.py action MOWER_ID Pause
# Send that pause, after inspecting the preview:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run.ps1 action MOWER_ID Pause --apply
# Work-area cutting height: percent of the mower's supported height range.
.\.venv\Scripts\python.exe automower.py work-area-height MOWER_ID AREA_ID 50
```

Actions included: Pause, Park (minutes), ParkUntilNextSchedule,
ParkUntilFurtherNotice, ResumeSchedule, Start (minutes). Park sends the mower
home; Start and ResumeSchedule may initiate movement/cutting. Cloud pause is not
an emergency stop. Use the mower's physical controls for that.

Work-area height uses PATCH and a 0–100 percentage. The generic `height` command
uses levels 1–9 and refuses mowers advertising work areas. These values are not
millimetres. A capability flag does not guarantee every setting is supported;
the service can still reject a model-specific request.

Before writes the client reads the selected mower, checks applicable capabilities,
and verifies the selected work area exists. HTTP 202 means queued/accepted, not
executed. Read status again and verify in the phone app. Failed writes are never
automatically retried because a network failure may follow an accepted command.

## Write your own upgrades

Start with `custom_rule.py`: it converts a rain observation into a proposed timed
park. Replace the condition with your own logic. `Client.mower()` reads current
data; `action_plan()` and `height_plan()` construct previewable requests;
`Client.apply(plan)` checks and sends a plan. Always call `Client.close()` in a
finally block. The example itself never commands the mower.

The checked-in `reference/automower-openapi.yml` is the full official specification.
It also describes schedules, headlights, profiles, work-area orientation, zone
enable/disable and SVG map downloads. Those additional operations are reference
material, not implemented CLI commands. Map editing/upload and arbitrary onboard
code execution are not exposed by this specification. Model-specific support
must be established from the actual mower's responses.

For continuous automation, prefer Husqvarna's WebSocket events over frequent
polling; this starter is a one-shot CLI and does not implement a background service
or WebSocket reconnection. Add those only when a concrete automation needs them.

## Verified documentation and limits

Inspected 2026-09-10 (America/Chicago), 2026-09-11 UTC:

- [Official OpenAPI](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml)
- [API README](https://developer.husqvarnagroup.cloud/apis/automower-connect-api?tab=readme)
- [Authentication](https://developer.husqvarnagroup.cloud/apis/authentication-api?tab=readme)
- [WebSocket documentation](https://developer.husqvarnagroup.cloud/apis/automower-connect-api?tab=websocket)

The live README lists 21,000 requests/week/application key and 120 requests/minute.
The client spaces API calls by at least one second within one process; it does not
enforce the shared weekly quota across applications/processes. Authentication
permits at most 3 tokens per user/client. More than 10 invalid login attempts in
5 minutes can lock the account for 30 minutes. Fix credentials instead of retrying.

Local tests use fake transport and never contact a mower. Live authentication and
the read-only mower listing passed on 2026-09-11 UTC using RoboMower 440iQ, with
both Authentication API and Automower Connect API connected. The service returned
Husqvarna Automower 440 iQ and advertised headlights, work areas, position,
error confirmation and stay-out zones. A `ResumeSchedule` and one finite 30-minute
`Start` request were accepted by the API. Each briefly reached `IN_OPERATION` and
then returned to `STOPPED`; the API defines that state as requiring local manual
action. No schedules, work areas, stay-out zones, profiles or settings were changed.
Test tokens were revoked on exit.
