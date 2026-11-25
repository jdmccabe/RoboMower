# Blade-use counter reset

**Mower & maintenance → Blade-use counter** shows the reported seconds since
the last reset, also formatted as hours. Prepare counter reset opens a separate
confirmation. The user must confirm that the cutting blades were changed.
Cancel sends nothing. The maintenance log remains a separate owner record.

The control requires a live account, reported online state, positive finite
counter and a paused/stopped/restricted mower with charging, parked or
stopped-in-garden activity. Missing counter values are unavailable; zero cannot
be reset again. A refreshed counter or selected mower change clears the draft
confirmation. The backend reads fresh status and requires the exact counter
value shown before sending anything.

The fixed operation is:

```text
POST /mowers/{account-selected-id}/statistics/resetCuttingBladeUsageTime
No request body
```

It is documented in the
[official cloud specification](https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml),
November 3 download SHA-256
`401ad1a3cefadadf934403d349388e3e0b5c7283e132eb5bbb9594ff0cf28043`.
The app accepts no caller-supplied URL or method. Parameters are only
`expected_seconds` and the literal `confirm_blades_changed: true`, through the
existing selected-mower command endpoint.

The persisted command request ID prevents duplicate submissions across service
restarts. An uncertain transport result is retained without retry. Check status
reads the counter without resending a reset. HTTP 202 means accepted by
Husqvarna. Verification requires a newer vendor metadata timestamp and a valid
zero counter; unchanged timestamps or missing counters remain unknown.

Contract and isolated browser tests passed for the exact route/body,
confirmation, stale counter, unavailable/invalid counter, offline/running
state, changed confirmation, single submission, service-reopen deduplication,
uncertain outcome and newer readback. **No owner counter reset was sent.**
Actual mower support and successful counter execution remain unqualified until
the owner next changes blades and uses the control. Opening the owner screen
for display verification blocks every non-GET app request.
