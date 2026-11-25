# 440 iQ controlled reset/recovery test

Date: October 23, 2026. **Status: passed on the unchanged mower firmware.**

## Live result

One explicit SYSRESETREQ reset-halt request stopped the processor at PC
`0x0801F164`, MSP `0x10000810`: the saved bootloader's initial vector values.
After resume, application VTOR returned to `0x08020000`. A complete 2 MiB
readback is byte-for-byte identical to both original firmware backups:

```text
5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9
```

All temporary debug/watchdog/vector-catch settings read back at their saved
values after cleanup. The owner confirms the screen responds normally, no
new error, battery disconnected and Pico USB unplugged; motor outputs remain
unplugged. No firmware erase/program or protection command was issued.

The result establishes debug control before startup of the known image.
It is not an erase/program/restore test or proof of access to an unreachable
device whose software has disabled SWD.

Evidence: `result.json`, `reset-recovery-attempt-01.txt`, and
`post-reset-flash-attempt-01.bin` in
`firmware-research/private/reset-recovery-20261023/`.
The verified bundle is `440iq-reset-recovery-evidence-20261023.zip` in that folder.

## Scope

This checks software reset and debug access at the original bootloader entry
on the unchanged main-controller image. It does not erase/program flash,
change protection, or establish recovery when SWD is disabled by software.

## Connection and test

With both devices unpowered: F/red -> Pico GP2 and B/blue -> GP3 through
their existing 1 kΩ resistors; I/white -> GND. All other mower leads, Pico
power pins, GP1 reset and UART stay disconnected. Keep CUT HEIGHT, both WHEEL
and BLADE motor outputs unplugged. Mower USB stays unplugged.

Connect Pico USB first and verify its serial `E664B012CF6C1E37` and WinUSB
driver. Then reconnect the mower battery, turn on, enter its PIN locally
and leave stopped. No probe initialization occurs before power confirmation.

The test gates on exact chip/flash/option registers, boot/application vectors,
the original application footer and application VTOR. It then:

1. Saves low-power debug, watchdog-freeze and post-attachment DEMCR values.
2. Enables temporary low-power debug and watchdog freeze while halted.
3. Makes one OpenOCD `reset halt` request using `sysresetreq`, with no NRST wire.
4. Requires hardware halt plus PC `0x0801F164` and MSP `0x10000810` to show
   interception before the known bootloader's first instruction.
5. Resumes and waits up to 30 seconds for application VTOR `0x08020000`.
6. Reads the full 2 MiB flash and compares it with both saved original copies.
7. Restores the saved temporary debug settings and checks owner-visible operation.

The script contains no reset retry or flash erase/write command. Failure
cleanup attempts to resume a halted processor and restore debug settings.
Unreachable hardware requires owner power cycling; a timeout is not a pass.

## Validation and evidence

Sixteen offline Jim Tcl fault-injection cases passed: normal operation,
identity/footer mismatch, already halted, temporary-setting failure, partial
reset failure, wrong PC/MSP, false halt, failed resume, early application halt,
application-start timeout, changed footer, failed dump, halt during dump and
failed register restoration. These are host tests, not physical reset evidence.

Source: `firmware-research/440iq_reset_recovery_check.tcl`.
Evidence folder: `firmware-research/private/reset-recovery-20261023/`.
The original image SHA-256 is
`5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9`.
Both baseline images were rehashed before preparing this experiment.

The OpenOCD executable identifies its upstream revision as `e5888bda3`.
Source review at that revision confirms the SYSRESETREQ reset path and
reset vector catch; the existing configuration has no reset-init event hook.

- [OpenOCD reset implementation at the executable's upstream revision](https://github.com/openocd-org/openocd/blob/e5888bda3/src/target/cortex_m.c)
- [OpenOCD Cortex-M software-reset documentation](https://openocd.org/doc/html/Architecture-and-Core-Commands.html)

This successful test does not prove an erase/program/restore cycle or
recovery after debug-pin reconfiguration, protection changes or lost power.
Those remain distinct from catching a reset of this known image.
