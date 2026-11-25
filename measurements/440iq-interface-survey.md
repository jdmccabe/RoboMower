# 440iQ interface survey worksheet

Do not energize an unknown connector. Remove the battery before continuity or
resistance measurements. Add photographs under `measurements/photos/` using a
stable name such as `C01-overview.jpg`, `C01-face.jpg`, and `C01-wires.jpg`.

## Unit identity and stock baseline

| Field | Value |
| --- | --- |
| Model / product number | |
| Serial number | |
| Purchase date / warranty status | |
| Mower firmware | |
| EPOS/reference-station firmware | |
| Battery part / label / date | |
| Stock runtime / charge time | |
| Stock no-load / mowing current | |
| Stock cutter RPM / stop time | |
| Stock wheel speed / stopping distance | |
| Stock docking success sample | |

## Connector inventory

| ID | From / to | OEM part labels | Housing manufacturer / series | Cavities | Wire colors / gauges | Keying / latch | Photo IDs | Status |
| --- | --- | --- | --- | ---: | --- | --- | --- | --- |
| C01 | Battery | | | | | | | unknown |
| C02 | Charge contacts | | | | | | | unknown |
| C03 | Left wheel motor | | | | | | | unknown |
| C04 | Right wheel motor | | | | | | | unknown |
| C05 | Cutter motor | | | | | | | unknown |
| C06 | Height actuator | | | | | | | unknown |
| C07 | Stop / console | | | | | | | unknown |
| C08 | Lift / collision | | | | | | | unknown |

## Pin map

Create one row per cavity, including unused cavities. Never use wire color as
the sole evidence.

| Connector | Cavity | Wire color / gauge | Continuity destination | Voltage off/on | Waveform / frequency | Inferred function | Evidence / confidence |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| | | | | | | | |

## Battery and charging

| Measurement | Result | Instrument / conditions |
| --- | --- | --- |
| Pack open-circuit voltage, state of charge | | |
| Maximum observed/full voltage | | |
| Main polarity confirmed twice | | |
| Extra pins and idle behavior | | |
| BMS load without OEM handshake | | |
| Thermistor type/value | | |
| BMS cutoff / reset behavior | | |
| Charge-contact polarity | | |
| Dock voltage before contact | | |
| Dock voltage after contact | | |
| OEM charge CC/CV profile | | |
| Peak/steady charge current | | |
| Contact/wire temperature rise | | |

## Motors and feedback

| Motor | Brushed / BLDC | Phases / resistance | Hall supply / sequence | Pole pairs | Encoder counts/output rev | Gear ratio | No-load current | Peak/loaded current | Direction | Temp limit |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| Left wheel | | | | | | | | | | |
| Right wheel | | | | | | | | | | |
| Cutter | | | | | | n/a | | | | |
| Height | | | | | | | | | | |

## Safety and auxiliary signals

| Function | Physical device | Normal state | Active state | Broken-wire state | Voltage / protocol | Can be fail-safe NC? | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Stop | | | | | | | |
| Lift | | | | | | | |
| Tilt | | | | | | | |
| Left collision | | | | | | | |
| Right collision | | | | | | | |
| Rain | | | | | | | |
| Docked | | | | | | | |

## Mechanical envelope and environment

| Item | Result |
| --- | --- |
| Existing board/tray envelope (L x W x H) | |
| Existing boss coordinates / thread | |
| Minimum wire bend radius / connector service space | |
| GNSS antenna candidate location and sky mask | |
| CM4 antenna candidate location | |
| Water entry/drain paths | |
| Stock airflow / fan behavior | |
| Maximum stock internal temperature | |
| Universal/xCore/xESC predicted temperature | |

## Phase 1 decision

- [ ] Battery is 5S-compatible and works safely with its BMS retained.
- [ ] Charging contacts/base can be reused without proprietary control, or a
      separate reversible charging solution is defined.
- [ ] Both wheel motors expose usable feedback.
- [ ] All three motor currents fit the exact xESC revision with margin.
- [ ] A finite cutter RPM limit and independent interlock are possible.
- [ ] Fail-safe stop/lift/tilt/collision inputs are available.
- [ ] Electronics, antennas, cooling, and sealing fit without drilling/cutting.
- [ ] OpenMower maintainer/vendor reviewed this evidence.

Decision: **do not purchase / proceed / stop**

Reviewer and date:

