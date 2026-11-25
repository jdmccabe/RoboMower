# Nearby mowing and accessory settings

The companion's **Mower & maintenance → Nearby mowing and accessory settings**
panel displays a dated snapshot. **Read nearby settings** starts one fixed
public Bluetooth capture from the PC. Seven PC editing controls cover lighting,
automatic timer, ECO, mower-house configuration and spot sensitivity. The six
operator-only controls use the owner PIN, with optional Windows-encrypted PIN
storage. A paired phone can view the saved report. The owner spot-sensitivity
write/restore passed; actual operator login/writes and mowing-effect tests
remain pending.

## Fixed public snapshot

[`capture_native_settings.py`](../firmware-research/capture_native_settings.py)
reads five no-argument public getters on exact Main
`40.16_Main-App-P21NA_112.3`, after checking the expected mower serial and Main
version. The frozen [schema](../firmware-research/native_settings_schema.json)
records output widths, enum values and their original descriptions.

| Getter | Operation | Values |
| --- | --- | --- |
| Headlights.GetAllSettings | 4722/5 | Availability, error flashing, lighting scheme |
| Autotimer.GetAllSettings | 4460/8 | Availability, enabled, sensitivity |
| SpotCutting.GetAllSettings | 4710/5 | Enabled, sensitivity, availability |
| ChargingStation.GetEcoModeEnabled | 4692/6 | ECO enabled |
| ChargingStation.GetMowerHouseInstalled | 4692/4 | Mower-house configured |

Each output keeps its result, PC receipt time, raw value and enum key. Lighting
scheme zero is **Always ON**, not false/off. Enum keys loaded from JSON are
converted to integer lookup keys before wire decoding. Unknown numeric codes
remain numeric with `UNKNOWN_NATIVE_VALUE`; they are not coerced to an option.

The wire guard permits only these five getters and the two public identity
queries. It rejects setter, authentication and FOTA requests and getter
arguments. The capture deadline is 45 seconds. Private raw captures remain
under `app/private/native-settings/captures`. Failed captures are not retried.

## Owner baseline, November 10

All five getters succeeded with the expected serial and Main 112.3:

| Reported setting | Value |
| --- | --- |
| Headlights available | Yes |
| Lighting scheme | Always ON (0) |
| Error flashing | Enabled |
| Automatic timer available / enabled | Yes / Yes |
| Automatic timer sensitivity | Medium (2) |
| Automatic spot cutting available / enabled | Yes / No |
| Automatic spot sensitivity | Medium (2) |
| Charging-station ECO | Enabled |
| Mower-house configured | Yes |

Availability and stored values are firmware reports. Their effect during
mowing has not been tested here. The metadata calls these options `Autotimer`
and `SpotCutting`; equivalence to other consumer-app labels is not assumed.
No settings, authentication state, firmware or motion command was changed.
No owner action or PIN was required.

## Companion cache and display

The app checks mower ID and serial before accepting a capture. A checksum
protects the cached record. Opening the screen only reads the PC cache. Failed
captures keep the previous report. Stored settings and reported availability
remain separate; an unavailable feature can still have a stored enabled flag.
Unknown enum codes stay visible and are not coerced to a known choice.

`GET /api/native-settings?expected_mower_id=...` returns the cache. PC-only
`POST /api/native-settings/read` accepts only `expected_mower_id`. There is no
setting-write or PIN parameter on this snapshot endpoint. The reader shares the
existing nearby lock and has a 70-second subprocess deadline. Recency expires
after 90 seconds from the oldest successful getter. Each group shows its read
time. A delayed cache response cannot overwrite a newer explicit read.

Health and settings use the same fixed-read process, cache-integrity checks and
browser request lifecycle. The health record format and rendered owner values
were preserved when extracting these shared helpers; its physical capture
script and wire schema are unchanged.

## Control work still required

Six operator controls now have fixed schemas, strict enum/boolean checks,
fresh preflight, single submission and explicit readback. Their actual owner
login and physical writes remain unqualified. Further controls still need
their own bounded contracts and tests. Headlight, automatic-timer and charging-
station setters use normal owner authentication. The metadata permits spot
writes publicly; that permission alone is not physical write qualification.

Any operator adapter must use the ordinary owner PIN, retain current transaction
IDs, redact credential-bearing frames and make no automatic PIN retry. Do not
call the legacy `ble_operator_check.OperatorSession.check`: it also triggers
a FOTA check, and its secret request path bypasses current transaction-ID
allocation. A new adapter must remain limited to the chosen setting and logout.

## Dormant sensitivity write/read/restore

[`spot_sensitivity_probe.py`](../firmware-research/spot_sensitivity_probe.py)
qualifies one fixed public configuration change. Its
[frozen contract](../firmware-research/spot_sensitivity_test_schema.json) covers
`MowerApp.GetState` (4586/2), `SpotCutting.GetAllSettings` (4710/5) and
`SpotCutting.SetSensitivity` (4710/4). Exact Main version and serial are checked
first. Every write requires a fresh Stopped state (2), spot availability true,
automatic spot cutting disabled, and the expected current sensitivity.

The only allowed sequence is Medium (2) → High (3) → Medium (2). Each write is
armed once and uses the current protocol transaction ID. Observations expire
after five seconds. Other setters, authentication, motion and update requests
are rejected. The driver defaults to offline validation; `--execute` is
required for hardware. Its deadline is 60 seconds. Intent and baseline data are
saved privately before submission under
`app/private/native-settings/write-tests`.

The November 10 owner test passed. The observed sensitivities were **2, 3, 2**;
all three snapshots reported Stopped, spot available and automatic spot cutting
disabled. Both setter replies succeeded, with distinct transaction IDs 5 and 8.
The original configuration was restored and read back. No PIN, authentication,
Pico, manual STOP/wake action or motion command was needed.

An uncertain reply is followed by observation, never an automatic setter retry.
Restore is permitted only after the probe value and required dormant state are
observed. If those conditions cannot be confirmed, the driver stops with its
private evidence. A rejected or unchanged probe is not counted as qualification.

This qualifies that owner mower and ordinary setter/readback path. Other enum
values, other setting methods, stock images on other mowers, reboot persistence
and mowing effects are unrun. This earlier probe did not qualify an app endpoint,
operator login or firmware installation, and did not fix the start lockup.

## App spot-sensitivity editor

The PC editor offers the five declared values, **Very low (0)** through
**Very high (4)**. Zero is a valid enum value. Changing sensitivity does not
enable automatic spot cutting; its enabled flag stays visible alongside it.
The editor reads the mower before submitting, checks the exact serial/Main
version, availability, reviewed sensitivity and reviewed enabled flag, then
sends at most one `SpotCutting.SetSensitivity` (4710/4) request. It reads all
five settings again afterward. The target spot getter is read last before
submission and expires after five seconds. Mower state is recorded as context.
The normal editor accepts the declared configuration values and enabled states;
it does not inherit the separate dormant probe's Stopped/disabled restriction.

If the mower's current configuration differs from what the user reviewed, no
write is sent and the fresh snapshot replaces the draft. If the desired value
is already stored, no setter is needed. No authentication or owner PIN is
required by this public method. The other authenticated controls remain pending.

The fixed PC-only request is:

```http
POST /api/native-settings/spot-sensitivity
Content-Type: application/json

{
  "request_id": "<new UUID>",
  "expected_mower_id": "<selected account mower ID>",
  "expected_value": 2,
  "expected_enabled": false,
  "value": 3
}
```

The body accepts only those fields. Sensitivities must be integer enum values;
the flag must be a boolean. There is no arbitrary RPC, operation ID, PIN or
firmware payload. The server binds a durable command to its request UUID,
selected mower and exact parameters before starting the worker. Repeating the
same UUID returns its saved result and never invokes the setter again. Reusing
it with different parameters is rejected. Native reads and writes share one
Bluetooth lock; account/selection changes cannot interrupt the selected target.

Delivery and observation remain separate. **Accepted** means an acknowledgement
arrived. **Value verified** means the reported stored sensitivity matches the
request. A missing acknowledgement remains **Uncertain**, even if a later read
finds the requested value. A malformed result after a possible submission is
also uncertain. No failed or uncertain setter is automatically retried.
The editor requires a fresh read before another edit when readback is missing.
**Check reported setting** calls only:

```http
POST /api/native-settings/spot-sensitivity/<request UUID>/verify
Content-Type: application/json

{"expected_mower_id": "<selected account mower ID>"}
```

That route runs the existing public five-getter capture and never resubmits.
Background workspace/cache responses cannot overwrite a newer action or read.
Phone access can display the saved result but cannot call either PC edit route.
Private worker records use `app/private/native-settings/changes/change-<UUID>.json`.
The worker, server and browser deadlines are 60, 80 and 105 seconds respectively.
The CLI defaults to offline validation and requires `--execute` for hardware.

### Owner qualification

The November 10 app-bridge test verified **Medium → High → Medium** with a fresh
Stopped state and disabled automatic spot cutting required by an extra internal
qualification guard on both calls. Each call used a new UUID, one setter and
15 distinct transaction IDs within its own Bluetooth session. Both setter
replies succeeded, both readbacks matched, and all five reported settings
matched the original snapshot after restore. The final report was saved in the
app cache. No PIN, Pico, manual action, cloud login, motion or firmware request
was used. The owner observation database was unchanged.

This physically qualifies the production writer/bridge for that owner mower
and dormant 2/3 values. API ledger/error handling and browser editing were
tested with isolated fixtures; this was not an owner browser-click execution.
Other enum values and active/enabled modes have wire/fixture coverage only.
Mowing effects, reboot persistence, Android execution, other mowers and other
native setting writes remain unrun. The current complete flash hash was not
measured. See the [app qualification](verification/native-spot-edit-2026-11-10.json).

## Ordinary owner-login check

[`owner_operator_session.py`](../firmware-research/owner_operator_session.py)
replaces the legacy helper for a narrow login-only diagnostic. Its frozen
[contract](../firmware-research/owner_operator_schema.json) is audited against
the original exact-version metadata. Only identity reads and these four normal
authentication methods are permitted:

| Method | Operation | Contract |
| --- | --- | --- |
| Authentication.GetLoginLevel | 4664/0 | No input; uint8 enum |
| Authentication.GetRemainingLoginAttempts | 4664/22 | No input; four uint32 counters |
| Authentication.EnterOperatorPin | 4664/4 | One uint16 PIN; no output |
| Authentication.Logout | 4664/15 | No input/output; logs out this link |

[`check_owner_operator.py`](../firmware-research/check_owner_operator.py)
defaults to offline validation. With `--execute --preflight-only`, it reads the
exact mower identity, current login level and counters without submitting a PIN
or logout. The November 10 owner read passed: Main 112.3, level **None (0)**,
operator-PIN counter **5**, four distinct public RPC transactions. No owner
action or PIN was needed. This is a dated readiness observation, not a login
qualification or a permanently valid attempt allowance.

For the full diagnostic, the driver accepts four ASCII digits only through
stdin. It rereads identity, level and counters. Login requires level None and
a fresh positive operator-PIN counter; the metadata says zero means the next
failed attempt can block login. A single PIN frame uses the current nonzero
transaction ID, not the legacy constant marker. A reply from an earlier
transaction cannot complete it. Success requires ordinary Operator level (1),
then a single logout and a return to None. Rejection, timeout or an unexpected
level never causes a PIN retry. Logout is attempted after any submitted login.

PIN frames are replaced by an operation/transaction marker in saved transport
reports. Raw inbound chunks are not retained by this session. Error reports
keep an exception type and fixed phase, not transport exception text. The PIN
is not an argument, environment variable, saved credential or report field.
The driver records only identity, counters, access levels and outcomes under
`app/private/owner-operator/captures`. It has a 55-second deadline. No service or
advanced credentials, setting, update, file or motion operations are allowed.

[`owner_operator_pin_form.py`](../firmware-research/owner_operator_pin_form.py)
reuses the existing masked loopback form with a separate body token, exact Host
and field checks, one-use state and a 12-hour expiry. Its prepared target
pins the serial/address, Main version, schema and helper hashes. It launches
only this fixed check through a stdin pipe. A 202 response means submitted,
not a successful mower login. The PC app service and its automations need not
run. Thirteen isolated tests cover the transport, driver and form; actual
owner login/logout is still pending PIN entry.

## Fixed operator-setting worker

[`change_operator_setting.py`](../firmware-research/change_operator_setting.py)
has an offline-tested workflow for six scalar settings. The PC app integrates
these controls, while physical operator-write qualification remains pending:

| Setting ID | Setter | Operation | Input |
| --- | --- | --- | --- |
| lighting_scheme | Headlights.SetScheme | 4722/1 | uint8 enum 0–3 |
| error_flashing | Headlights.SetErrorIndicationEnabled | 4722/3 | bool |
| automatic_timer_enabled | Autotimer.SetEnabled | 4460/5 | bool |
| automatic_timer_sensitivity | Autotimer.SetSensitivity | 4460/7 | uint8 enum 0–4 |
| eco_mode | ChargingStation.SetEcoModeEnabled | 4692/5 | bool |
| mower_house | ChargingStation.SetMowerHouseInstalled | 4692/3 | bool |

The frozen [schema](../firmware-research/native_operator_settings_schema.json)
binds each setter to its existing public getter and exact output field,
availability flag, original permissions, primitive width and enum values.
It also pins the owner-auth and public-read schemas. The documented Main state
getter records context. No availability overrides, station pairing/positions,
service mode, advanced/service credentials, firmware or motion commands exist
in the worker allowlist.

The caller supplies one setting ID, a strictly typed reviewed value and desired
value, plus a transient PIN through stdin. Booleans and integers do not coerce
into one another. No operation number, arbitrary payload or PIN command-line
argument is accepted. Before login, the worker checks exact mower identity and
reads all five setting groups. An already-stored desired value or a changed
reviewed value consumes no PIN attempt. After one ordinary owner login and an
Operator-level read, it rereads the settings, checks availability and the
reviewed value again, then arms exactly one selected setter. A configuration
change during login is not overwritten. The target getter is read last and
expires after five seconds. State is context in normal mode; an additional
`--require-stopped` flag is reserved for bounded owner qualification.

After submission the worker reads all five groups again, then attempts one
logout. Missing/rejected setter replies and missing readback remain separate
results. No PIN or setting request is automatically repeated. A valid result
record marked `NATIVE_OPERATOR_EDIT_FINISHED` means the attempt ended; callers
must inspect submission, acknowledgement, readback and logout separately.
PIN/login and setting intents are saved before transmission without the PIN.
Error reports retain exception types rather than credential-bearing text.
Its private records are `app/private/native-settings/operator-changes/change-<UUID>.json`;
an existing UUID path cannot be overwritten or executed again. Execution needs
`--execute`, a configured address/serial, a canonical UUID and the exact stdin
object `{"params":{"setting":"...","expected_value":true,"value":false},"pin":"<four digits>"}`.
The normal default performs offline schema validation only.

Thirteen worker tests and thirteen owner-login/form tests passed with simulated
radio clients and loopback HTTP. Coverage includes all six typed setters,
zero enums, one-shot frames, changed preflight before/after authentication,
ordinary active-state configuration, rejected PIN/setting results, missing
acknowledgements/readbacks, PIN redaction and logout. No new physical request
was sent for the preparation. The original [worker preparation evidence](verification/operator-settings-worker-2026-11-10.json)
covers its earlier standalone state. App integration added a regression check
for the missing write-preparation timestamp, then corrected the worker and
verified actual simulated capture output through the app decoder for all six
fields. Actual operator writes remain pending.

## PC operator controls and remembered PIN

**Owner settings access** supplies a masked, transient PIN for the six operator
controls. Inputs are cleared after submission. **Save PIN on this PC after
verified login** defaults off. It saves only after the same request confirms
ordinary Operator access and a successful logout. The current user's Windows
DPAPI encrypts the PIN with a separate purpose from the cloud login. Both the
encrypted payload and its envelope bind the mower ID, serial and exact Main
version. The status display reads only the envelope; it never decrypts the PIN
just to draw the page. **Forget saved PIN** removes only this mower's box.
No owner PIN has been saved or used in the current hardware qualification.

The PC-only edit route accepts a fixed setting ID and typed values:

```http
POST /api/native-settings/operator-setting
Content-Type: application/json

{
  "request_id": "<new UUID>",
  "expected_mower_id": "<selected account mower ID>",
  "setting": "eco_mode",
  "expected_value": true,
  "value": false,
  "pin": "<four digits, or null to use the saved PIN>",
  "remember_pin": false
}
```

Secrets travel only through the local request and worker stdin. Command history
contains the setting, reviewed value and desired value, plus credential-free
authentication/outcome flags. It never stores the PIN. A durable request UUID
binds the selected mower, kind and parameters before launch. Repeating it
returns history, even if a different PIN is provided, without a second login
or setter. A different payload under the same UUID is rejected. The nearby
lock and account/selection lock are shared with the existing readers.

Missing acknowledgements or malformed post-launch results remain uncertain.
Delivery, reported stored value and logout evidence are separate. A rejected
or unverified saved PIN is forgotten; another request needs a fresh entry.
No PIN or setting retry occurs automatically. **Check reported setting** uses
only the public five-getter capture, preserving the original delivery status:

```http
POST /api/native-settings/operator-setting/<request UUID>/verify
Content-Type: application/json

{"expected_mower_id": "<selected account mower ID>"}
```

`POST /api/native-settings/operator-pin/forget` accepts the same selected-mower
body. Phone access denies both edit/check routes and credential removal. A
phone sees dated cached values and the saved outcome. Editors require known
declared values, availability, nearby configuration and PIN access; an unknown
result requires a fresh read before another edit. Zero enums and false flags
remain distinct values. Unavailable/unknown values remain visible without an
editable substitute.

Private PIN boxes are `app/private/credentials/mower-pins/<mower-ID SHA-256>.dpapi`.
The worker, subprocess and browser operation deadlines are 65, 100 and 130
seconds, with cleanup subject to the subprocess bound. The app/API and browser
checks use isolated fixtures. A fake-PIN Windows DPAPI round trip is verified;
actual owner authentication and operator-setting execution still need the
pending local PIN test and separate qualification. See the
[app evidence](verification/operator-settings-app-2026-11-10.json).
