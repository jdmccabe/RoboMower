# 440 iQ diagnostic write/restore test

Prepared October 23; live cycle completed October 24, 2026.
**The diagnostic patch was programmed and booted, then the original firmware
was restored and booted.** Complete flash readbacks matched both intended
images before and after startup. The final 2 MiB SHA-256 matches the original
backup. The owner confirmed normal screen response and no new errors.
The diagnostic write/restore test is accepted.

## Live result

One cycle ran successfully from 08:14:31 to 08:21:16 America/Chicago on
October 24. The owner confirmed a well-charged battery, awake/stopped mower,
PIN entered, Pico USB connected, mower USB and all four motor outputs unplugged.
Identity/protection, original preimage, known reset entry and real halt checks
passed. Sectors were erased/programmed in this order: candidate 6, candidate
23, original 6, original 23. All four sector readbacks and six complete-image
readbacks passed. Application VTOR was observed for both images. Temporary
debug settings were restored; OpenOCD and the host verifier exited with code 0.

Evidence:
`firmware-research/private/first-write-test-20261023/live-20261024T131431851459Z-cycle/`
contains `result.json`, `openocd.log` and all readbacks. Log SHA-256:
`cabf4946dcbccea7c9af915b1fb3cdaab49709816d9c345e605443e3dbdae980`.

This validates the bounded SWD programming and restoration route for this
main MCU and this diagnostic edit. It does not fix a mowing bug, establish a
vendor update-package route, test another board, or prove recovery from code
that disables SWD. Application VTOR is a startup check, not full functional
validation. The original firmware is currently installed.

## Fixed candidate

The edit is `Random.c` to `Random.C`: one letter in an assertion source
filename at `0x08040150`. Static review found one direct reference at
`0x080400F4`, loading the filename into r0, source line 106 into r1, then
calling the common assertion handler at `0x08037CC2`. The reviewed handler
forwards the filename/line as diagnostic arguments. No direct interior
references, absolute pointers or nearby MOVW/MOVT address pairs were found.
Computed references cannot be exhaustively excluded. No assertion will be
deliberately triggered live.

The earlier `GpsNavigation.c` lead was rejected for this first experiment
because it also had a less-understood registration use.

| Address | Original | Candidate | Purpose |
| --- | --- | --- | --- |
| `0x08040157` | `63` | `43` | Lowercase c to uppercase C |
| `0x081FFF08` | `EC` | `CC` | Application byte sum |
| `0x081FFF0C` | `D8` | `B8` | Footer byte sum |

These are the **only three changed bytes** in the 2 MiB image. Original sums
`0x0A3E1CEC` / `0x2D8` become `0x0A3E1CCC` / `0x2B8`. Image length,
instructions, vectors, bootloader and firmware version are unchanged.
The edit is not intended to change mowing behavior or show on the normal
screen; readback establishes that it was installed.

| Image | SHA-256 |
| --- | --- |
| Original | `5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9` |
| Candidate | `edd6c94348e5783bf8a7b6022ab92fcc4982624218b7dc252073e3fe12f89952` |

Static evidence:
`firmware-research/private/first-write-analysis-20261023/random-assert-reference-review.json`,
its companion `.txt`, and `assertion-log-forwarding.txt`.

## Programming scope

Flash programming erases whole sectors. Only these two sectors are permitted;
their original and candidate contents are saved in full:

| Sector | Address | Bytes | Contents changed |
| --- | --- | --- | --- |
| 6 | `0x08040000` | 131,072 | Diagnostic text |
| 23 | `0x081E0000` | 131,072 | Application-validation footer |

A normal cycle performs four erases/writes: candidate 6, candidate 23,
original 6, original 23. Every other sector is compared with the original.
There are no option-byte, protection, mass-erase, OTP, external-storage,
map-reset or other-board operations. Normal flash-controller unlocking inside
the driver is separate from changing readout protection, which stays level 0.

Artifacts:
`firmware-research/private/first-write-test-20261023/artifacts/` contains
`original-full.bin`, `candidate-full.bin`, both versions of sectors 06/23,
and `artifact-manifest.json`. Earlier original captures and backup ZIPs remain
unchanged. These are raw main-MCU images, not a signed Husqvarna package or
a complete multi-board restore.

## Live sequence

1. Validate pinned image, sector, source and tool hashes. Confirm the recorded
   Pico serial and WinUSB interface. The host runner defaults to offline
   validation, with no USB or target access.
2. Attach using the validated real Cortex-M target. Confirm MCU identity,
   flash geometry, protection and original vectors. Save temporary debug
   settings and enable watchdog freezing while halted.
3. Use SYSRESETREQ with `reset init` to hold the known bootloader entry.
   Confirm PC/MSP, real hardware halt and disabled flash caches before erase.
   Read all 2 MiB and require the exact original image.
4. Erase/write sectors 6 and 23 only. Compare each sector, then all 2 MiB
   with the candidate before booting it.
5. Reset-halt at the original bootloader and resume. Observe application VTOR
   `0x08020000` within 30 seconds, then read all 2 MiB again. Require the exact
   candidate. This proves startup, not complete application health.
6. Automatically repeat with the original sector images. Require the exact
   original before and after startup. Restore temporary debug settings.
   The host independently hashes all required readbacks and checks the
   sector/reset sequence and completion markers.
7. Owner checks normal screen response/no new error. Keep the mower powered
   and Pico connected between software checks if desired. Power down before
   wiring changes. Motor outputs stay unplugged throughout.

The controller permits at most four sector writes and four resets per cycle,
with no automatic retry. Any native failure after erasing begins leaves the
processor halted, retains watchdog freezing and prints
`RESTORE_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED`. Keep power and the Pico
connected while the log is reviewed. A separate fixed `restore` mode can
recover partial writes to sectors 6/23 but refuses changes elsewhere.
It is not automatically launched after an unexplained failure.

Software reset and this diagnostic erase/program/restore cycle passed.
There is still no hardware-reset wire. The data-only edit preserves the known
bootloader/SWD code; recovery from an interrupted write or unreachable
application remains a separate, untested condition.

## Setup used for the cycle

With all power off, retain F/red to Pico GP2 and B/blue to GP3 through their
existing 1 kΩ resistors, plus I/white to Pico GND. Other mower leads and Pico
power/reset/UART pins stay disconnected and insulated. Mower USB stays
unplugged. CUT HEIGHT, both WHEEL and BLADE outputs remain unplugged.

First connect **only Pico USB**, leaving the mower battery disconnected.
After PC verification, reconnect the battery, power on, enter the PIN locally
and leave the mower stopped when asked. Check battery charge then; do not
begin with a low battery or change connections during programming. No new
wires are needed for this test.

## Scripts and offline evidence

- `firmware-research/prepare_first_write.py`: fixed three-byte image builder.
- `firmware-research/440iq_first_write_test.tcl`: bounded native cycle/restore.
- `firmware-research/first_write_host.py`: default offline hash validation;
  requires explicit `--execute --owner-ready` for target access.
- `firmware-research/private/first-write-test-20261023/execution-plan.json`:
  sealed source/tool/artifact hashes and test-log references.

**Passed offline: 8 builder checks, 8 host checks, 21 native Tcl cases.**
These cover corruption, identity/baseline mismatch, early reset/cache failure,
erase/write/readback failures, startup failure, interrupted-sector restoration,
cleanup and refusal to touch other sectors. Mocked hardware checks do not
count as live programming evidence. Logs: `host-builder-tests-01.txt` and
`offline-03/test-log.txt` in the private first-write folder. Earlier failed
preparation attempts are retained.

## Primary implementation references

- [Exact installed STM32 flash driver](https://github.com/openocd-org/openocd/blob/e5888bda3/src/flash/nor/stm32f2x.c)
- [OpenOCD flash command requirements](https://openocd.org/doc/html/Flash-Commands.html)
- [Exact Cortex-M reset and teardown](https://github.com/openocd-org/openocd/blob/e5888bda3/src/target/cortex_m.c)
- [Exact probe disconnect implementation](https://github.com/openocd-org/openocd/blob/e5888bda3/src/jtag/drivers/cmsis_dap.c)
- [ST STM32F469 cache register definitions](https://github.com/STMicroelectronics/cmsis-device-f4/blob/master/Include/stm32f469xx.h)
- [Official probe USB interfaces](https://github.com/raspberrypi/debugprobe/blob/debugprobe-v2.3.1/src/usb_descriptors.c)
