# Nearby mower connection report

The **Connections** screen now has a separate **Nearby mower connections**
panel. It displays a saved native report and provides one explicit PC read.
Opening the panel and viewing it from a paired phone do not query the mower.
The implementation has metadata, simulated reader, API and browser checks;
its first owner-mower read remains unrun.

These readings are distinct from the PC's Husqvarna account login, the cloud's
reported online status and the PC's Bluetooth link. The panel shows 17 values:

| Group | Fields |
| --- | --- |
| Wi-Fi | Availability, enabled, connected to an access point, signed RSSI in dBm, native owner role, saved-network count and maximum count |
| Automower Connect | Availability, enabled, IoT gateway selection, reported backend connection state and cellular signal percentage |
| Connection totals | Connects, disconnects, user disconnects, uptime and downtime in reported seconds |

RSSI is hidden as **Not connected** when the same capture reports no Wi-Fi
connection; its raw value stays in the tooltip. A zero cellular signal does
not prove a Wi-Fi failure: the native method documents zero when cellular is
unused. Wi-Fi owner codes mean **Operator** or **Reference station**. They do
not identify a debugger, a PC client or UART ownership. Totals are reported
counters, not inferred packet-loss rates or established lifetime statistics.

Unknown enum codes, missing getter results, values outside declared ranges,
stale readings and future PC-clock captures stay explicit. A saved-network
count larger than the reported maximum is flagged. A failed read preserves
the previous complete report, and replacement-mower serial changes invalidate
the read before it can replace that report.

## Fixed protocol

Supported Main is exactly `40.16_Main-App-P21NA_112.3`. The reader first verifies
Main and account-associated serial using public `96/0` and `4698/10`. It then
makes one pass through ten no-argument getters:

| Family | Methods and operation numbers |
| --- | --- |
| Wi-Fi | GetAvailable `5916/0`, GetEnabled `5916/2`, GetNumberOfSavedAccessPoints `5916/7`, GetMaxAccessPoints `5916/8`, IsConnected `5916/17`, GetRssi `5916/20`, GetOwner `5916/52` |
| Automower Connect | GetAllSettings `4738/9`, GetAllStatus `4738/10`, GetConnectionStats `4738/16` |

The captured native metadata declares public login access for all ten. The
schema retains exact widths, signedness, units, numeric ranges and enum labels.
`Wifi.GetRssi` is a signed eight-bit value; interpreting it as unsigned would
turn a normal negative reading into an incorrect positive number.

No scan, subscription, login, setting, network restart, password, SSID, firmware
or motion operation is allowed. The advanced-only `Wifi.GetConnectionInfo`
(`5916/42`) is excluded, so the app does not guess the mower's LAN address.
Wi-Fi package delivery still needs a current router-provided address until
that protected getter is separately qualified. Public status cannot establish
Internet reachability or successful data upload.

The reader uses the existing fixed public capture transport, with a 45-second
capture limit and no retry. Its bridge uses the shared nearby-operation gate
and OS file lease; an active or unresolved firmware job blocks this read.
The PC API is selected-mower-bound:

- GET `/api/native-connectivity?expected_mower_id=…` reads saved data only.
- POST `/api/native-connectivity/read` performs one fixed read. It accepts only
  the selected mower ID. The phone listener rejects this route.

Captures and the checksum-bound latest report live under ignored
`app/private/connectivity/`. They contain no passwords, PINs or network names.
Signed RSSI, unavailable results and permission limits are source-level
findings until the first owner read establishes actual firmware behavior.
See [software qualification](verification/native-connectivity-2026-11-12.json).
