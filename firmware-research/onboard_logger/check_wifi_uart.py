"""Run the ARM handoff and exact native UART reopen against modeled peripherals."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct

from check_arm import ArmCore, FLASH, RAM, ROOT, STACK
from check_wifi_rom import FLAGS, ECO, INFO_REPLY, INFO_REQUEST, SYNC_REPLY, SYNC_REQUEST
from inspect_bindings import BASE, IMAGE_SHA, load
from inspect_wifi_boot import UartFixture, UART_DMA_CONTEXT, UART_TABLE
from unicorn import UC_HOOK_CODE, UC_PROT_EXEC, UC_PROT_READ
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1


LINK = RAM + 0x1000
LINK_BYTES = 120
DEADLINE_PREFIX, PREFIX_LIMIT = RAM + 0x1200, 128
ROM_PHASE = 10
PHASE = 74
RX_BUFFER, TX_BUFFER = 0x2001deb4, 0x2001eeb4
PORT_OPEN = UART_TABLE + 12
LINK_OPEN, PREVENT_RESTART = 0x2000679c, 0x20045d04
DMA = 0x40026000
RX, TX = DMA + 0x40, DMA + 0x70
UART = 0x40004c00
GPIOA, GPIOC, GPIOJ = 0x40020000, 0x40020800, 0x40022400
BOOT, RESET = 1 << 12, 1 << 15
ISER, ICER, ISPR, ICPR = 0xe000e100, 0xe000e180, 0xe000e200, 0xe000e280
DMA_IRQS, UART_IRQ = (1 << 13) | (1 << 15), 1 << 20
IDLE, TAKEOVER, BOOT_RESET, STRAP, SETTLE, EXCHANGE, DRAIN, REOPEN, DONE, RECOVERY = range(10)
NO_RESULT, ROM_RESULT, CANCELLED, DEADLINE, IO_FAULT, RESTORE_FAULT = range(6)
DMA_CH4, DMA_INC, DMA_CIRC, DMA_EN = 1 << 27, 1 << 10, 1 << 8, 1
UART_TX_DMA = 1 << 7
STOCK_BRR = 98


class Handoff(ArmCore):
    regions = ((RAM + 0x10000, 0x10000), (RAM + 0x40000, 0x10000), (0x40004000, 0x1000),
               (GPIOA, 0x4000), (DMA, 0x1000), (0xe000e000, 0x1000))

    def __init__(self, build, image, defaults):
        self.image = image
        self.pending = []
        self.effects = []
        self.reopen_count = 0
        self.baud_count = 0
        self.stuck_rx = False
        self.bad_restore_clock = False
        self.reject_side_effects = False
        self.now = 0
        super().__init__(build)
        self.symbols.update(native_port_read=0x08048490, native_port_write=0x080484ca)
        self.mem_write(UART_TABLE, defaults)
        self.mem_write(PORT_OPEN, b'\1')
        self.mem_write(LINK_OPEN, b'\1')
        # The stock DMA initializer reads config byte 9 into this field.
        self.mem_write(UART_DMA_CONTEXT + 8, image[0x0810e461 - BASE:0x0810e462 - BASE])
        for address, value in (
            (UART_TABLE + 4, 0x08010001), (UART_TABLE + 8, 0x08010003),
            (UART_DMA_CONTEXT + 4, UART_TABLE),
            (UART_DMA_CONTEXT + 0x10, 0x1000),
            (UART_DMA_CONTEXT + 0x28, TX_BUFFER),
            (0x20046f6c, 0x0810e458),
            (0x200471a8, 0x0810e458),
            (UART, 0xc0), (UART + 8, STOCK_BRR), (UART + 12, 0x202c), (UART + 20, 0xc0),
            (GPIOA, 0xa), (GPIOA + 0x20, 0x88), (GPIOC, 1 << 24), (GPIOJ, 1 << 30),
            (RX, DMA_CH4 | DMA_INC | DMA_CIRC | DMA_EN), (RX + 4, 4000),
            (RX + 8, UART + 4), (RX + 12, RX_BUFFER),
            (ISER, (1 << 13) | 4), (ISER + 4, UART_IRQ | 1),
        ):
            self.set32(address, value)

    def fresh_cpu(self):
        snapshots = [bytes(self.mem_read(address, size)) for address, size in self.regions] if self.cpu else []
        super().fresh_cpu()
        c = self.cpu
        c.mem_map(BASE, FLASH - BASE, UC_PROT_READ | UC_PROT_EXEC)
        c.mem_write(BASE, self.image[:FLASH - BASE])
        for address, size in self.regions:
            c.mem_map(address, size)
        for (address, _), previous in zip(self.regions, snapshots):
            c.mem_write(address, previous)
        self.native_return = None
        c.hook_add(UC_HOOK_CODE, self.boundary)

    def set32(self, address, value):
        self.mem_write(address, struct.pack('<I', value))

    def get32(self, address):
        return struct.unpack('<I', self.mem_read(address, 4))[0]

    def boundary(self, c, address, size, context):
        for target, value in self.pending:
            self.set32(target, value)
        self.pending.clear()
        if address == self.native_return:
            self.native_return = None
        if address == 0x0810e234:
            assert self.get32(GPIOJ + 0x14) & RESET and self.get32(GPIOC + 0x14) & BOOT == 0
            assert not (self.get32(RX) | self.get32(TX)) & DMA_EN
            assert self.mem_read(LINK_OPEN, 1) == b'\0' and self.mem_read(PREVENT_RESTART, 1) == b'\1'
            self.reopen_count += 1
            self.native_return = c.reg_read(UC_ARM_REG_LR) & ~1
        if address == 0x081388ea:
            assert c.reg_read(UC_ARM_REG_R0) == 0
            assert c.reg_read(UC_ARM_REG_R1) == (460800 if self.native_return else 115200)
            self.baud_count += 1
        if address == 0x08057e8a:
            target = c.reg_read(UC_ARM_REG_R0)
            assert STACK - 1024 <= target <= STACK - 16
            pclk1 = 42_000_000 if self.bad_restore_clock and self.native_return else 45_000_000
            c.mem_write(target, struct.pack('<IIII', 180_000_000, 180_000_000, pclk1, 90_000_000))
        elif address not in (0x0803fa7c, 0x080371a4, 0x080371cc):
            return
        # Logging and the stock ring's RTOS critical-section boundaries are
        # isolated here. The pin setup, baud, DMA and reopen code still executes.
        c.reg_write(UC_ARM_REG_PC, c.reg_read(UC_ARM_REG_LR))

    def write(self, c, access, address, size, value, context):
        if not self.reject_side_effects and self.native_return is None and size == 4:
            if address == TX and value & DMA_EN:
                assert not self.get32(UART + 20) & UART_TX_DMA, 'UART TX DMA request preceded stream enable'
            if address == UART + 20 and value & UART_TX_DMA:
                assert self.get32(TX) & DMA_EN, 'UART TX DMA request preceded stream enable'
        if self.reject_side_effects:
            super().write(c, access, address, size, value, context)
        elif (address, size) in ((GPIOC + 0x18, 4), (GPIOJ + 0x18, 4)):
            pin = BOOT if address == GPIOC + 0x18 else RESET
            assert value in (pin, pin << 16)
            target = address - 4
            self.pending.append((target, (self.get32(target) | value & 0xffff) & ~(value >> 16)))
            self.effects.append((self.now, 'boot' if pin == BOOT else 'reset', value == pin))
        elif size == 4 and address in (ISER, ISER + 4, ICER, ICER + 4, ICPR, ICPR + 4):
            bank = address & 4
            allowed = UART_IRQ if bank else DMA_IRQS
            assert value & ~allowed == 0
            if address < ICER:
                self.pending.append((address, self.get32(address) | value))
            elif address < ICPR:
                self.pending.append((ISER + bank, self.get32(ISER + bank) & ~value))
            else:
                self.pending.append((ISPR + bank, self.get32(ISPR + bank) & ~value))
        elif size == 4 and address in (DMA + 8, DMA + 12):
            assert value & ~(0x3d << 16 if address == DMA + 8 else 0x3d) == 0
            self.pending.append((address - 8, self.get32(address - 8) & ~value))
        elif size == 4 and (RX <= address <= RX + 0x14 or TX <= address <= TX + 0x14):
            stream = RX if address < TX else TX
            enabled = self.get32(stream) & DMA_EN
            if enabled:
                assert address == stream and value == (self.get32(stream) & ~DMA_EN), 'Reconfigured active DMA'
                if self.stuck_rx and stream == RX:
                    self.pending.append((RX, value | DMA_EN))
            elif address == TX and value & DMA_EN:
                assert self.get32(TX + 12) == TX_BUFFER and self.get32(TX + 8) == UART + 4
                data = bytes(self.mem_read(TX_BUFFER, self.get32(TX + 4)))
                self.effects.append((self.now, 'tx', data))
        elif address == UART and size == 2:
            # Status writes can clear CTS, LBD, TC and RXNE. They do not set
            # error bits or modify TXE. The fixture has no byte in DR here.
            self.pending.append((address, self.get32(address) & (value | ~0x360)))
        elif (UART < address and address + size <= UART + 0x18 or
              size == 1 and address in (PORT_OPEN, LINK_OPEN, PREVENT_RESTART)):
            pass
        elif self.native_return is not None and (
            GPIOA <= address < GPIOA + 0x28 or
            0x40023800 <= address < 0x40023890 or
            UART_TABLE <= address < UART_TABLE + 0x24 or
            UART_DMA_CONTEXT <= address < UART_DMA_CONTEXT + 0x38 or
            address in (0xe000e40f, 0xe000e40d)
        ):
            pass
        else:
            super().write(c, access, address, size, value, context)

    def phase(self):
        return self.mem_read(LINK + PHASE, 1)[0]

    def outcome(self):
        return self.mem_read(LINK + PHASE + 1, 1)[0]

    def begin(self, now=0, stopped=True, address=LINK, allowed=True):
        self.now = now
        self.reject_side_effects = not allowed
        try:
            return self.call('rml_wifi_uart_begin', address, now, stopped,
                             writes=((LINK, LINK + LINK_BYTES),) if allowed else ())
        finally:
            self.reject_side_effects = False

    def step(self, now, expected, stopped=True):
        self.now = now & 0xffffffff
        phase = self.call('rml_wifi_uart_step', LINK, self.now, stopped, DEADLINE_PREFIX,
                           writes=((LINK, LINK + LINK_BYTES), (TX_BUFFER, TX_BUFFER + 46),
                                   (DEADLINE_PREFIX, DEADLINE_PREFIX + PREFIX_LIMIT)))
        assert phase == self.phase() == expected, (self.now, expected, phase, self.outcome())

    def bytes_from_radio(self, data):
        count = self.get32(RX + 4)
        assert self.get32(RX + 12) == RX_BUFFER and 0 < len(data) <= count
        self.mem_write(RX_BUFFER + 1024 - count, data)
        self.set32(RX + 4, count - len(data))
        if count == len(data):
            self.set32(RX, self.get32(RX) & ~DMA_EN)

    def tx_complete(self):
        assert self.get32(TX) & DMA_EN and self.get32(UART + 20) & UART_TX_DMA
        self.set32(TX, self.get32(TX) & ~DMA_EN)
        self.set32(TX + 4, 0)
        self.set32(UART, self.get32(UART) | 0xc0)

    def boot(self, start=0):
        assert self.begin(start) and self.phase() == TAKEOVER
        assert self.mem_read(PORT_OPEN, 1) == b'\0'
        assert self.mem_read(LINK_OPEN, 1) == b'\0' and self.mem_read(PREVENT_RESTART, 1) == b'\1'
        assert (self.get32(ISER), self.get32(ISER + 4)) == (4, 1)
        self.step(start + 1, BOOT_RESET)
        assert self.get32(UART + 8) == 391 and self.get32(UART + 12) == 0x200c
        self.bytes_from_radio(b'ESP-ROM\r\n')
        self.step(start + 10, BOOT_RESET)
        self.step(start + 11, STRAP)
        self.step(start + 20, STRAP)
        self.step(start + 21, SETTLE)
        self.step(start + 40, SETTLE)
        self.step(start + 41, EXCHANGE)
        assert self.effects == [
            ((start + 1) & 0xffffffff, 'boot', True),
            ((start + 1) & 0xffffffff, 'reset', True),
            ((start + 11) & 0xffffffff, 'reset', False),
            ((start + 21) & 0xffffffff, 'boot', False),
            ((start + 41) & 0xffffffff, 'tx', SYNC_REQUEST)]

    def restore(self, started, expected):
        self.step(started + 9, DRAIN, stopped=False)
        self.step(started + 10, REOPEN, stopped=False)
        self.step(started + 11, DONE, stopped=False)
        assert self.outcome() == expected
        assert self.mem_read(PORT_OPEN, 1) == b'\1' and self.get32(UART + 8) == STOCK_BRR
        assert self.get32(RX + 12) == RX_BUFFER and self.get32(RX + 4) == 4096
        assert self.get32(UART_DMA_CONTEXT + 12) == 4096
        assert self.get32(UART_DMA_CONTEXT + 0x24) == self.get32(UART_DMA_CONTEXT + 0x2c) == TX_BUFFER
        assert self.mem_read(LINK_OPEN, 1) == b'\1' and self.mem_read(PREVENT_RESTART, 1) == b'\0'
        assert self.get32(UART + 20) & 0xc0 == 0xc0
        assert self.get32(GPIOC + 0x14) & BOOT == self.get32(GPIOJ + 0x14) & RESET == 0
        assert (self.get32(ISER), self.get32(ISER + 4)) == ((1 << 13) | 4, UART_IRQ | 1)
        assert self.reopen_count == 1
        before = self.effects[:]
        self.step(started + 20, DONE)
        assert not self.begin((started + 21) & 0xffffffff, allowed=False)
        assert self.effects == before and self.reopen_count == 1


def check(build):
    manifest = json.loads((build / 'manifest.json').read_bytes())
    for name, digest in manifest['source_sha256'].items():
        path = ROOT.parents[1] / 'app/server/onboard_protocol.py' if name == 'onboard_protocol.py' else ROOT / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, 'Stale build ' + name
    image, _ = load()
    native = UartFixture(image)
    native.call(0x08137f58)
    defaults = bytes(native.cpu.mem_read(UART_TABLE, 0x70))
    assert struct.unpack_from('<II', defaults, 0x10) == (RX_BUFFER, TX_BUFFER)
    assert struct.unpack_from('<III', image, 0x080487ac - BASE) == (0x22, 0x0811080c, 0)
    assert struct.unpack_from('<I', image, 0x08048580 - BASE)[0] + 0x22 * 16 == LINK_OPEN

    link = Handoff(build, image, defaults)
    assert not link.begin(stopped=False, allowed=False)
    assert not link.begin(address=0x10001000, allowed=False)
    assert not link.begin(address=LINK + 1, allowed=False)
    for address, value in ((UART_TABLE, 0x40004400), (TX, DMA_EN),
                           (UART_DMA_CONTEXT + 0x24, 1), (RX + 12, LINK),
                           (LINK_OPEN, 0), (PREVENT_RESTART, 1),
                           (GPIOJ + 0x14, RESET), (UART, 0x80)):
        before = link.get32(address)
        link.set32(address, value)
        assert not link.begin(allowed=False) and link.phase() == IDLE
        assert link.mem_read(PORT_OPEN, 1) == b'\1' and not link.effects
        link.set32(address, before)

    link.boot()
    for name in ('native_port_read', 'native_port_write'):
        before = bytes(link.mem_read(RX_BUFFER, 1024)), link.get32(RX + 4), link.get32(TX + 4)
        assert link.call(name, 0x22, RAM + 0x4000, 32) == 0
        assert before == (bytes(link.mem_read(RX_BUFFER, 1024)), link.get32(RX + 4), link.get32(TX + 4))
    link.tx_complete()
    link.bytes_from_radio(SYNC_REPLY * 7 + SYNC_REPLY[:4])
    link.step(43, EXCHANGE)
    assert link.effects[-1][2] == SYNC_REQUEST
    link.bytes_from_radio(SYNC_REPLY[4:])
    link.step(46, EXCHANGE)
    assert link.effects[-1] == (46, 'tx', INFO_REQUEST)
    link.tx_complete()
    link.bytes_from_radio(INFO_REPLY)
    link.step(50, DRAIN)
    assert link.mem_read(LINK + ROM_PHASE, 1)[0] == 4
    assert struct.unpack('<II', link.mem_read(LINK, 8)) == (FLAGS, ECO)
    link.restore(50, ROM_RESULT)

    silent = Handoff(build, image, defaults)
    start = 0xffffffec
    silent.boot(start)
    silent.tx_complete()
    silent.step(start + 399, EXCHANGE)
    silent.step(start + 400, DRAIN)
    assert silent.mem_read(LINK + ROM_PHASE, 1)[0] == 8
    silent.restore(start + 400, DEADLINE)

    cancelled = Handoff(build, image, defaults)
    assert cancelled.begin()
    cancelled.step(1, BOOT_RESET)
    cancelled.step(2, DRAIN, stopped=False)
    cancelled.restore(2, CANCELLED)
    assert all(effect[1] != 'tx' for effect in cancelled.effects)

    delayed = Handoff(build, image, defaults)
    delayed.stuck_rx = True
    assert delayed.begin()
    delayed.step(6, TAKEOVER)
    assert not delayed.effects and delayed.baud_count == 0
    delayed.set32(RX, delayed.get32(RX) & ~DMA_EN)
    delayed.stuck_rx = False
    delayed.step(7, BOOT_RESET)
    delayed.step(8, DRAIN, stopped=False)
    delayed.restore(8, CANCELLED)

    dma_error = Handoff(build, image, defaults)
    dma_error.boot()
    dma_error.set32(DMA, (1 << 19) | 1)
    dma_error.step(42, DRAIN)
    dma_error.restore(42, IO_FAULT)
    assert dma_error.get32(DMA) == 1, 'Cleared an unrelated DMA stream flag'

    stuck = Handoff(build, image, defaults)
    stuck.boot()
    stuck.stuck_rx = True
    stuck.step(42, DRAIN, stopped=False)
    stuck.step(52, RECOVERY, stopped=False)
    stuck.step(1000, RECOVERY)
    assert stuck.outcome() == RESTORE_FAULT and stuck.reopen_count == 0
    assert stuck.get32(GPIOJ + 0x14) & RESET and stuck.get32(GPIOC + 0x14) & BOOT == 0
    assert stuck.get32(RX + 12) == RX_BUFFER and stuck.get32(UART + 20) & 0xc0 == 0
    assert (stuck.get32(ISER), stuck.get32(ISER + 4)) == (4, 1)
    assert stuck.mem_read(LINK_OPEN, 1) == b'\0' and stuck.mem_read(PREVENT_RESTART, 1) == b'\1'

    wrong_baud = Handoff(build, image, defaults)
    wrong_baud.bad_restore_clock = True
    assert wrong_baud.begin()
    wrong_baud.step(1, DRAIN, stopped=False)
    wrong_baud.step(11, REOPEN)
    wrong_baud.step(12, RECOVERY)
    wrong_baud.step(20, RECOVERY)
    assert wrong_baud.outcome() == RESTORE_FAULT and wrong_baud.reopen_count == 1
    assert wrong_baud.mem_read(PORT_OPEN, 1) == b'\0' and wrong_baud.get32(GPIOJ + 0x14) & RESET

    lost_lease = Handoff(build, image, defaults)
    lost_lease.boot()
    lost_lease.mem_write(PORT_OPEN, b'\1')
    before = lost_lease.effects[:], lost_lease.get32(RX), lost_lease.get32(TX)
    lost_lease.step(42, RECOVERY)
    assert before == (lost_lease.effects, lost_lease.get32(RX), lost_lease.get32(TX))
    assert lost_lease.outcome() == RESTORE_FAULT and lost_lease.reopen_count == 0

    return {'status': 'ARM_UART4_HANDOFF_NATIVE_REOPEN_MODELED',
            'main_sha256': IMAGE_SHA, 'arm_blob_sha256': hashlib.sha256(link.text).hexdigest(),
            'checker_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'checks': ['ineligible ownership', 'native IPort read and write gated', 'success',
                       'silent radio and tick wrap', 'STOP lost', 'delayed DMA stop', 'DMA error',
                       'stuck DMA', 'wrong restore baud', 'ownership changed'],
            'scope': 'ARM handoff and native driver with modeled MMIO, clocks and isolated RTOS/log calls. No live trial.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    if not build.is_relative_to((ROOT.parent / 'private/onboard-logging-20261103').resolve()):
        parser.error('Build must be an existing private offline build')
    result = check(build)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    report = build / f'wifi-uart-check-{stamp}.json'
    with report.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, indent=2) + '\n')
    print(json.dumps({**result, 'output': str(report)}))


if __name__ == '__main__':
    main()
