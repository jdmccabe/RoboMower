# Automower 440 iQ board findings and next steps

## October 24 diagnostic programming and restoration passed

The `Random.c` to `Random.C` marker was programmed, verified and booted, then
the original firmware was restored, verified and booted. The final 2 MiB image
matches the original backup exactly. Only sectors 6/23 were touched; temporary
debug settings were restored. The owner confirmed normal screen response
and no new errors. The write/restore test is accepted. Leave mower/Pico
connected between software checks as requested; power down for wiring changes.
The main-MCU write route is validated; mowing behavior and recovery from code
that disables SWD remain untested. See the [live result](440IQ_FIRST_WRITE_TEST_PLAN.md).

## October 23 diagnostic write/restore preparation complete

The fixed `Random.c` to `Random.C` candidate, full original sector backups
and bounded programming/restoration controller are prepared. Exactly three
bytes change, including both checksums. Sixteen Python and 21 native Tcl
checks passed offline. No live flash erase/program has occurred. Next is
owner reconnection confirmation for the [prepared test](440IQ_FIRST_WRITE_TEST_PLAN.md).

## October 23 controlled reset/recovery passed

One explicit SWD SYSRESETREQ reset-halt request caught the known bootloader
before startup at PC `0x0801F164`, MSP `0x10000810`. The application resumed
with VTOR `0x08020000`. Its complete 2 MiB post-reset flash read matches both
earlier full backups byte for byte, with the same SHA-256 shown below.
Temporary debug/watchdog/vector-catch settings were restored. No flash
erase/program or protection command was issued. The owner confirms normal
screen response, no new error, battery and Pico USB disconnected, and motor
outputs still unplugged.

Evidence: `firmware-research/private/reset-recovery-20261023/`.
Sixteen offline fault-injection tests passed before the one live attempt.
This proves controlled startup interception of the known image, not an
erase/program/restore cycle or recovery from software that disables SWD.
Next work is offline analysis of a specific application change.
See [controlled reset test and result](440IQ_RESET_RECOVERY_TEST.md).

## October 23 complete firmware backup and processor-control check

**Two complete 2 MiB internal-flash reads match byte for byte.** Their SHA-256
is `5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9`.
The earlier 1,028,096-byte OpenOCD partial and both smaller MicroPython
partials match their prefixes. Successful files are
`main-internal-openocd500-pass1.bin` and `main-internal-openocd500-pass2b.bin`
under `firmware-research/private/pico-setup-20261022/`.

Live OpenOCD probing confirms the real Cortex-M4, 2 MiB dual-bank flash and
24 unprotected sectors. A bounded halt/resume test passed with both states
confirmed through the hardware status register. Original debug low-power
and watchdog-freeze settings were restored. No flash erase/write, protection
change or reset was requested. The owner confirms normal screen response,
no new error, battery disconnected and Pico USB unplugged; motors remain
disconnected. Evidence: `openocd-cpu-control-02.txt` and
`openocd-flash-sectors-01.txt`. An earlier control attempt stopped at an
unsupported inventory command before the custom register changes or halt;
the command was corrected and seven offline fault-injection tests passed.

The bootloader uses a 16-byte application-validation footer at `0x081FFF00`.
Its application length is 1,634,686 bytes from `0x08020000`; both additive
checksums reproduce exactly. This is a verified static finding, not a patched
image boot test. No signed vendor package or tested flash restore is claimed.

The controlled reset follow-up passed as recorded above. Next is a narrowly
chosen application change. See [backup, checksum layout and programming path](440IQ_FIRMWARE_BACKUP_AND_PROGRAMMING.md).

## October 22 official probe installed; 1 MiB partial read preserved

The owner confirmed the F/red -> GP2, B/blue -> GP3 and I/white -> GND
rewire, with all other mower leads detached from the Pico and insulated.
Official Raspberry Pi debug-probe firmware is now installed. Windows reports
the expected `2E8A:000C` device, serial `E664B012CF6C1E37`, with the WinUSB
CMSIS-DAP interface. COM7 is its UART interface, not a MicroPython console.

After the owner reconnected the battery, entered the PIN locally and left
the mower stopped with four motor outputs disconnected, OpenOCD's generic
`mem_ap` target read all expected identity, option and vector values exactly.
The configuration has no Cortex-M target or flash bank; no memory write,
core halt, reset or protection change was requested. The first full read at
100 kHz lost debug-port contact after saving 1,028,096 bytes. Both earlier
MicroPython partial files match this new copy across their full lengths.
That attempt was not a complete backup. The owner reported the screen
stayed on. Subsequent full reads succeeded as recorded above; the original
failure cause is not established.
Evidence: `openocd-backup-attempt-01.json`, `openocd-identity-01.txt` and
`official-probe-preparation.json` under `firmware-research/private/pico-setup-20261022/`.

Offline inspection finds `40.105_Main-Boot-P21_112.1` in the first 128 KiB
and a second plausible vector table at `0x08020000`. The latter region
contains `40.16_Main-App-P21NA_112.3`, matching the version previously read
from the mower. Those observations establish useful loader/application
leads, not a validated partition boundary, signature scheme or restore path.

## October 22 earlier long-read failures preserved

Three custom MicroPython backup attempts stopped on parity/ACK errors and
returned all five test pins to inputs. The first saved 93,696 bytes; the third
saved 81,408 bytes. Their entire 81,408-byte shared prefix matches exactly.
These are real, matching partial internal-flash reads, **not a full backup**.
The second attempt failed before its first complete block. Slower timing,
batched host USB reads, and bounded ARM RESEND recovery were investigated;
the third attempt stopped on ACK 0. A later input-only snapshot showed B/G
still high, so simple mower power-off is not established as that failure's
cause. No unlock, erase, firmware write, core halt or reset was performed.

The replacement approach uses Raspberry Pi's official **debugprobe-v2.3.1
on Pico** and portable xPack OpenOCD 0.12.0-7. Both downloads match their
published GitHub asset digests; the UF2's RP2040 family and block structure
were checked. The memory-AP-only OpenOCD configuration parsed offline with
`noinit`, and the executable supports `mem_ap`. Installation and live read
results are recorded above. Evidence:
`firmware-research/private/pico-setup-20261022/official-probe-preparation.json`.

**Current official-probe hookup:** F/red -> **GP2**, B/blue -> **GP3**,
both through the existing 1 kΩ resistors; I/white -> GND directly.
A/purple, E/orange, G/brown and all other unused mower leads are detached
from the Pico and separately insulated. Only F/B/I remain connected.
The official firmware uses GP1 for target reset and GP4 for UART TX, so those
pins must have no mower connection. Keep all four motor outputs disconnected.
The owner performed and confirmed this rewire while both devices were unpowered.

Source: [exact official Pico pin configuration](https://github.com/raspberrypi/debugprobe/blob/debugprobe-v2.3.1/include/board_pico_config.h).

## October 22 live SWD connection and internal-flash readability established

The single identification pass succeeded on **F/red = SWCLK (Pico GP5)**,
**B/blue = SWDIO (Pico GP1)** and **I/white = shared GND**. Three responses
returned `0x2BA01477` with ACK OK and valid parity. Four earlier candidate
pairs returned ACK 7; the scan stopped at the first confirmed pair without
trying the sixth. All test pins returned to input mode. A/E/G remain inputs;
their mower signal functions are still unidentified. The PIN was not needed
for this identification.

The mower-side signals subsequently fell low while at the PIN prompt, and
the next reader's preflight stopped before sending any requests. After the
owner woke the mower, entered the PIN locally and left it stopped, a bounded
identity/protection probe succeeded:

| Register/result | Observed value | Meaning |
| --- | --- | --- |
| ARM debug port | `0x2BA01477` | Expected Cortex-M4 debug-port identity |
| Memory AP IDR | `0x24770011` | ARM AHB memory access port |
| DBGMCU IDCODE | `0x10006434` | Device ID `0x434`, STM32F469/479 family; macro photo identifies F469NIH6 |
| CPUID | `0x410FC241` | Cortex-M4 |
| Factory flash size | 2048 KiB | Matches the photographed part |
| FLASH_OPTCR | `0x0FFFAAED` | RDP byte `0xAA`: level 0 |
| FLASH_OPTCR1 | `0x0FFF0000` | Second option register, read only |
| First vector words | `0x10000810`, `0x0801F165`, `0x0801F529`, ... | Actual internal-flash bytes are readable |

This probe used temporary DP/AP register configuration to select read
addresses. It made no target-memory writes, protection changes, unlock,
erase, core halt or reset. Original AP CSW and debug power requests were
restored, and all five connected GPIOs returned to inputs. The reader passed
16 host tests before use. Evidence: `private/pico-setup-20261022/` under
`firmware-research`, especially `id-scan-attempt-01.txt` and
`read-probe-attempt-02.json`.

The subsequent full-read attempts are recorded above. The planned range is
`0x08000000..0x081FFFFF`; two complete copies and matching whole-image hashes
are still required. No full internal-flash backup has been verified. Raw MCU
bytes are separate from a signed vendor update package or a verified
multi-board restore procedure.

Sources: [ST device register definitions](https://github.com/STMicroelectronics/cmsis-device-f4/blob/master/Include/stm32f469xx.h),
[ST readout-protection getter](https://github.com/STMicroelectronics/stm32f4xx-hal-driver/blob/master/Src/stm32f4xx_hal_flash_ex.c),
[OpenOCD STM32 device identification](https://github.com/openocd-org/openocd/blob/master/src/flash/nor/stm32f2x.c),
[Arm SWD transaction implementation](https://github.com/ARM-software/CMSIS_5/blob/develop/CMSIS/DAP/Firmware/Source/SW_DP.c).

## October 22 owner checks passed; input-only initialization complete

The owner reports all five signal paths at approximately 1 kΩ, white I to
reference equal to the shorted-probe baseline, all exposed conductors insulated,
and all four identified motor-output connectors unplugged. The owner then
reconnected the six reviewed Pico leads and PC USB while leaving the mower
battery disconnected. These physical checks are owner reports, not remote
instrument readings.

Re-enumerated the Pico by its USB serial identity and checked the unchanged
scanner hash on both host and Pico. Set only GP0/GP1/GP4/GP5/GP6 to `Pin.IN`
with `pull=None`; the Pico reported all five in input mode. No output mode,
debug clock, SWD request or mower command was used. Evidence:
`firmware-research/private/pico-setup-20261022/input-preparation.json` and
`input-preparation.txt` in the same directory.

Power-up sequence: keep the Pico powered over PC USB with its test pins as
inputs, keep mower USB unplugged, and reconnect the mower battery and turn
the mower on with all four motor outputs still disconnected. Await the owner's
power-on/status confirmation before starting a single bounded identification
pass. Turn off the mower before removing Pico USB power at the end. The scan
has not run yet. [MicroPython input-mode documentation](https://docs.micropython.org/en/v1.29.0/library/machine.Pin.html).

## October 22 harness photo review; keep power disconnected

The owner supplied `JTAG_wire1.jpg`, `JTAG_wire2.jpg` and `JTAG_wire3.jpg`
and confirms that everything remains unpowered. The supplied A–J colour key
is recorded in `firmware-research/private/pico-setup-20261022/harness-review.json`.
The six visible Pico connections appear consistent with the proposed test:
A purple to GP0, B blue to GP1, E orange to GP4, F red to GP5, G brown to GP6,
and I white to GND. Five inline resistors are visible on the five intended
signal colours; their bands appear consistent with 1 kΩ. The photographs do
not establish measured resistance, end-to-end continuity or absence of solder
bridges. Hidden pad joints cannot all be traced from the photos.

The inline adapter has exposed solder tails and resistor leads. Unused wire
ends also need individual insulation. Before powering, with battery and both
USB connections disconnected, unplug the six Pico sockets and measure each
signal path from its mower-side resistor joint to its Pico-end socket contact:
each should be approximately 1 kΩ. Check white I to the mower USB shell against
the shorted-probe baseline. Insulate every exposed inline conductor and cap
green C, yellow D, black H, grey J and the extra purple lead separately; none
of these five leads belongs on a Pico pin for this experiment.

The earlier owner photo `PXL_20261004_213716755.jpg` was re-inspected: the motor
board connectors are clearly labelled `CUT HEIGHT`, left `WHEEL`, `BLADE`,
right `WHEEL`, `MAIN CAN1` and `MAIN CAN2`. For physical motion isolation,
unplug the four labelled motor-output connectors while the battery is
disconnected. Leave `MAIN CAN1`, `MAIN CAN2` and `LED` in place. This is based
on the actual board labels, not a guessed connector pinout. A current owner
confirmation of disconnection is still needed. No physical SWD test has run.

## October 22 Pico adapter prepared; mower test not started

The attached Pico was identified in RP2040 BOOTSEL mode (`RPI-RP2`, USB
`2E8A:0003`). Installed the official stable **MicroPython 1.29.0 RPI_PICO**
image after checking its UF2 structure and RP2040 family ID. Windows
`Copy-Item` failed with a volume-changed error; a subsequent unbuffered streamed
write completed, and the device booted successfully as a USB serial device.
The runtime reports **Raspberry Pi Pico with RP2040**, version 1.29.0. The
observed serial port was **COM6**; re-enumerate and match its saved USB serial
identity before each later connection rather than assuming that port persists.

Copied the unchanged reviewed `pico_swd_id_scan.py` onto the initially empty
Pico filesystem. It is not named `main.py` or `boot.py` and will not start on
power-up. `pico_runtime_check.py` ran on the actual Pico using fake links:
source SHA-256, import, parity, six-pair/18-read bound, release and cancellation
checks passed. This check made **no `machine.Pin` calls**. It establishes
MicroPython compatibility and deployment integrity, not electrical SWD timing,
mower wiring, a working debug connection or firmware readability.

Evidence: `firmware-research/private/pico-setup-20261022/`. The official adapter
image and a repository-local mpremote installation are under
`firmware-research/tools/`. No command was sent to the mower in this session.
During adapter preparation, the owner confirmed that the Pico was connected
only by USB, with no mower wires attached. The later harness photos are
reviewed above. The runtime check does not establish readiness for an active
scan of the mower.

Next physical step: with mower battery, mower USB and Pico USB disconnected,
prepare and inspect the labelled resistor/jumper harness described below.
Confirm the actual motor connections and physical isolation before powering
the active experiment. Never attach bare live wires or join a Pico power pin
to the mower. Only run the scan after checking the complete physical setup.

Sources: [official Pico MicroPython download and UF2 instructions](https://micropython.org/download/RPI_PICO/),
[mpremote documentation](https://docs.micropython.org/en/latest/reference/mpremote.html).

## October 18 voltage results and pin-identification preparation

The owner confirms the measurements were taken at the bare ends of newly
attached A–J wires. No connector is installed and no debug probe is available.
Interpreted as DC volts using the previously requested shell reference, the
readings are:

| Contact | Reported volts | Earlier resistance to shell |
| --- | ---: | ---: |
| A | 0 | 9.9 kΩ |
| B | 3.25 | 16.7 kΩ |
| C | 0.02 | OL |
| D | 3.25 | 11.8 kΩ |
| E | 0 | 10 kΩ |
| F | 0 | 10 kΩ |
| G | 3.25 | 16.8 kΩ |
| H | 3.25 | 106.5 kΩ |
| I | 0 | 0.2 Ω, equal to shorted probes |
| J | 3.25 | 6.8 kΩ |

These are owner measurements, not instrument readings collected by the agent.
Evidence: `firmware-research/private/usb-board-analysis-20261012/jtag-voltage-owner-report-20261018.json`.

The observed high level is consistent with 3.3 V signaling. J is the strongest
supply candidate from the combined resistance and voltage pattern, but has not
been traced to the actual supply rail. B, D, G and H can be high logic inputs.
A, E and F are not grounds: their resistance to the reference was about 10 kΩ.
I remains the measured common reference. The exact SWDIO, SWCLK, reset and supply
assignments are still unverified. No further broad voltage survey is requested.

The next step is **controlled identification of the debug pins**, followed by
separate chip/protection identification and, only if readable, original flash
readback. A meter cannot complete the signal mapping. Stock JTAGulator has
documented SWD compatibility/false-positive limitations. An offline review of
blueTag commit `318101bd124735decffd87a7994ecd219f9d7d53` found a useful SWD
ID-read implementation but missing received-data parity checking, acceptance
of any positive ID word, and an extra-channel loop bound. We will not run that
unmodified scanner on the mower. Source copies and hashes are in
`firmware-research/tools/bluetag-audit-20261018/`.

`firmware-research/pico_swd_id_scan.py` is a smaller MicroPython experiment for
an **original RP2040 Raspberry Pi Pico/Pico H**. It performs SWJ selection and
the DP address-zero ID read only. It has no AP/memory access, flash operation,
option-byte operation, generic debugger mode or core-reset command. It is an
**active electrical test**: unknown GPIO functions can affect the running
device, so blade and wheel drive power must be physically isolated before use.
The actual motor connections and isolation must be confirmed on this mower;
normal STOP status alone is not the experiment's isolation method.

Prepared contact mapping for review, **not a verified mower programming pinout**:

| Mower contact | Proposed RP2040 connection |
| --- | --- |
| I | Pico GND |
| A | GP0 through its own 1 kΩ series resistor |
| B | GP1 through its own 1 kΩ series resistor |
| E | GP4 through its own 1 kΩ series resistor |
| F | GP5 through its own 1 kΩ series resistor |
| G | GP6 through its own 1 kΩ series resistor |
| C, D, H, J | Unconnected; insulate individually |

Do not connect Pico `3V3_OUT`, `VSYS` or `VBUS` to the mower. The mower and Pico
have separate power sources with only the confirmed reference joined. The
series resistors limit contention current; they are not voltage converters or
proof of an unknown contact's function. Recheck lead labels, reference
continuity and resistance baselines, verify resistor placement, and keep mower
USB unplugged before any live experiment. The Pico and suitable MicroPython
firmware have not yet been installed or tested here. This adapter firmware is
separate from the mower firmware we are trying to obtain.

The initial scan tries only clocks A/E/F against data B/G: six pairs, at most
18 ID requests. These are hypotheses from the static measurements, not assigned
functions. Success requires ACK OK, correct received parity and three matching
`0x2BA01477` responses. That ID matches OpenOCD's STM32F4 ARM debug-port
expectation; it does not by itself identify an exact F469, protection state or
readable flash. Failure is inconclusive and does not authorize expanding the
pin set, resetting the core or unlocking protection.

Importing the scanner initializes no hardware. `main()` requires an explicit
motor-isolation acknowledgement before creating GPIO objects. Every attempted
pair returns to input mode on completion or error. Host simulation verified
the actual output bit sequence, ACK/parity/ID rejection, candidate bounds,
repeat requirements, cancellation and interrupt cleanup: **11 tests passed**.
No physical timing, wiring, pinout, MicroPython execution or mower debug access
has been verified. Evidence and source hashes:
`firmware-research/private/usb-board-analysis-20261012/swd-id-preparation-20261018.json`.

Hardware needed for the next stage: original **Pico/Pico H (RP2040)**, a
compatible USB data cable, and five 1 kΩ resistors. Pico H has headers already
fitted. For removable connections, use **2.54 mm female jumper leads**:
female-to-female leads can be cut at one end, then soldered to the mower leads
through the series resistors, with every exposed joint insulated using
heat-shrink. Contact I connects directly to a Pico GND pin. Keep all A–J labels
and individually insulate the four unused leads. Build this with mower battery
and USB disconnected.

The mower leads connect to the Pico's **long GPIO headers**. Its small
three-pin SWD connector is for debugging the Pico itself and is not used here.
No special ARM/JTAG ribbon connector or crimp tool is needed for this arrangement.
This is still an unknown-pin identification experiment, not an established
mower programming connection. Prepare and check the Pico on the PC first;
the live-test wiring and motor-isolation checks above still apply.

A separate ST-Link is not required for this identification experiment;
the eventual firmware reader and restore path remain to be validated after a
real pinout is established. No executable mower firmware has been recovered.

Sources: [Raspberry Pi Pico product information](https://www.raspberrypi.com/products/raspberry-pi-pico/),
[blueTag source at the reviewed commit](https://github.com/Aodrulez/blueTag/blob/318101bd124735decffd87a7994ecd219f9d7d53/src/blueTag.c),
[JTAGulator limitations](https://github.com/grandideastudio/jtagulator/wiki/Frequently-Asked-Questions),
[Arm's SWD implementation](https://github.com/ARM-software/CMSIS_5/blob/develop/CMSIS/DAP/Firmware/Source/SW_DP.c),
[OpenOCD STM32F4 configuration](https://github.com/openocd-org/openocd/blob/master/tcl/target/stm32f4x.cfg),
and [MicroPython Pin API](https://docs.micropython.org/en/latest/library/machine.Pin.html).

## Earlier USB and board investigation

Both tested interception routes failed certificate validation. No firmware
package has been acquired. The original update endpoint is restored, and the
mower successfully reconnected to it. No exposed certificate store was found;
the exact WifiBle model restricts certificate controls to advanced access.

On October 4, 2026, the owner supplied 38 photographs after opening the chassis
and removing several boards. The set was reviewed through four contact sheets,
then selected labels, processors, connectors and both board surfaces were
examined in detail. The original files were preserved. The three files named
`ChatGPT Image...` repeat the previously supplied external labels; no new chip
identification depends on them.

The display/control board's USB socket works as a serial service interface with
the mower powered. On October 12, Windows reported `Husqvarna Automower FS`,
VID `0483`, PID `5740`, and COM5 with the `usbser` driver. After the owner restored
an interrupted connection, USB reads verified the owner's serial number,
`40.16_Main-App-P21NA_112.3`, package `5470181-06B_P21NA-SwPkg_112.3`, Main board
type 27.6, hardware revision 11, login level zero and 81 percent battery.

USB does not remove flash-read restrictions. Main `SpiFlash.Read(0,128)` and
WifiBle `Flash.GetAppStart`, `Flash.GetAppStop` and `Flash.Read(0,128)` returned
result 5, Not allowed. WifiBle's identity separately matched
`51.1_Wifi-BLE-App_112.1`. These exact models require advanced authentication
for those reads; normal operator PIN entry is not a substitute. No flash bytes,
executable firmware or validated installation path were obtained.

The readable filesystems expose 419 unique Main file paths and 53 WifiBle paths.
Changed Main paths are logs and diagnostic records. The Main cached-update
version getter returned an empty string. `System/SwPkg/index.jbor` is package
metadata: two independent USB copies were 4692 bytes, shared SHA-256
`a133620d21ee0d351866377e985df3a32cfa6d64119c1bbd3f2c5481c0f0945d`, and exactly
matched the prior preserved copy. No executable image or update archive was
found in these listings. The newer controller photos identify its STM32 MCU;
mapping its debug pads is now the next acquisition step.

The enumeration, identity, flash denials, listings and index copies are preserved in
`firmware-research/private/usb-inspection-20261012/`.
`firmware-research/usb_status.py` verifies the identified USB device before
opening its port, uses the vendor's 115200 baud serial defaults with RTS/DTR
disabled, and permits only temporary link setup/teardown, protocol negotiation
and five fixed identity/status getters. Offline checks accepted eight allowed
frames and rejected six unsafe or malformed requests. Those offline guard checks
are separate from the successful USB reads above. The port handle closes after
every attempt.

`usb_read_probe.py` adds the bounded flash survey, file listings and an optional
read-only index copy. The initial Main listing contained repeated entries.
Offline regressions reproduced a reader defect: all application requests reused
transaction ID `0xAF`, allowing a delayed duplicate response to satisfy the next
request. The shared BLE/USB reader now allocates nonzero transaction IDs and
checks each reply against its request, following the inspected vendor encoder.
Both regressions failed before the fix; all three final tests pass, including a
guard against opening map files, writing the index or invoking installer
extraction. BLE transport behavior is tested offline; USB index reads were
verified live. Two repeated paths remained in the corrected Main listing, so
reported file counts use unique paths rather than raw reply counts.

All USB sessions closed their temporary links and serial handles. No PIN,
authentication attempt, update check, installer extraction, reset, erase,
firmware write or map change was performed during this USB investigation.

## October 12 application-board identification

Ten additional photos in `hardware-photos/USB-board/` identify **Application
Board Type 6, assembly 5997027-01 Rev K**, with bare PCB marking
**5997031-01 G**. Two macro views resolve the main MCU as **STM32F469NIH6**.
ST documents an Arm Cortex-M4 with **2 MiB internal flash**, in a TFBGA216
package, supporting SWD and JTAG. This is a different MCU from the previously
identified STM32G491 on the loop receiver. The application-board label is
consistent with Main's USB-reported board type 27.6 and hardware revision 11.

The photos also show an Espressif shielded radio module and pad groups labelled
`JTAG`, `TRACE`, `SPI` and `WIFI`. The complete radio ordering suffix and other
coated chip markings remain unreadable. No external flash part number is
confirmed. Printed interface labels do not establish individual pad assignments.
The initial overview cuts off the lower part of the JTAG group. The subsequent
`mower-jtag.jpg` supplies the complete view: ten round contacts beside `JTAG`,
and a separate two-column, twenty-contact rectangular group marked `JTAG` and
`TRACE`. Their signal assignments and electrical relationship are unverified.

With the mower off and USB and battery disconnected, the owner reports near-zero
ohms/continuity between the USB metal shell and Wi-Fi module shield. This
establishes a shared reference between those two parts. It does not yet identify
circuit ground, a debug ground pad, supply voltage, SWDIO or SWCLK.

**STLINK-V3MINIE** is a compatible probe candidate for this STM32. Its supported
target voltage is 1.65–3.60 V, and it does not supply target power. The mower's
actual supply-pin identity and debug pad mapping remain unverified. The later
October 18 survey reports high contacts at 3.25 V. Its supplied STDC14 cable
cannot connect directly to these bare pads; the adapter or temporary contact
method remains to be chosen. No probe has been connected and no firmware read
has been attempted through debug access.

Evidence: `firmware-research/private/usb-board-analysis-20261012/` contains a
hashed original-photo manifest, contact sheets, native-resolution crops and
`findings.json`. This stage involved offline photo review and one owner-reported
measurement; no mower command or firmware write ran.

For the next resistance measurements, use the round group in the orientation of
`mower-jtag.jpg`: red/orange connector below it, mounting hole to its right.
These letters are local measurement labels, not manufacturer pin numbers:

```text
A   B   C   D
    E   F   G
    H   I   J
```

Keep the mower fully off, off its charging station, with battery and USB
disconnected. In resistance mode, first touch the meter probes together and
record that reference reading. Then hold the black probe on the USB outer
metal shell and measure each round contact A–J with the red probe. Record ohms
or `OL` for each, including unstable readings. A continuity beep alone is
insufficient because meters have different beep thresholds. If coating prevents
contact, report that instead of scraping it. These measurements locate shared
reference candidates; no contact is yet assigned to ground, supply or SWD.

`jtag-pad-map.json` preserves the new photo hash, orientation, approximate
contact locations and measurement scope. No powered measurements have been
reported for these contacts.

The owner's first round-contact report remains preserved in
`jtag-resistance-owner-report-1.json`. A follow-up corrects H from `OL` to
`106.5`, identifies the selected meter range as **200 kΩ**, and reports a
shorted-probe display of zero. The corrected displays are:
`A=9.9, B=16.7, C=OL, D=11.8, E=10, F=10, G=16.8, H=106.5, I=0, J=6.8`.
Provisionally interpret the finite nonzero values as kΩ based on that range
(for example A approximately 9900 Ω and H approximately 106500 Ω). The meter
model and display scaling have not been independently verified. C's `OL` can
mean overrange; it does not prove a physically unconnected contact.

That earlier high-range zero was not sufficient to establish a direct low-ohm
connection. The latest owner report now supplies explicit units and a low-range
comparison: **I-to-shell = 0.2 Ω; shorted probes = 0.2 Ω**. Within the meter/lead
resolution, I shares the shell reference. Corrected readings are A 9.9 kΩ,
B 16.7 kΩ, C OL, D 11.8 kΩ, E 10 kΩ, F 10 kΩ, G 16.8 kΩ, H 106.5 kΩ,
I 0.2 Ω and J 6.8 kΩ. No supply or debug signal is identified by those values.
The definitive owner report is in `jtag-resistance-owner-report-3.json`;
the preceding two raw records remain preserved.

The rectangular-pad survey could not be performed: the owner reports an
insulating coating over the long JTAG/TRACE pads. The material was described as
epoxy but has not been independently identified. No coating removal is requested.
Reinspection of the existing back overview and MCU fanout photo did not establish
an electrical path from the accessible contacts to the hidden BGA debug balls.

**Earlier proposal: passive DC-voltage survey, now deferred.** Secure
the board and normal connectors as for the previous powered USB test, with no
loose conductive contact. Keep the mower off its charging station and USB
unplugged. Before reconnecting the normal battery, put the black lead in COM,
red in V/Ω, and select DC voltage on the 200 V manual range (or autorange).
Then power on the stopped mower. Hold black on the USB outer metal shell and
measure each round contact A–J with red, one at a time, without bridging pads.
Record volts, including polarity and unstable values. Remove the probes and
turn the mower off afterward; disconnect battery before any subsequent
resistance/continuity measurement. No firmware operation or debugger is involved.

Actual voltages can narrow the supply-reference candidates. A high digital
signal can look like a supply on a meter, so voltage and resistance alone will
not assign SWDIO, SWCLK or a verified supply pin. The prepared procedure and its
limits are in `jtag-dc-voltage-plan.json`; no powered pad readings have been
received. The following access constraint supersedes the request to measure
all ten directly in the installed board. Meter setup follows [Fluke's DC-voltage measurement guidance](https://www.fluke.com/en-ie/learn/blog/digital-multimeters/how-to-measure-dc-voltage-with-a-digital-multimeter).
ST's [RM0386](https://www.st.com/resource/en/reference_manual/rm0386-stm32f469xx-and-stm32f479xx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf)
documents configurable debug-pin pull resistors and alternate functions;
these MCU properties do not establish the mower's pad mapping.

On October 13, the owner reports that a plastic sheet obscures the installed
board and cable lengths prevent moving it with all connectors attached. The
owner has a fine-tip soldering iron and small-pad soldering experience. **The
ten-pad voltage survey is optional; it is not required before further unpowered
investigation, and it cannot determine a verified debug pinout by itself.** Do
not force access by straining the connected harness or probing through the sheet.

The current physical proposal is a temporary passive measurement harness:
attach labelled fine insulated wires to the accessible round A–J contacts while
battery and USB are disconnected, support the wires so they cannot pull on the
pads, and individually insulate their free ends. Use only the length needed to
reach an accessible location beyond the sheet. Before refitting or applying
power, inspect for bridges and compare wire-to-shell resistance with the existing
owner baseline. Refitting must leave the wiring unpinched and normal connectors
secure. This is a proposal, not evidence that the harness will fit; no leads
have been attached. Coated rectangular pads are excluded.

Such leads could allow measurements and future debug access with the board in
its normal position. The A–J labels would still be physical contact labels, not
signal assignments. Do not connect a debugger or external supply to unidentified
leads. Electrically identify the actual target-supply/reference rail and verify
its voltage before attaching the probe; that check can use an accessible point
on the verified rail or an insulated test lead instead of direct access to all
ten pads. STLINK-V3MINIE accepts a target voltage reference and supports
1.65–3.60 V; it does not power the target. See
[ST's probe manual](https://www.st.com/resource/en/user_manual/um2910-stlinkv3minie-debuggerprogrammer-tiny-probe-for-stm32-microcontrollers-stmicroelectronics.pdf)
and `jtag-access-plan-20261013.json`.

An offline search of the exact Main 112.3 model's attributes, methods and
documentation for GPIO/debug-pin names found no pad mapping. The single
`CSPower.SupplyVoltage` attribute does not identify the MCU debug rail.
Evidence: `main-debug-pin-metadata-search-20261013.json`. The public searches
using the assembly and bare PCB numbers also yielded no verified mower pinout.
This is a limited search result, not proof that a pinout cannot be obtained.

Sources: [STM32F469NI product documentation](https://www.st.com/en/microcontrollers-microprocessors/stm32f469ni.html),
[STM32F469 family datasheet](https://www.st.com/resource/en/datasheet/stm32f469ni.pdf),
and [STLINK-V3MINIE documentation](https://www.st.com/en/development-tools/stlink-v3minie.html).

## Confirmed photo findings

| Assembly | Visible evidence | Meaning and limits |
| --- | --- | --- |
| Display/control console | Assembly `547580901`, revision D. The USB socket below the two modular cable sockets enumerated as `Husqvarna Automower FS` on COM5 and successfully queried Main over the linked protocol. | Confirms a working USB service transport. Raw flash reads were denied. The newer application-board photos supply the MCU identification independently of USB identifiers. |
| Application board | `Application Board Type 6`, assembly `5997027-01` Rev K; bare PCB `5997031-01 G`; readable MCU `STM32F469NIH6`. Espressif radio module and `JTAG`, `TRACE`, `SPI`, `WIFI` labels. | Identifies the main-controller debug target. Owner reports high contacts at 3.25 V. Exact pad functions, actual supply-pin identity, protection state and external memory remain unknown. |
| Motor controller | Label: `Motor Controller Board Type 10`, `5472726-01`, revision D. PCB marking: `5472727-01 D`. | The populated assembly number and bare PCB marking differ. This is the motor board, not evidence that its processor runs the main navigation application. |
| Motor controller connections | `LED`, `CUT HEIGHT`, left `WHEEL`, `BLADE`, right `WHEEL`, `MAIN CAN1`, `MAIN CAN2`, and `AUX2`. Five unpopulated through-holes are marked `TEST`; a separate 2 by 5 pad footprint is visible. | Useful interface and trace-mapping leads. No pinout, voltage, debug protocol, CAN bitrate or connector interchangeability is established. |
| Cellular communications | `COM Board Type 10`, `5364629-01`, revision F; Quectel `BG95-M5` module. | Confirms the cellular board. This does not identify the Wi-Fi/Bluetooth hardware or the main processor. The large coated chip remains unidentified. |
| Loop receiver type 9 | `5460071-01`, revision C. Its processor marking is readable as `STM32G491CCT6`. `CAN` and `PROG` markings are visible. | Identifies one actual MCU and a programming-interface candidate, but on a loop receiver. A dump from this board would not be the main mowing/navigation firmware. |
| Loop receiver type 8 | `5460011-01`, revision C; `CAN` and `PROG` markings. | The MCU part number is not independently readable in this board's pictures. Do not assume it is identical to type 9. |
| Jogwheel board | Two modular sockets and a coated processor. | Socket shape does not establish Ethernet, USB or a service pinout. Processor model remains unreadable. |

The type 8 and type 9 loop-board labels, motor assembly number and cellular
assembly number match the previously saved official parts catalog. The earlier
BLE inventory separately reported Main (board type 27.6), MotorControl (29.10),
ComBoard (24.10), LoopReceiver_F (26.8) and LoopReceiver_R (26.9). The photos
independently identify motor, cellular and two loop boards. The newer USB-board
photos additionally identify the application board and its STM32F469 MCU;
external memory is still unidentified.

No separate flash-memory part number was confirmed. Eight-pin packages and
large coated chips cannot be assigned a function from their shape alone. The
back photographs are useful for tracing pads to components even where they
contain little text. Coating reflections prevent reliable transcription of
the motor and cellular processors; rotated crops did not resolve them.

## Processor architecture cross check

The owner's processor search summary correctly points toward a distributed
system, but its three-chip description is not a verified architecture. The
saved September 12 BLE inventory contains 12 logical nodes, each with a
separately reported application identity. Logical nodes do not establish a
one-to-one count of physical processors or PCBs.

| Logical node | Reported board type | Application identity last read |
| --- | --- | --- |
| Main | 27.6 | `40.16_Main-App-P21NA_112.3` |
| WifiBle | 0.0 | `51.1_Wifi-BLE-App_112.1` |
| ComBoard | 24.10 | `36.11_Com-App_112.1` |
| RTKMower | 81.8 | `46.9_RTKMower-App_112.1` |
| MotorControl | 29.10 | `39.9_MotorControl-App_112.1` |

The other seven nodes are the two loop receivers, two magnetic sensors, BMS,
Radar and AccessoryHub. In particular, RTKMower, ComBoard and WifiBle are
distinct logical applications. The photos identify the cellular COM board;
they do not establish a combined cellular/navigation processor board. WifiBle
logs locate the Wi-Fi update TLS connection on that subsystem. This does not
establish every update transport's complete path.

The exact Main protocol model includes `SiteMap`, `SystematicMissions` and
`Planner` methods. This makes Main the strongest initial candidate for changing
high-level mowing behavior. The application board's STM32F469 is now identified,
but the precise distribution of navigation calculations remains unknown. Its model also includes
`Firmware.CheckSWIntegrity` and `Firmware.CheckSystemSwVersion`. Whether these
checks enforce cross-board version compatibility is untested, so modifying
one application cannot yet be assumed sufficient.

The official product/support pages confirm EPOS, radar, connectivity and FOTA
features, but do not identify the main or motor-controller semiconductor; the
new owner photos provide the main MCU identification.
The readable linked reseller/announcement pages did not provide processor
identification either. The two supplied YouTube URLs could not be retrieved;
their hardware claims remain unverified. The suggestion of a STM32G47 motor
processor is not established by the photographed markings. The confirmed
STM32G491CCT6 is on a loop receiver.

Evidence: `private/ble-board-inventory-refreshed.json`,
`private/ble-node-versions-20260912.json`,
`private/main-p21na-112-3-model.json`, the photo findings above, and
[Husqvarna's 440 iQ product page](https://www.husqvarna.com/us/robotic-lawn-mowers/automower-440-iq/).
The saved node versions are historical reads, not a new live inventory.

## Evidence locations

Originals are in `hardware-photos/`. Important views:

- Console assembly label: `PXL_20261004_213142376.jpg`.
- Display board and USB-C socket: `PXL_20261004_215109110.jpg`.
- Motor assembly label: `PXL_20261004_213701207.jpg`.
- Motor connector row and `TEST`: `PXL_20261004_213716755.jpg`.
- Motor PCB marking and pad footprint: `PXL_20261004_213726341.jpg`.
- Motor board back: `PXL_20261004_213746689.jpg`.
- Type 9 loop board: `PXL_20261004_213907011.jpg`; readable MCU close-up:
  `PXL_20261004_214034362.jpg`.
- Cellular board label: `PXL_20261004_214238540.jpg`; module close-up:
  `PXL_20261004_214504812.jpg`; back: `PXL_20261004_214325702.jpg`.
- Type 8 loop board: `PXL_20261004_214924484.jpg`; back:
  `PXL_20261004_214946952.jpg`.
- Jogwheel sockets: `PXL_20261004_215128418.jpg`.

Private analysis derivatives are in
`firmware-research/private/photo-analysis-20261004/`: indexed manifest, contact
sheets, and crops. `33-console-usb.jpg` isolates the USB-C candidate.

Newer originals are in `hardware-photos/USB-board/`. Important views:

- Main MCU marking: `PXL_20261013_003824793.jpg` and
  `PXL_20261013_004151454.jpg`.
- Front assembly label, radio module and debug-pad labels:
  `PXL_20261013_003952155.jpg`.
- Back and bare PCB marking: `PXL_20261013_005722489.jpg`.
- Complete round JTAG and rectangular JTAG/TRACE groups: `mower-jtag.jpg`.

These filenames use the following UTC date; the review's client date is October
12. The ten-photo manifest and derivatives are in
`firmware-research/private/usb-board-analysis-20261012/`.

## Recommended sequence

1. **Keep the working USB route available.** Identity reads, file listings and
   package-index copies now work. The earlier empty/disconnected-battery test
   found no device; the powered test found COM5. Keep boards secured and the
   mower stopped during powered reads. Recheck the device and port before each
   attempt because COM assignments can change. Do not launch an updater or use
   guessed boot-button combinations.
2. **Do not repeat the denied reads unchanged.** Main external flash and WifiBle
   application flash require advanced access. No firmware package is cached in
   the exposed filesystems. Preserve USB for further verified getters or a
   future compatible update package; it is not a validated flash/restore route.
3. **Prepare a bounded pin-identification experiment.** The owner has attached
   A–J leads and supplied all ten voltages, ranging from 0 to 3.25 V. Obtain an
   original RP2040 Pico/Pico H and five 1 kΩ series resistors. Verify reference
   continuity, lead order, resistor placement and physical motor isolation
   before the ID-only experiment above. GPIO simulation passed; no live probe
   test or verified signal mapping exists yet.
4. **Verify the main debug connections.** Use the STM32F469 datasheet, trace
   mapping and unpowered resistance measurements to establish ground, supply
   reference, SWDIO, SWCLK and reset. The shared metal-shell reference alone is
   insufficient. Measure the target voltage before attaching a probe, and select
   the contact adapter only after the pad layout is known. Start with device and
   protection identification, without changing option bytes. The
   motor `TEST` holes and loop `PROG` pads are candidates, not verified SWD or
   UART headers. They are lower priority than the main controller for acquiring
   the firmware relevant to mowing behavior.

A Windows USB/COM baseline was saved on October 4 in
`firmware-research/private/photo-analysis-20261004/usb-baseline-before-mower.json`.
It contains 13 present USB/serial device entries and COM1, COM3 and COM4. No
port was opened and no mower command was sent. A later comparison should use
device instance IDs as well as friendly names; existing COM ports are not
evidence of a mower connection. The baseline may change as other PC devices
are connected.

## Firmware readback and installation are separate

For the main **STM32F469NI**, actual RDP and PCROP protection states are unknown.
ST's RM0386 documents that changing RDP from level 1 to level 0 mass-erases flash
and backup SRAM; level 2 permanently disables debug access. Do not use an
unlock/unprotect operation, change option bytes, or accept an erase prompt to
obtain a dump. If access is permitted, preserve two matching reads of the 2 MiB
internal flash and their hashes. External memory and board-specific calibration
may also be needed; internal flash alone is not a complete recovery package.

Source: [STM32F469/479 reference manual RM0386](https://www.st.com/resource/en/reference_manual/dm00127514-stm32f469xx-and-stm32f479xx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf).

For the identified STM32G491CC, ST documents an Arm Cortex-M4 MCU with 256 KB
of flash and SWD/JTAG support. Its readout protections can prevent extraction.
Reducing STM32G4 readout protection from level 1 to level 0 mass-erases flash;
level 2 is permanent. Do not accept an unlock, erase or option-byte-change
prompt while attempting to preserve an original image. This MCU identification
and warning apply to the photographed loop receiver; the main STM32F469 is
covered separately above.

If an original image becomes readable, preserve two matching reads and their
hashes, plus accessible configuration/calibration. A raw board dump is not
automatically a signed, installable multi-board package. Installation still
requires verified target compatibility, package layout/order, signature or
secure-boot requirements, and a restore procedure. None is established yet.

Sources: [STM32G491CC product documentation](https://www.st.com/en/microcontrollers-microprocessors/stm32g491cc.html),
[STM32G491 family datasheet](https://www.st.com/resource/en/datasheet/stm32g491mc.pdf),
and [STM32G4 memory protection training](https://www.st.com/content/ccc/resource/training/technical/product_training/group0/9b/4f/35/75/28/70/4c/9d/STM32G4-Security-Memories_Protections_MEMPROTECT/files/STM32G4-Security-Memories_Protections_MEMPROTECT.pdf/_jcr_content/translations/en.STM32G4-Security-Memories_Protections_MEMPROTECT.pdf).
The older public AutoCheck bulletin and workshop manuals do not establish
the 440 iQ socket's function or a compatible recovery-button sequence.

## Handling during further inspection

Switch the mower fully off and remove it from the charging station. Keep it
off during inspection. Photograph the overall interior and cable routing before
moving anything. The battery remains an electrical source while connected;
do not probe or attach a programmer. Identify the battery connector before
handling boards. Do not force the display assembly to hunt for an assumed port.

Required evidence:

- Complete main JTAG pad group and measured contact mapping/voltage. The main
  assembly label and MCU marking are now identified.
- External memory chips, if present: readable part numbers, including small chips
  near the main processor. Do not assume every eight-pin chip is flash.
- Unused connectors and test pads: their printed labels and surrounding board area.
- Radio module's complete part marking, if needed for a later radio investigation.

Start with visible surfaces; do not unplug unidentified connectors or break
shielding just to obtain more pictures. Opening/resealing and
any battery disconnection should follow the model-specific procedure; no exact
fastener count, connector pinout or torque has been established here.

## What follows from the markings

Identify the MCU, memory and service interface from manufacturer documentation.
Then establish connector pinout and electrical levels before selecting a
probe. Prefer nondestructive identification and read-security-state commands.
If readout is available, preserve a full original dump plus configuration and
calibration before considering writes. If unlocking would erase flash, stop;
that would destroy the image we are trying to obtain. Firmware signatures,
secure boot and restore compatibility remain separate questions from readout.
