# Reversible open-source conversion plan: Husqvarna Automower 440iQ

Research date: 2026-08-17

## Bottom line

The conversion is technically plausible, but it is **not a supported or
proven 440iQ kit**. No public 440iQ electrical service manual, connector pinout,
motor specification, teardown, or completed OpenMower conversion was found.
OpenMower's compatibility page says that most Husqvarna models are *likely*
compatible and asks users to confirm in Discord. That is not proof for the
440iQ.

The best current architecture is:

1. OpenMower v2 Universal carrier, xCore, and three xESC motor controllers.
2. A Raspberry Pi Compute Module 4 with Wi-Fi and at least 4 GB RAM.
3. A separate u-blox ZED-F9P RTK rover and either an NTRIP service or a second
   receiver used as a local base.
4. A mower-specific, removable adapter loom. Do not cut or modify the factory
   harness.
5. A removable electronics tray and antenna bracket using existing fasteners.
6. An independent, normally-closed safety chain that removes cutter enable
   without depending on Linux or ROS.

The stock main boards, console, radar/EPOS hardware, harnesses, screws, seals,
and brackets should be photographed, labeled, bagged, and stored together.
Do not flash or electrically modify an OEM module. This keeps rollback
practical.

## Why OpenMower v2

OpenMower is the strongest fit because it has an active ROS control stack,
low-level safety firmware, a Universal 5S hardware target, three VESC-compatible
motor interfaces, RTK positioning, current hardware documentation, and a
manufacturable Universal carrier. The 440iQ's nominal 18/18.5 V battery is
consistent with the firmware's 5-cell target, but that alone does not establish
compatibility.

Alternatives were rejected as the primary plan:

- Ardumower Sunray is useful and open, but its own documentation calls it
  experimental and warns that mixing controllers and mower hardware can cause
  damage. It does not provide a verified 440iQ integration.
- owlRobotPlatform is a credible Linux/CAN platform for Sunray, but it still
  needs the same mower reverse engineering and offers less 440iQ-specific
  evidence.
- Designing a controller from scratch would add charger, motor-control,
  real-time safety, EMC, thermal, and software work without solving the missing
  440iQ interface data.

OpenMower v2 is not completely source-reproducible hardware or software. The Universal
carrier's KiCad source and production package are public, and the control
firmware and ROS software are public. A complete production CAD/BOM package for
the current xCore was not found. The OpenMower App and OpenMowerOS repositories
also have no top-level license file, and the public legacy xESC design uses a
non-commercial Creative Commons license. Public source without a license is not
the same as open-source permission. The current purchasing path also depends on
a community vendor. Treat the result as **mostly open and user-modifiable for
personal experimentation**, not as a fully self-fabricatable or wholly
open-source stack. Get the maintainers' licensing clarification before
redistributing a modified App or OS image.

## Known stock 440iQ facts

The Husqvarna owner manual and product data identify:

- 18.0/18.5 V lithium-ion battery, 7.5 Ah on the US product page.
- 28 V DC external power supply and 7 A stock charging current.
- 26 W cutter motor, 2,500 RPM, and 24 cm cutting width.
- Up to 45% slope and an IPX5 product rating.
- EPOS satellite navigation, radar object avoidance, Wi-Fi, Bluetooth, and
  cellular connectivity.
- A battery that can be removed by opening the lower cover and disconnecting
  two battery cables.

The official illustrated parts catalog confirms separately replaceable wiring
assemblies, battery `531293701`, cutter motor `547052901`, two wheel motor
assemblies `547416101`, console `547580901`, and three lower-chassis PCB
assemblies (`547272601`, `546001101`, and `546007101`). It provides no pinouts
or electrical specifications.

## Non-negotiable design rules

1. Never cut the OEM harness, drill the chassis, bypass the battery BMS, or
   flash an OEM board.
2. Use mating connectors and an adapter loom. If a connector cannot be sourced,
   buy a spare OEM wiring assembly and modify only that spare.
3. Use a new removable tray attached to existing bosses. Do not rely on loose
   foam, hook-and-loop tape, or an unsealed printed box for power electronics.
4. Preserve every gasket and sealing strip. Opening and modifying the mower
   means the original IPX5 and product safety certifications can no longer be
   assumed.
5. Keep `enable_mower: false` until all emergency inputs work on the low-level
   controller and the independent cutter interlock has passed testing.
6. Test with the blade disc removed first. Use a current-limited bench supply
   before using the mower battery.
7. Never perform early tests around people, animals, public paths, ponds,
   traffic, or an unfenced drop.

## Architecture

```text
CM4 / OpenMowerOS
  OpenMower ROS + web app
          |
       xCore STM32  <--- hardwired NC stop/lift/tilt/interlock inputs
          |
  Universal carrier (5S power, charger, protected I/O)
       |       |       |
     xESC    xESC    xESC
     left    right   cutter
       \       |       /
        removable adapter loom
                  |
        OEM motors and dry-contact sensors

ZED-F9P rover <--- RTCM corrections from NTRIP or a local F9P base
```

Do not plan to reuse Husqvarna EPOS, radar, cellular, console, or app protocols.
No open protocol documentation was found. Retain those modules only for
rollback.

## Phase 0: preserve a stock baseline

Before opening the mower:

1. Record model, product number, serial number, firmware versions, battery
   health, blade height, and all app settings.
2. Export or screenshot work areas, stay-out zones, schedules, reference
   station placement, and charging-station placement. There is no supported
   way to back up the OEM firmware itself.
3. Run and video a controlled stock test: straight line, both turns, stop/lift,
   slope, cutter start/stop, dock, charge, and one representative work area.
4. Measure stock no-load and mowing current, wheel speed, cutter RPM, stopping
   distance, blade stopping time, charge time, and enclosure temperatures.
5. Photograph every external surface, seal, fastener, label, and cable route.

Completion gate: the mower must still pass the stock test. If it does not, fix
the baseline hardware problem before attributing behavior to software.

## Phase 1: non-destructive mechanical and electrical survey

Disconnect the charging station from mains, remove the battery according to the
owner manual, wait for stored energy to discharge, and use ESD precautions.
Complete `measurements/440iq-interface-survey.md`.

For every connector, record photographs, keying, pitch, cavity count, wire
colors, label, destination, continuity, resting voltage, and signal waveform.
Do not infer polarity from wire color. Identify connectors by manufacturer and
series before buying housings or terminals.

Required measurements:

- Battery: open-circuit voltage, connector polarity, inrush behavior, pack
  identification/communication pins, BMS cutoff behavior, thermistor, and
  whether it can source current without an OEM-board handshake.
- Charge contacts: polarity, isolation, dock voltage before/after contact,
  ground relationship, and whether the stock base supplies a plain 28 V rail
  or requires communication.
- Each wheel motor: DC brushed versus 3-phase BLDC, phase resistance, peak and
  steady current, Hall/encoder supply voltage, waveform, counts per output-shaft
  revolution, gear ratio if discoverable, direction, and connector pinout.
- Cutter: motor type, phase resistance, Hall signals, pole pairs, no-load and
  loaded current, direction, 2,500 RPM baseline, and connector pinout.
- Height actuator: voltage, polarity/control, end-stop behavior, position
  feedback, and current limit.
- Safety inputs: top stop, lift, tilt, collision/joystick assemblies, rain, and
  any dry contacts. Determine which remain safe when a wire is broken.
- Space and thermals: board envelope, tray bosses, GNSS sky view, antenna cable
  route, water paths, airflow, and maximum temperatures.

Use an oscilloscope or logic analyzer with high-impedance probes. Do not inject
signals into an unknown OEM bus. A CAN or UART-looking waveform is evidence to
investigate, not permission to connect a transceiver.

Stop gates:

- Stop if the battery requires an unknown encrypted handshake, cannot retain
  its BMS, or has more than 21.0 V when full.
- Stop if either drive motor has no usable encoder/Hall feedback.
- Stop if measured motor peak current exceeds the selected xESC's documented
  continuous or transient rating with margin.
- Stop if safe GNSS placement or a sealed removable electronics mounting cannot
  be achieved.
- Stop if stock safety switches cannot be reused as fail-safe contacts and no
  removable replacements can be mounted.

Passing the voltage gate only selects the `Universal5S` starting target. It
does not validate the charger, motor controllers, or battery.

## Phase 2: maintainer and vendor confirmation

Before buying the v2 kit, post a concise compatibility packet to the official
OpenMower Discord and message `@Apehaenger`, the purchasing contact named by the
official docs. Include:

- exact 440iQ product and serial family;
- dimensioned internal photographs;
- the completed motor, encoder, battery, charging, and connector table;
- peak/continuous currents and motor pole pairs;
- required 5S charge voltage and desired charge current;
- available volume and mounting-boss coordinates;
- the requirement for xCore + Universal carrier + three xESCs;
- a request for exact included cables, xESC revision/current rating, price,
  lead time, shipping, warranty, and 440iQ experience;
- a request to confirm that the public `Universal5S` firmware matches the
  shipped xCore/carrier revisions.

Do not accept "most Husqvarnas should work" as validation. Require an answer
against the measurements.

## Phase 3: bench-build the open stack

1. Buy the selected hardware in `BOM_AND_SOURCING.md` only after Phase 2.
2. Flash the current OpenMowerOS v2 image to a high-endurance microSD card.
3. Change the default password immediately; configure Wi-Fi country, time zone,
   SSH key, and firewall. Do not expose ROS, MQTT, Dockge, or the web terminal to
   the Internet.
4. Do not deploy the pinned web app unchanged. Its locked dependencies produced
   20 production audit findings (3 critical, 14 high, 3 moderate) on the
   research date. Update and test a private fork or omit the web app and use
   local ROS/MQTT tooling until the dependency audit is clean.
5. Verify the xCore, carrier revision, all three xESCs, and the GNSS receiver on
   the bench.
6. Build the pinned source with `scripts/build-openmower.ps1` and save hashes of
   all firmware and container outputs.
7. Configure the rover and RTK corrections. Verify a stable RTK fix in every
   lawn area before putting electronics in the mower.
8. Configure all three xESCs using VESC Tool from a fused, current-limited bench
   supply. Save and version each motor configuration.
9. Add a 440iQ-specific firmware platform derived from `Universal5S`; do not
   permanently operate with generic defaults.

Required firmware changes after measurement:

- measured full, empty, absolute-minimum, pre-charge, termination, and safe
  charge values for the OEM pack;
- a conservative charge-current ceiling no higher than the verified battery,
  wiring, contacts, supply, carrier, and charger limits;
- measured motor direction, pole pairs, Hall table, current limits, ERPM, and
  thermal limits;
- a finite cutter `GetMowerMaxSafeRpm()` limit. The generic Universal target
  currently returns no firmware cutter-RPM limit; leaving that unchanged is
  unacceptable for the 2,500 RPM 440iQ cutter;
- hard fault behavior for over-speed, encoder loss, controller loss, overcurrent,
  over/under-voltage, and emergency-input disagreement.

The current generic 5S firmware uses 21.0 V full, 16.5 V empty, 15.0 V absolute
minimum, 0.5 A default charge, and 5.0 A maximum charge. The 440iQ's stock charge
rating is 7 A. Do not override the 5 A firmware maximum; measure and tune below
the weakest component's rating. At 0.5 A a 7.5 Ah pack will charge far more
slowly than stock.

## Phase 4: design the reversible integration

### Adapter loom

Create a point-to-point schematic only from the completed survey. It must show:

- every OEM connector and mating part number;
- every OpenMower connector and cavity;
- wire gauge, color, length, terminal, seal, splice prohibition, shielding,
  drain termination, and branch protection;
- separate fused branches for logic, left drive, right drive, cutter, height
  actuator, and accessories where the measured design calls for them;
- a service disconnect and pre-charge/inrush plan;
- no shared high-current return through sensor grounds;
- labels at both ends and a continuity-test table.

Prototype the loom with purchased mating connectors. If a mating housing is
unavailable, modify a separately purchased OEM wiring assembly, never the
original. Potting a bad prototype does not make it reliable; validate first,
then use automotive sealed transitions and strain relief.

### Safety chain

Use normally-closed stop, lift, tilt, and service-interlock contacts so a broken
wire becomes a stop. Feed them to low-level xCore emergency inputs and also use
an independent hardware path that removes cutter-enable or cutter power. The
physical stop must not require the CM4, ROS, MQTT, Wi-Fi, or GPS.

Use two distinct actions:

- motion emergency: commands both wheel controllers to zero and inhibits the
  cutter;
- service isolation: battery removed or a lockable disconnect open while hands
  are under the mower.

The stock top button may be reused only if Phase 1 proves it is a suitable
dry-contact safety input. Otherwise mount a removable rated NC switch without
drilling the shell.

### Tray and enclosure

Model a tray from measured bosses. Use flame-retardant material, metal threaded
inserts, locking fasteners, strain relief, and drip paths. Maintain antenna
separation from motor phase wires and switch-mode power. Provide a removable
external GNSS ground plane/bracket with clear sky view. Do not enclose hot motor
controllers in an unvented printed box.

## Phase 5: staged commissioning

Advance only after each gate passes and keep `enable_mower: false` until stage 5.

1. **Logic only:** xCore/CM4/GNSS, no motors or charger. Exercise every emergency
   input and simulate broken wires.
2. **One motor at a time:** current-limited supply, wheels and blade disc
   removed or mechanically isolated. Validate phase/Hall order and direction at
   low duty cycle.
3. **Drive only:** cutter unplugged, mower supported in a fixture, then a fenced
   flat test area. Calibrate `wheel_distance_m` and `ticks_per_m` by measured
   straight and rotation trials.
4. **Charging:** nonflammable supervised area, independent pack-temperature and
   voltage logging, low current first. Perform CC/CV, termination, recharge,
   contact reversal, power-loss, and thermal tests.
5. **Cutter:** guarded fixture, tachometer, stock disc/blades removed initially.
   Validate direction, current, speed feedback, finite RPM cutoff, and every
   stop path before installing blades.
6. **RTK boundary:** cutter physically disconnected. Map a small fenced area;
   test fix loss, correction loss, bad datum, reboot, Wi-Fi loss, CM4 crash, and
   xCore communication loss.
7. **Supervised mowing:** small flat fenced area, then slope, obstacles, weak
   GNSS, docking, and charging. A person remains at the physical stop.
8. **Reliability:** full property only after the acceptance matrix below. No
   unattended mowing during commissioning.

## Acceptance matrix

All evidence must be from the final hardware, loom, configuration, firmware
hash, and ROS container hash.

| Gate | Minimum evidence |
| --- | --- |
| Rollback | Restore all OEM parts and pass the Phase 0 stock test once before any blade-on open-system test. |
| Emergency inputs | 10/10 actuations each for stop, lift, tilt, collision, broken-wire, CM4 crash, and xCore link loss; cutter and drive remain inhibited. |
| Cutter speed | Tachometer agrees with telemetry over the working range; deliberate overspeed trips the independent limit every time. |
| Blade stop | No slower than the measured stock baseline; record high-speed video and test at hot/cold battery states. |
| Drive odometry | 10 m straight-line and repeated 360-degree tests meet a documented error bound appropriate to the narrowest lawn passage. |
| RTK | Fixed solution and required accuracy throughout every mowable and docking area; all correction/fix-loss tests stop inside the safe boundary. |
| Charge | 20 supervised dock/undock/charge cycles with no reversed polarity, connector heating, BMS trip, overvoltage, or unexpected restart. |
| Thermal | Worst-case slope/cutter/charge runs remain below every component and wire rating with recorded margin. |
| Coverage | 10 complete mow-charge-dock cycles across the full property with no manual rescue, boundary escape, or skipped safety event. |
| Water | Dry inspection and controlled enclosure test with electronics unpowered; no moisture at boards or connectors. Do not claim restored IPX5 certification. |

Any failure resets that gate after the root cause and configuration have changed.

## Rollback procedure

1. Stop all services; open the service disconnect; remove the battery.
2. Photograph the open conversion before removal.
3. Unplug the adapter loom and remove the complete OpenMower tray and external
   antenna bracket. Do not dismantle them in the mower.
4. Inspect OEM connectors for pushed pins, corrosion, heat, or seal damage.
5. Reinstall OEM boards, console, radar/EPOS modules, original harness routing,
   shields, ferrites, fasteners, sealing strip, lower cover, and battery exactly
   from the Phase 0 record. Replace damaged seals rather than reusing them.
6. Perform insulation/polarity checks before connecting the battery.
7. Run the complete stock baseline, reconnect the OEM app/reference station,
   and verify docking/charging before allowing stock mowing.

Rollback is practical only if the original harness was never cut and the shell
was never drilled.

## Expected losses and limitations

- Husqvarna EPOS/reference-station integration, radar obstacle avoidance,
  cellular theft tracking, Automower Connect, console UI, fleet/cloud features,
  firmware updates, and likely automatic cutting-height control will be lost
  unless separately reverse engineered.
- OpenMower documentation still lists obstacle avoidance as incomplete/roadmap
  work. Physical bump/collision switches are required; do not expect radar-like
  behavior.
- GNSS degrades near buildings, walls, heavy tree cover, and under wet foliage.
  RTK corrections also depend on Internet/radio availability and base quality.
- Charging will probably be slower. The generic firmware defaults to 0.5 A and
  caps the Universal target at 5 A, below the mower's stock 7 A rating.
- The stock two-acre/systematic throughput, 45% slope behavior, runtime, and
  docking reliability are not preserved by reusing the chassis.
- ROS Noetic is end-of-life and the current OpenMower ROS stack is still based
  on it. The project has announced ROS 2 migration but the selected source is
  not ROS 2.
- The current web app lockfile has unresolved high/critical dependency audit
  findings. Keep all management services LAN/VPN-only and do not deploy that
  build until the findings are triaged and fixed.
- Modifying the mower can void warranty and invalidates assumptions behind its
  stock safety, EMC, radio, water-ingress, and machinery certifications.
- The project hardware is beta, community-supported, and supplied without a
  normal retail compatibility guarantee.

## Likely implementation problems

1. Proprietary battery/BMS or dock communication prevents reuse.
2. Unknown high-current connector families or unavailable mating halves force
   use of a purchased spare harness.
3. Hall sequence, encoder voltage, motor pole pairs, or gear ratio are not
   exposed in the parts catalog.
4. xESC peak current or regenerative voltage is insufficient for the large
   440iQ wheel assemblies on a steep slope.
5. The cutter's generic firmware path has no finite RPM safety limit until a
   440iQ platform is added.
6. CM4 Wi-Fi and GNSS reception are poor inside the mower; certified external
   Wi-Fi and carefully separated GNSS antennas may be required.
7. The stock 28 V supply/base may not provide a simple always-on output or may
   depend on OEM communication.
8. Existing mounting volume, cooling, or water paths do not accommodate the v2
   carrier, xCore, three xESCs, connectors, and bend radii.
9. The automatic height motor requires a separate reversible driver and limit
   logic; the first safe release may use a fixed stock height.
10. A software update changes ROS parameters, xCore register expectations, or
    container compatibility. Pin and archive every working combination.
11. GNSS multipath makes a virtual boundary unsafe at precisely the tightest
    part of the lawn.
12. Replacement parts and community-built boards have long or uncertain lead
    times.

## References

- [Husqvarna 440iQ product page](https://www.husqvarna.com/us/robotic-lawn-mowers/automower-440-iq/)
- [Husqvarna 410iQ/420iQ/440iQ owner manual](https://www.husqvarna.com/hbd/tdrdownload/v2/pub000104398/doc000258616/OM/7XCxrMRUh66jBVklx73c05gOPes)
- [Husqvarna 440iQ illustrated parts catalog](https://shop-pa-v9.husqvarna.com/us/EPCProductView?catalogId=13051&epcBrandName=Husqvarna&epcCat0=Robotic+Lawn+Mowers&epcCat1=400+series&epcCatL0=Level+0&epcCatL1=Level+1&epcCatLevel=Level+1&epcCategory=400+series&epcPmid=A00008533&epcProduct=AUTOMOWER+440iQ&langId=-1&storeId=11251)
- [OpenMower documentation](https://openmower.de/latest/docs/)
- [OpenMower compatibility checklist](https://openmower.de/latest/docs/step-by-step/1-check-compatibility/)
- [OpenMower compatible-mower list](https://openmower.de/latest/docs/knowledge-base/getting-started/compatible-mowers/)
- [OpenMower shopping list](https://openmower.de/latest/docs/knowledge-base/getting-started/shopping-list/)
- [OpenMower v2 hardware update](https://openmower.de/latest/updates/openmower-v2-hardware-update/)
- [Universal-board configuration](https://openmower.de/latest/docs/knowledge-base/configuration/universal-board-configuration/)
- [GPIO emergency-input configuration](https://openmower.de/latest/docs/knowledge-base/configuration/configure-gpio-inputs/)
- [xESC configuration](https://openmower.de/latest/docs/knowledge-base/configuration/configure-xesc/)
- [Ardumower Sunray](https://github.com/Ardumower/Sunray)
- [owlRobotPlatform](https://github.com/owlRobotics-GmbH/owlRobotPlatform)
