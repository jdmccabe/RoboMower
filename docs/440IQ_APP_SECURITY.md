# Public security, GeoFence, name and clock report

**Settings & security → Mower security and clock** displays a saved, mower-bound
snapshot. **Read nearby security** starts one public Bluetooth read from the PC.
Opening or polling the page reads the PC cache only. A paired phone can view
the saved report; the nearby reader remains a PC control.

This implements the reading portion of the planned security and general
settings features. PIN policy, alarm, GeoFence, name and clock edits remain
unimplemented. Owner execution of this new report is **unrun**; schema, decoder,
API and browser checks use exact local metadata and simulated reports.

## Exact public protocol

The fixed [reader](../firmware-research/capture_security.py) first checks the
expected mower serial and exact Main `40.16_Main-App-P21NA_112.3` using public
identity queries 96/0 and 4698/10. It then reads these nine no-argument getters:

| Getter | Operation | Output |
| --- | --- | --- |
| TheftProtection.GetAllSettings | 4736/22 | PIN after STOP, motion alarm, STOP alarm, alarm duration |
| TheftProtection.GetAllStatus | 4736/21 | Three alarm states, security error code, alarm status |
| GeoFence.GetAllSettings | 4734/13 | Availability, enabled, center-settable flag, raw radius, longitude, latitude |
| GeoFence.GetRadius | 4734/10 | Radius in metres |
| GeoFence.GetState | 4734/100 | GeoFence state |
| GeoFence.GetStatus | 4734/9 | GeoFence status |
| Calendar.GetTime | 4690/2 | Four-byte clock value |
| System.GetUserMowerName | 4698/3 | Fixed 21-unit UTF-16 name |
| Authentication.GetBlockedTime | 4664/2 | Remaining login block, seconds; zero means unblocked at that read |

The frozen [schema](../firmware-research/security_schema.json) records output
widths, units, enums, ranges, coordinate scale and builtin codec provenance.
Its SHA-256 is
`040f3d0949cfcb3dc5c6eda880a4955ebe8bca73393849d9db2190dd514dc0db`.
The original exact-version metadata SHA-256 is
`02854e2f6a71734f86e19d0a6849434e6bc3e3fe7ef35f8717ed7166df9753b6`.
The original private metadata and decompiled SDK are not distributed.

The wire allowlist permits only these getters, the two identity queries and
link setup/close. It rejects PIN submission, security-code retrieval, setters,
motion and firmware commands. The complete capture has a 45-second deadline
and is not automatically retried. Each response retains its own PC acquisition
window and result. Transport correlation uses the existing transaction-aware
session rather than a fixed transaction ID.

Offline audit, without contacting hardware:

```powershell
.\firmware-research\tools\ble-venv\Scripts\python.exe -B .\firmware-research\capture_security.py --check-model
```

`--check-model` additionally audits private metadata and codec source hashes
when those inputs exist. Normal offline schema validation needs neither them
nor the mower. Live execution requires explicit `--execute`, configured
Bluetooth address and expected serial; the app supplies these from its existing
nearby configuration.

## Value interpretation

- `StopProtectionEnabled` is the native preference for requiring a PIN after
  physical STOP. It does not establish the policy for every other PIN prompt.
- GeoFence state **0 means inside**, while GeoFence status **0 means outside**.
  They are separate getters with separate enum tables and observation times.
- GeoFence coordinates are signed **tenths of a microdegree**: divide the raw
  integer by **10,000,000**. For example, `-895012345` becomes `-89.5012345°`.
  Latitude outside ±90° or longitude outside ±180° stays visible as out of
  range. A center-settable flag does not prove a center has been configured;
  zero coordinates remain reported values. This report adds no map marker.
- `GeoFence.GetRadius` declares metres and range 100–5000. The all-settings
  radius declares only an unqualified uint16. Both are preserved; its raw field
  is not silently assigned metres or substituted for a failed typed getter.
- Alarm duration declares seconds and range 60–600. Values outside a declared
  range are shown with that condition rather than silently clamped.
- The vendor wire parser treats `tUnixTime` as four little-endian unsigned
  bytes. Its SDK date helpers use differing local/UTC epoch constructions, so
  timezone semantics remain **unverified**. The app shows literal calendar
  fields calculated from the reported seconds and keeps the raw integer. Zero
  remains `1970-01-01 00:00:00`; it is not converted to a missing reading.
  PC capture times use the app display timezone independently. No clock is set.
- The name is exactly **42 bytes**, decoded as strict UTF-16LE up to an aligned
  NUL. Unicode and surrogate pairs are preserved. Empty name, failed getter,
  malformed byte length and invalid UTF-16 remain distinct outcomes. No ASCII
  fallback discards non-English characters.
- Unknown enum values remain numeric. Failed getters remain unavailable rather
  than becoming false, zero or an empty name.

## Cache, API and qualification

GET `/api/native-security?expected_mower_id=…` reads only the cache. POST
`/api/native-security/read` accepts only `{"expected_mower_id":"…"}` and uses
the existing shared nearby lock and fixed reader subprocess. It accepts no PIN
or operation supplied by a caller. Both account identity and mower serial are
checked again before saving a completed read. A changed mower, invalid schema,
malformed result or failed capture retains the previous report. Older captures
cannot replace newer ones. Raw captures stay under
`app/private/security/captures`; validated per-mower reports use the existing
checksummed private cache. The phone listener allows cached GET and rejects
the read POST.

Reports distinguish recent reads, saved reads older than 90 seconds and a
future PC capture clock. Freshness expires in an open browser. Failed reads
leave the last valid sample visible alongside the error. No read runs merely
because the page, service, phone or cache timer starts.

See [qualification evidence](verification/security-report-2026-11-11.json).
Actual mower output, the device clock's timezone meaning and Android device
behavior still require live checks. No owner security setting was changed by
this implementation or its tests.
