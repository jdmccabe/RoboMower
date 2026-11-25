# Battery and subsystem health

Open **Mower & maintenance → Battery and subsystem health** for the last saved
public Bluetooth report. **Read nearby health** starts one bounded read from
the PC. A paired phone can view the cache. Opening or polling the page does not
contact the mower.

Charge, health and battery-life percentages remain separate firmware fields.
The app also shows voltage, signed current, battery temperature, charging
state, cycle count, battery-data readiness, system temperature,
temperature-data readiness and the orientation sensor's reported OK flag.
Failed getters stay **Unavailable**. Values outside a metadata-defined range
are preserved and marked **Out of range**. No capacity test or system-wide
pass/fail verdict is inferred.

**View reported board versions** opens [Firmware inventory](440IQ_APP_FIRMWARE.md).
Start requirements remain on Recovery; see
[manual-action investigation](440IQ_MANUAL_ACTION_AND_RECOVERY.md).

## Public protocol

The frozen [health schema](../firmware-research/health_schema.json) is checked
against exact Main 112.3 metadata, including public permission, no arguments,
output widths, signedness, units and declared ranges.

| Public getter | Operation | Outputs |
| --- | --- | --- |
| Battery.GetBatteryStatus | 4106/11 | Charge, health, voltage, current, temperature, charging, battery life |
| Battery.GetBatteryNbrChargingCycles | 4106/10 | Charging cycles |
| Battery.IsReady | 4106/25 | Battery-data readiness |
| Temperature.GetTemperature | 4272/0 | System temperature, in tenths of a degree Celsius |
| Temperature.IsReady | 4272/2 | Temperature-data readiness |
| Orientation.IsSensorOk | 4958/4 | Reported orientation-sensor OK flag |

The reader checks the account-associated serial with 4698/10 and exact Main
version with 96/0 before these six getters. The wire guard rejects other
operations and getter arguments. No PIN, service login, setting, motion,
refresh, clear-error or firmware request is sent.

The capture deadline is 45 seconds; the subprocess deadline is 70 seconds.
The reader shares the nearby-reader lock. Failure retains the previous report
and triggers no retry. Raw captures remain private under
`app/private/health/captures`. Cached reports are bound to mower ID and serial
and protected by a checksum. Each field retains its successful getter time.
Freshness expires after 90 seconds from the oldest successful getter.

`GET /api/native-health?expected_mower_id=...` reads the cache. PC-only
`POST /api/native-health/read` accepts only `expected_mower_id`. The existing
service launcher check at `/api/health` remains separate.

## Units and owner verification

The shared scalar validator previously treated only `sint32` as signed. A
regression reproduced rejection of valid negative `sint16` readings. The fix
applies signed bounds according to the declared type and width. Independent
motion telemetry already used a separate correct signed decoder.

System temperature is declared in **decidegree Celsius**. Raw `102` displays as
`10.2 °C`; the API retains `raw_value=102` and the original unit. Battery
temperature already uses whole degrees Celsius. Current keeps its reported
sign without inferring a charging direction.

The November 10 owner capture verified all six getters and 12 fields with the
expected serial and Main 112.3. It reported 44% charge, 463 cycles, 18,204 mV,
−399 mA, battery temperature 7°C and system temperature 10.2°C. Battery and
temperature data were ready; the orientation sensor reported OK. The health
field was 0% while the separate battery-life field was 90%. This discrepancy
is preserved; its relationship to measured capacity is unqualified.

No owner manual action, PIN or Pico was needed. These were stationary readings,
not mowing, charging or fault-recovery tests.

## Remaining limits

`Battery.GetErrorStatus` references `tUnixTime`, absent from this extracted
model's type definitions. Its packet layout is unqualified; this reader does
not send or decode it. The displayed observations do not explain the
intermittent start lockup. Actual Android execution needs a phone-device test.
