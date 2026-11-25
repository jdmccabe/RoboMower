# App clock fields

The app preserves raw source numbers in SQLite and exports. These clock fields
have different units and meanings; they must not share an implicit conversion.

| Field | Display rule |
| --- | --- |
| PC `observed_at` and app event times | Offset-aware UTC instants; display using the saved app timezone. |
| Vendor metadata `statusTimestamp` | UTC milliseconds. Replay labels the raw value explicitly. |
| Planner `nextStartTimestamp` and mower `errorCodeTimestamp` | Documented local-clock milliseconds; no PC timezone shift. Zero is a sentinel. |
| Work-area `lastTimeCompleted` / `lastTimeAbandoned` | Documented local-clock seconds; do not interpret as milliseconds. |
| Message `time` | Compatibility display for local-clock seconds or milliseconds, as described below. |

The [official OpenAPI schema](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml)
downloaded November 3, 2026 has SHA-256
`401ad1a3cefadadf934403d349388e3e0b5c7283e132eb5bbb9594ff0cf28043`.
Its message description specifies milliseconds, but its example `1724158848`
represents an August 2024 calendar date when interpreted as seconds. All 50
cached owner messages also have ten-digit times: seconds yield 2026, while
milliseconds yield 1970. This is a documented inconsistency, not a vendor
guarantee that every mower uses seconds.

For messages only, the app accepts seconds or milliseconds that encode a local
calendar date from 2000 through 2100. Those disjoint ranges determine the unit.
Other positive values display as a raw clock with unknown units and do not
match a calendar date filter. Missing/nonfinite values remain unreported.
This bounded inference prevents an unset or unusual clock becoming a confident
1970 date. It is not an absolute UTC event time or a measured GPS fix time.

Message history, diagnostic replay and fault-map filters use the same helper.
Planner values retain their separate documented millisecond handling. Older
diagnostic v1 exports remain readable because their raw numbers are unchanged.
No attempt is made to align mower messages with PC events by an invented offset.

Regression evidence: the original helper displayed a seconds message as
`1970-01-21`; the new contract tests first failed, then passed for both units,
invalid values and inclusive fault-date filtering. One vendor-example test
initially contained a hand-calculated expected time; that fixture was corrected
using Python's UTC conversion before the final pass.
