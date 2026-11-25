"""Execute the scheduled probe through the archived GTM timer dispatcher."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct

from check_wifi_uart import Handoff, UartFixture, UART_TABLE, ROOT, RAM, STACK
from check_wifi_uart import BOOT, RESET, DMA, GPIOC, GPIOJ, UART, RX, TX, RX_BUFFER, PREFIX_LIMIT
from check_wifi_rom import FLAGS, ECO, INFO_REPLY, INFO_REQUEST, SYNC_REPLY, SYNC_REQUEST
from inspect_bindings import BASE, IMAGE_SHA, load
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3


DESCRIPTOR = 0x20022ab4 + 8 * 28
HEAP, FREE, HEAP_END = 0x20009698, 0x200096b0, 0x2001dea8
HANDLE, FRAME, INPUT, REPLY = RAM + 0xd000, RAM + 0x1000, RAM + 0x1100, 0x08010000
STOCK_POLL = 0x08139399
REPLY_SCHEMA = struct.Struct('<23I')
MAGIC, INDEX = 0x31525052, 0x524d5504
CONTEXT_BYTES = 360
HEAP_BYTES = 1024
STOP_GET, POWER_GET, BATTERY_GET, TICK_GET = 0x08082208, 0x0803eb66, 0x0809f266, 0x08041650
SCALARS = {STOP_GET: 2, 0x0808227a: 0, 0x080a9126: 0, POWER_GET: 1, 0x08103f2a: 1,
           BATTERY_GET: 28, 0x08103f32: 0, 0x0810420a: 0, 0x08104342: 0}
ARM, READ = (6154, 5), (4512, 2)
IDLE, ARMED, ACTIVE, FINISHED, REFUSED, RECOVERY = range(6)


class ProbeVM(Handoff):
    regions = Handoff.regions + ((0x20020000, 0x20000),)

    def __init__(self, build, image, defaults):
        self.level, self.scheduler_depth = 2, 0
        self.scalars = SCALARS.copy()
        self.reset_calls = self.stock_calls = self.timer_rearms = self.legacy_calls = self.alloc_calls = 0
        self.reply = None
        self.result_prefix = b''
        super().__init__(build, image, defaults)
        self.symbols.update(timer_dispatch=0x08040531)
        self.mem_write(0x200420be, b'\1')
        self.mem_write(0x20047225, b'\1')
        self.set32(0x200420ac, RAM + 0x6000)
        self.mem_write(DESCRIPTOR, struct.pack('<5I8B', 0, 0, STOCK_POLL, HANDLE, 1, 0, 1, 0, 1, 1, 0, 0, 0))
        self.mem_write(HANDLE + 0x18, struct.pack('<4I', 1, 0, DESCRIPTOR, 0x08040519))
        self.mem_write(HEAP, struct.pack('<6I', FREE, 0, HEAP_END, HEAP_BYTES, HEAP_BYTES, 0x80000000))
        self.mem_write(FREE, struct.pack('<2I', HEAP_END, HEAP_BYTES))

    def boundary(self, cpu, address, size, context):
        super().boundary(cpu, address, size, context)
        registers = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        r0, r1, r2, r3 = (cpu.reg_read(reg) for reg in registers)
        result = 0
        if address in self.scalars:
            result = self.scalars[address]
        elif address == 0x08031446:
            assert r0 == 0x1001
            result = self.level
        elif address == TICK_GET:
            result = self.now
        elif address == 0x0804157a:
            self.scheduler_depth += 1
        elif address == 0x0804158a:
            assert self.scheduler_depth > 0
            self.scheduler_depth -= 1
        elif address == 0x0804257c:
            assert self.scheduler_depth == 1 and r0 == CONTEXT_BYTES
            self.alloc_calls += 1
            return
        elif address == 0x08037334:
            raise AssertionError('Entered the stock allocator failure hook')
        elif address == STOCK_POLL & ~1:
            self.stock_calls += 1
        elif address in (0x08042d9c, 0x08042dc0):
            assert r0 == 0
        elif address == 0x08041f3a:
            assert (r0, r1, r2, r3) == (HANDLE, 1, self.now, 0)
            self.timer_rearms += 1
            result = 1
        elif address == 0x08042880:
            assert self.scalars[STOP_GET] == 2
            self.reset_calls += 1
        elif address in (0x081a7744, 0x0819d3da):
            assert self.level != 2 and (r0, r1) == (FRAME, REPLY | 1)
            self.legacy_calls += 1
        elif address == REPLY:
            assert r0 == FRAME and (r2 == 0 or REPLY_SCHEMA.size <= r2 <= REPLY_SCHEMA.size + PREFIX_LIMIT)
            self.reply = (r1, bytes(cpu.mem_read(r3, r2)) if r2 else b'')
        else:
            return
        cpu.reg_write(UC_ARM_REG_R0, result)
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def request(self, operation, value=None):
        self.reply = None
        if value is not None:
            self.set32(INPUT, value)
        self.mem_write(FRAME, struct.pack('<I4HI', 0x1001, *operation, 0, 0 if value is None else 4,
                                         0 if value is None else INPUT))
        name = 'rml_probe_arm' if operation == ARM else 'rml_probe_read'
        ranges = ((HEAP, HEAP + 24), (FREE, FREE + HEAP_BYTES), (DESCRIPTOR + 4, DESCRIPTOR + 12))
        self.call(name, FRAME, REPLY | 1, writes=ranges if operation == ARM else ())
        assert self.scheduler_depth == 0
        return self.reply

    def result(self):
        code, body = self.request(READ, INDEX)
        assert code == 0 and len(body) >= REPLY_SCHEMA.size
        values = REPLY_SCHEMA.unpack_from(body)
        self.result_prefix = body[REPLY_SCHEMA.size:]
        assert values[:2] == (MAGIC, 3) and len(self.result_prefix) == values[-1]
        return values[2:]

    def tick(self, now):
        self.now = now & 0xffffffff
        before = self.stock_calls, self.timer_rearms
        self.call('timer_dispatch', 0, DESCRIPTOR, writes=(
            (DESCRIPTOR + 4, DESCRIPTOR + 12), (DESCRIPTOR + 25, DESCRIPTOR + 26),
            (FREE + 8, FREE + 8 + CONTEXT_BYTES), (0x2001eeb4, 0x2001eeb4 + 46)))
        assert (self.stock_calls, self.timer_rearms) == (before[0] + 1, before[1] + 1)

    def boot(self, prefix=b''):
        assert self.result()[0] == IDLE
        assert self.request(ARM) == (0, b'') and self.alloc_calls == 1
        assert self.result()[0] == ARMED and not self.effects
        assert self.request(ARM) == (1, b'') and self.alloc_calls == 1
        self.tick(499)
        assert self.result()[0] == ARMED and not self.effects
        self.tick(500)
        assert self.result()[0] == ACTIVE and not self.effects
        for now in (501, 511, 521):
            self.tick(now)
        if prefix:
            self.bytes_from_radio(prefix)
        self.tick(541)
        assert self.effects[-1] == (541, 'tx', SYNC_REQUEST)

    def recovered(self, status=FINISHED):
        assert self.get32(DESCRIPTOR + 8) == STOCK_POLL
        assert self.get32(GPIOC + 0x14) & BOOT == 0 and self.get32(GPIOJ + 0x14) & RESET == 0
        assert self.get32(UART + 8) == 98 and self.reopen_count == 1
        result = self.result()
        assert result[0] == status and result[1] == 8
        assert self.request(ARM) == (1, b'') and self.alloc_calls == 1
        return result


def check(build):
    manifest = json.loads((build / 'manifest.json').read_bytes())
    raw = (build / 'radio-probe.bin').read_bytes()
    assert sha256(raw).hexdigest() == manifest['sha256']
    assert (build / 'core-flash.bin').read_bytes()[manifest['address'] - 0x081e0000:] == raw
    for name, digest in manifest['source_sha256'].items():
        assert sha256((ROOT / name).read_bytes()).hexdigest() == digest, 'Stale ARM build'
    image, _ = load()
    native = UartFixture(image)
    native.call(0x08137f58)
    defaults = bytes(native.cpu.mem_read(UART_TABLE, 0x70))

    def vm():
        return ProbeVM(build, image, defaults)

    # No host request occurs between arming the exchange and reading the final
    # result after each restart of the normal radio.
    success = vm()
    success.boot()
    success.tx_complete()
    success.bytes_from_radio(SYNC_REPLY * 8)
    success.tick(544)
    assert success.effects[-1] == (544, 'tx', INFO_REQUEST)
    success.tx_complete()
    success.bytes_from_radio(INFO_REPLY)
    for now in (550, 560, 561):
        success.tick(now)
    result = success.recovered()
    assert result[2:7] == (1, 4, FLAGS, ECO, 5) and result[10:17] == (0,) * 7
    assert result[17:] == (2, 0, 0, 0) and not success.result_prefix
    assert success.reset_calls == 0

    tx_fault = vm()
    tx_fault.boot()
    tx_fault.bytes_from_radio(bytes(117))
    tx_fault.tick(542)
    tx_fault.set32(UART, 0x80)
    tx_fault.set32(DMA, (0x10 << 16) | 1)
    tx_fault.set32(DMA + 4, 0x21 | 0x40)
    tx_fault.set32(TX + 4, 45)
    for now in (543, 553, 554):
        tx_fault.tick(now)
    result = tx_fault.recovered()
    assert result[2:4] == (4, 1) and result[8:10] == (117, 554)
    assert result[10:17] == (5, 0x80, 0x10, 0x21, 907, 45, 3)
    assert result[17:] == (1, 0, 0, 0) and not tx_fault.result_prefix
    assert tx_fault.get32(DMA) == 1 and tx_fault.get32(DMA + 4) == 0x40
    assert tx_fault.reset_calls == 0

    prefix = bytes(range(117))
    silent = vm()
    silent.boot(prefix)
    silent.tx_complete()
    silent.tick(899)
    silent.tick(900)
    assert silent.result()[0] == ACTIVE and not silent.result_prefix
    silent.mem_write(RX_BUFFER, b'\xff' * len(prefix))
    for now in (910, 911):
        silent.tick(now)
    result = silent.recovered()
    assert result[2:4] == (3, 8) and silent.reset_calls == 0
    assert result[10:17] == (5, 0xc0, 0, 0, 907, 0, 1), 'Missing UART/DMA state at SYNC deadline'
    assert result[17:] == (1, 117, 1, 117) and silent.result_prefix == prefix

    long_prefix = vm()
    long_prefix.boot(prefix)
    long_prefix.bytes_from_radio(bytes(range(117, 160)))
    long_prefix.set32(TX + 4, 12)
    long_prefix.set32(UART, 0x80)
    for now in (900, 910, 911):
        long_prefix.tick(now)
    result = long_prefix.recovered()
    assert result[2:4] == (3, 8) and result[8] == 117
    assert result[10:17] == (5, 0x80, 0, 0, 864, 12, 3)
    assert result[17:] == (1, 117, 1, PREFIX_LIMIT) and long_prefix.result_prefix == bytes(range(PREFIX_LIMIT))

    before_rom = vm()
    assert before_rom.request(ARM) == (0, b'')
    before_rom.tick(500)
    before_rom.set32(RX + 4, 907)
    before_rom.mem_write(RX_BUFFER, prefix)
    for now in (900, 910, 911):
        before_rom.tick(now)
    result = before_rom.recovered()
    assert result[2:4] == (3, 8) and result[10] == 1
    assert result[17:] == (0, 0, 0, 0) and not before_rom.result_prefix

    stopped_lost = vm()
    stopped_lost.boot()
    stopped_lost.scalars[STOP_GET] = 5
    for now in (542, 552, 553):
        stopped_lost.tick(now)
    assert stopped_lost.recovered()[2] == 2 and stopped_lost.reset_calls == 0

    fault = vm()
    fault.boot()
    fault.stuck_rx = True
    for now in (900, 910):
        fault.tick(now)
    assert fault.result()[0] == RECOVERY and fault.reset_calls == 1 and fault.reopen_count == 0
    assert fault.get32(DESCRIPTOR + 8) == STOCK_POLL
    fault.tick(911)
    assert fault.reset_calls == 1

    guards = vm()
    for scalar, value in ((STOP_GET, 5), (POWER_GET, 0), (BATTERY_GET, 24)):
        original = guards.scalars[scalar]
        guards.scalars[scalar] = value
        assert guards.request(ARM) == (1, b'') and guards.alloc_calls == 0
        guards.scalars[scalar] = original
    guards.set32(RAM + 0x3004, RAM + 0x7000)
    guards.mem_write(0x20039930, struct.pack('<IIB3x', RAM + 0x3000, 0x08040531, 0))
    assert guards.request(ARM) == (1, b'') and not guards.effects
    guards.mem_write(0x20039930, bytes(12))
    guards.level = 0
    assert guards.request(ARM) == (1, b'') and guards.request(READ, INDEX ^ 1) is None
    before = guards.legacy_calls
    guards.level = 3
    assert guards.request(ARM) is None and guards.legacy_calls == before + 1

    fragmented = vm()
    fragmented.set32(HEAP + 12, 768)
    for index in range(8):
        block = FREE + 112 * index
        fragmented.mem_write(block, struct.pack('<2I', block + 112 if index < 7 else HEAP_END, 96))
    assert fragmented.request(ARM) == (1, b'') and fragmented.alloc_calls == 0
    assert fragmented.result()[0] == IDLE and not fragmented.effects

    busy = vm()
    assert busy.request(ARM) == (0, b'')
    busy.set32(TX, 1)
    busy.tick(500)
    busy.tick(1500)
    assert busy.result()[0] == REFUSED and busy.get32(DESCRIPTOR + 8) == STOCK_POLL
    assert not busy.effects and busy.reset_calls == 0

    return {'status': 'SCHEDULED_ARM_RADIO_PROBE_VERIFIED_OFFLINE', 'main_sha256': IMAGE_SHA,
            'arm_sha256': manifest['sha256'], 'checker_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
            'uart_fixture_sha256': sha256((ROOT / 'check_wifi_uart.py').read_bytes()).hexdigest(),
            'symbols_sha256': sha256((build / 'symbols.json').read_bytes()).hexdigest(),
            'cases': ['ROM success', 'TX request order and fault register snapshot',
                      'SYNC deadline retains prefix and completed TX', 'deadline prefix cap and incomplete TX',
                      'deadline before ROM buffer initialization', 'STOP lost', 'stuck DMA native reset request',
                      'wrong task queue and readiness', 'fragmented heap', 'busy port expires'],
            'scope': 'Exact GTM dispatch, heap allocation, and UART reopen with modeled hardware and task primitives.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    directory = parser.parse_args().build.resolve(strict=True)
    assert directory.is_relative_to((ROOT.parent / 'private/onboard-logging-20261103').resolve())
    result = check(directory)
    with (directory / 'wifi-probe-check.json').open('x', encoding='utf-8') as out:
        json.dump(result, out, indent=2)
        out.write('\n')
    print(json.dumps(result))
