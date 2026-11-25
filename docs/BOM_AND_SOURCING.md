# Hardware, fabrication, and sourcing

Prices and availability are snapshots from 2026-08-17. Get fresh quotes before
ordering. Do not order the mower-specific connectors, adapter PCB, or high-current
parts until the interface survey is complete.

## Recommended path: assembled OpenMower v2 hardware

| Item | Qty | Source | Status / selection rule |
| --- | ---: | --- | --- |
| OpenMower v2 Universal hardware kit | 1 | Official OpenMower Discord, message `@Apehaenger` as directed by the [official getting-started page](https://openmower.de/latest/docs/getting-started/) | Request the Universal carrier, xCore, three matched xESCs, and all carrier/module cables. There is no normal public store or verified 440iQ SKU. Require a written revision/current-rating response against the survey. |
| Raspberry Pi CM4, wireless, Lite, 4 GB | 1 | [PiShop US CM4104000](https://www.pishop.us/product/raspberry-pi-compute-module-4-wireless-4gb-lite-cm4104000/) or an [approved Raspberry Pi reseller](https://www.raspberrypi.com/products/compute-module-4/) | PiShop showed US$95. Lite + removable storage is easier to recover than eMMC. OpenMower says 2 GB minimum runtime and 4 GB for development. |
| High-endurance microSD, 32-64 GB | 2 | Authorized SanDisk/Kingston/Samsung retailer | One active and one tested image/rollback spare. Avoid marketplace counterfeits. |
| Official Raspberry Pi antenna kit | 1 conditional | Approved reseller; use the [certified CM4 antenna kit](https://pip-assets.raspberrypi.com/categories/634-raspberry-pi-compute-module-4/documents/RP-008179-DS-1-antenna-kit-product-brief.pdf?disposition=inline) | Buy if the onboard antenna cannot be placed clear of metal and ground planes. Do not substitute an uncertified random antenna. |
| simpleRTK2B Basic Starter Kit IP65, ZED-F9P + ANN-MB-00 antenna | 1 rover | [ArduSimple product page](https://www.ardusimple.com/product/simplertk2b-basic-starter-kit-ip65/) | Listed in stock at EUR 211. OpenMower recommends ArduSimple RTK2B. Confirm the exact board form factor and UART interface with the v2 vendor. |
| RTK correction source | 1 | Local/state NTRIP service **or** a second ZED-F9P receiver/antenna and small Linux computer | Test NTRIP coverage first. If it is unavailable or unreliable, build a surveyed local base. The Husqvarna EPOS station is not known to interoperate. |
| VESC Tool connection/configuration equipment | 1 | Included by kit vendor or source per the shipped xESC revision | Never connect an xESC to an unknown motor until phase resistance, Hall voltage/order, pole pairs, and current limits are known. |

The official OpenMower estimate is roughly EUR 700 excluding the donor mower
and RTK base. The actual v2 kit price is private, so a defensible total cannot be
quoted yet. A practical planning allowance is EUR 900-1,400 without a private
base and EUR 1,200-1,800 with base, test tools, spare harness/connectors, and
fabrication. This is an estimate, not a vendor quote.

## Integration and safety parts: conditional BOM

| Item | Qty | Selection rule / vendor |
| --- | ---: | --- |
| OEM spare wiring assemblies | 1 each as needed | Husqvarna parts catalog: lower-chassis harnesses include `535280503`, `536253909`, `536253904`, and `531189501`. Confirm by serial and diagram with a dealer. Modify a spare only when a mating connector is unobtainable. |
| Mating housings, terminals, seals, cavity plugs | survey | Identify manufacturer/series first; buy genuine parts from [Digi-Key](https://www.digikey.com/), [Mouser](https://www.mouser.com/), or an authorized automotive distributor. |
| Automotive wire | survey | TXL/GXL or equivalent, temperature/current/voltage rated from an established automotive supplier. Gauge from measured continuous current, inrush, length, bundling, and allowable drop. |
| Branch fuses and sealed holders | survey + spares | Littelfuse/Eaton/Bussmann from an authorized distributor. Size below the wire/connector limit and above measured normal transients. Do not copy the OEM 7 A charger number as a fuse value. |
| Lockable service disconnect | 1 | DC-rated above measured pack voltage and interrupt current. It must be accessible with the cutter disabled. |
| Independent NC cutter interlock/contactor or enable relay | 1 | DC/motor-rated, fail-open, with flyback/transient suppression as applicable. Final topology depends on xESC revision. |
| NC stop/lift/tilt switches | as required | Reuse OEM dry contacts only after measurement; otherwise use sealed, positively operated industrial/automotive switches on removable brackets. |
| Tray, standoffs, inserts, fasteners, guards | 1 set | Flame-retardant material, existing mower bosses, locking hardware, no shell drilling. Final dimensions from survey. |
| Seals, glands, strain relief, labels | 1 set | Automotive/IP-rated components matched to cable diameters. A claimed part rating does not restore the mower's IPX5 certification. |
| GNSS ground plane/bracket | 1 | ArduSimple antenna requirements; removable location with clear sky view, separated from motor/SMPS wiring. |
| 30 V, at least 10 A current-limited bench supply | 1 | Reputable lab-supply vendor; increase current capability only if measured motor tests require it. Never use it as a substitute charger. |
| DMM, oscilloscope/logic analyzer, DC current probe/shunt, optical tachometer, thermocouples | 1 each | Calibrated/rated tools appropriate to 28 V DC and measured current. Use isolated/differential probing where required. |
| Proper terminal crimp tools and extraction tools | by connector | Use the connector manufacturer's specified tooling or a validated equivalent; pull-test every high-current crimp. |

## If the Universal carrier must be fabricated

The complete official `v1.1.1-beta` carrier production release is already in:

`upstream/hw-openmower-universal/release-assets/v1.1.1-beta/release/`

It contains:

- KiCad source in the repository;
- four-layer Gerbers and drill files;
- `hw-openmower-universal-JLCPCB.zip`;
- `hw-openmower-universal_bom_jlc.csv` (93 grouped component rows and LCSC numbers);
- `hw-openmower-universal_cpl_jlc.csv`;
- schematic PDF, interactive BOM, board renders, and component maps.

The upstream release archive SHA-256 is:

`AE49D05AC6A51A7EE8B5FCD91AD9F4631130F8161939A32DE5A1D6709C9D9703`

Preferred assembly flow:

1. Upload `hw-openmower-universal-JLCPCB.zip` as the PCB production file to
   [JLCPCB](https://jlcpcb.com/).
2. Select PCB assembly and upload the supplied BOM and CPL. JLCPCB's current
   instructions require Gerber, BOM, and CPL and then a manual part-match
   review: [assembly FAQ](https://jlcpcb.com/help/article/pcb-assembly-faqs).
3. Match by the supplied LCSC part number. Do not silently substitute the
   charger IC, DC/DC converter, current shunts, MOSFETs, fuses, connectors,
   EEPROM, IMU, or xCore socket. Escalate every unavailable or mismatched line
   to an electrical review.
4. Order at least two assembled units after a one-unit engineering review if
   the fabricator permits it; PCB minimum quantities may be higher. Keep one
   unpowered spare.
5. Determine which through-hole/connectors/fuses are not assembled, source them
   from authorized distributors, inspect orientation, clean, and electrically
   test every rail before installing xCore, xESCs, CM4, or GNSS.
6. Run ERC/DRC and compare generated production files to the pinned release
   before any design change. A newer KiCad export is not automatically
   equivalent to the signed release package.

[PCBWay](https://www.pcbway.com/) is a reasonable second-source PCB/assembly
vendor, but the supplied BOM/CPL is JLCPCB-formatted and must be reviewed and
converted with PCBWay before quoting.

Fabricating this carrier does **not** make a complete controller. It still
requires xCore, three xESCs, CM4, GNSS, configuration, and the measured adapter
loom. A full current xCore manufacturing package was not found publicly. This
is why buying a tested v2 kit is preferred.

The local `upstream/xESC` repository contains KiCad files for the public xESC2
design, but it is not evidence that this is the same revision shipped in the v2
kit. Its CC BY-NC-SA license also restricts commercial use. Ask the kit vendor
for the exact shipped revision, ratings, source location, and license before
using the legacy files as manufacturing data.

## Mower-specific adapter PCB

No valid adapter-board schematic or BOM can be created before the 440iQ survey.
Inventing one would risk the battery, BMS, motor controllers, and safety chain.
After measurement, use the adapter-loom requirements in the main plan to create:

1. KiCad schematic and explicit connector pin mapping;
2. creepage/clearance and current-density calculations;
3. fuse and transient-protection calculations;
4. PCB layout, DRC/ERC reports, Gerbers, drill, BOM, CPL, assembly drawing, and
   harness drawing;
5. bench fixture/test points and a production acceptance test;
6. a revisioned release archive with SHA-256 hashes.

Prefer a wire adapter loom over a PCB unless the survey proves a PCB materially
improves fusing, isolation, serviceability, or connector retention.
