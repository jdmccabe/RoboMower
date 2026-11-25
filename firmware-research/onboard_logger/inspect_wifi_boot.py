"""Trace the exact Main 112.3 Wi-Fi boot/reset sequence without hardware access."""
import argparse
import json
from pathlib import Path
import struct

from inspect_bindings import BASE, IMAGE_SHA, MODEL_SHA, STACK, NativeFixture, digest, load
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2


EVENT_HANDLER = 0x0817d570
WIFI_STATE = 0x20045ce0
STATE_SIZE = 0x30
STATE_OFFSET = 3
PREVENT_RESTART = 0x24
TIMER_HANDLE = 0x1234
OUTPUT_TABLE = 0x08079eb4
BOOT_PIN, RESET_PIN = 6, 17
UART_TABLE = 0x20043cec
UART_TABLE_INITIALIZED = 0x2001deb0
UART_DMA_CONTEXT = 0x20042be0
UART4 = 0x40004c00
UART4_CR3 = UART4 + 0x14


class BootFixture(NativeFixture):
    def __init__(self, image, state, pins):
        super().__init__(image)
        self.pins = pins
        self.effects = []
        self.cpu.mem_map(0x40020000, 0x3000)
        self.cpu.mem_write(WIFI_STATE, state)
        self.cpu.hook_add(UC_HOOK_CODE, self.boundary)

    def boundary(self, cpu, address, size, context):
        r0, r1, r2 = [cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)]
        if address == 0x0803fd98:
            # DigitalOutput has already been initialized in this fixture.
            cpu.reg_write(UC_ARM_REG_R0, 1)
        elif address == 0x0803695c:
            assert (r0, r2) == (TIMER_HANDLE, 0), 'Unexpected timer or repeat mode'
            self.effects.append(('timer', r1))
        elif address == 0x08035d2c:
            assert r0 == WIFI_STATE + 0xc, 'Unexpected status publisher'
            self.effects.append(('wifi_status', r2))
        elif address == 0x0810e234:
            assert r0 == 0, 'Unexpected UART reopened by the normal restart'
            self.effects.append(('uart_reopen', r0))
        elif address == 0x0810e3b8:
            self.effects.append(('uart_set_baud', r0, r1))
        else:
            return
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def write(self, cpu, access, address, size, value, context):
        if address in self.pins:
            pin, asserted, mask = self.pins[address]
            assert size == 2 and value == mask, 'Unexpected GPIO write width or mask'
            self.effects.append(('pin', pin, asserted))
        elif (address - WIFI_STATE, size) in ((STATE_OFFSET, 1), (0x1c, 1)):
            return
        else:
            super().write(cpu, access, address, size, value, context)


class UartFixture(NativeFixture):
    def __init__(self, image, defaults=None):
        super().__init__(image)
        self.closing = defaults is not None
        self.effects = []
        if self.closing:
            self.cpu.mem_map(0x40004000, 0x1000)
            self.cpu.mem_write(UART_TABLE, defaults)
            self.cpu.mem_write(UART_DMA_CONTEXT + 4, struct.pack('<I', UART_TABLE))
            self.cpu.mem_write(UART_TABLE + 0xc, b'\1')
            self.cpu.mem_write(UART4_CR3, struct.pack('<H', 0x1c0))
            self.cpu.hook_add(UC_HOOK_CODE, self.pin_close, begin=0x08138674, end=0x08138674)

    def pin_close(self, cpu, address, size, context):
        assert cpu.reg_read(UC_ARM_REG_R0) == 0, 'Unexpected UART pin-close port'
        self.effects.append(('pin_close', 0))
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def write(self, cpu, access, address, size, value, context):
        if self.closing:
            if address == UART4_CR3 and size == 2:
                self.effects.append(('uart4_cr3', value))
                return
            if address == UART_TABLE + 0xc and size == 1:
                self.effects.append(('port_open', value))
                return
        elif UART_TABLE <= address and address + size <= UART_TABLE + 0x70:
            return
        elif (address, size, value) == (UART_TABLE_INITIALIZED, 1, 1):
            return
        super().write(cpu, access, address, size, value, context)


class PolledConfigFixture(NativeFixture):
    def __init__(self, image, defaults, cr1):
        super().__init__(image)
        self.cpu.mem_map(0x40004000, 0x1000)
        self.cpu.mem_write(UART_TABLE, defaults)
        self.cpu.mem_write(UART4 + 0xc, struct.pack('<H', cr1))
        self.cpu.mem_write(UART4_CR3, struct.pack('<H', 0x100))
        self.cpu.hook_add(UC_HOOK_CODE, self.clocks, begin=0x08057e8a, end=0x08057e8a)

    def clocks(self, cpu, address, size, context):
        out = cpu.reg_read(UC_ARM_REG_R0)
        assert STACK - 1024 <= out <= STACK - 16
        cpu.mem_write(out, struct.pack('<4I', 180_000_000, 180_000_000, 45_000_000, 90_000_000))
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def write(self, cpu, access, address, size, value, context):
        if size == 2 and address - UART4 in (0, 8, 12, 16, 20):
            return
        if size == 4 and address == UART4 + 0xc:
            return
        super().write(cpu, access, address, size, value, context)


def inspect():
    image, model = load()
    enums = next(row['enums'] for row in model['types'] if row['name'] == 'tIDigitalOutput_PinIndex')
    pin_names = {int(entry['value']): entry['key'] for entry in enums}
    assert pin_names[BOOT_PIN] == 'IDIGITALOUTPUTCFG_BLE_WIFI_FW_UPGRADE'
    assert pin_names[RESET_PIN] == 'IDIGITALOUTPUTCFG_RESET_BLE_WIFI'
    pins = {}
    for pin, port, mask in ((BOOT_PIN, 0x40020800, 0x1000), (RESET_PIN, 0x40022400, 0x8000)):
        index, gpio, bits, inverted = struct.unpack_from('<IIH3xB', image, OUTPUT_TABLE - BASE + 16 * pin)
        assert (index, gpio, bits, inverted) == (pin, port, mask, 0)
        pins[port + 0x18] = (pin, True, mask)
        pins[port + 0x1a] = (pin, False, mask)

    state = bytearray(STATE_SIZE)
    struct.pack_into('<I', state, 0x14, TIMER_HANDLE)
    struct.pack_into('<I', state, 0x20, 5)
    trace = []

    def event(number, before, after, effects):
        nonlocal state
        assert state[STATE_OFFSET] == before
        fixture = BootFixture(image, bytes(state), pins)
        fixture.call(EVENT_HANDLER, number)
        state = bytearray(fixture.cpu.mem_read(WIFI_STATE, STATE_SIZE))
        assert (state[STATE_OFFSET], fixture.effects) == (after, effects), (number, before, state[STATE_OFFSET], fixture.effects)
        trace.append({'event': number, 'from_state': before, 'to_state': after, 'effects': fixture.effects})

    event(3, 0, 3, [('pin', BOOT_PIN, True), ('pin', RESET_PIN, True), ('timer', 10)])
    event(0, 3, 4, [('pin', RESET_PIN, False), ('timer', 10)])
    event(0, 4, 5, [('pin', BOOT_PIN, False), ('wifi_status', 2), ('timer', 10)])
    event(0, 5, 0, [('timer', 5000)])
    state[PREVENT_RESTART] = 1
    event(1, 0, 0, [])
    state[PREVENT_RESTART] = 0
    event(1, 0, 1, [('pin', RESET_PIN, True), ('uart_reopen', 0), ('timer', 10)])
    event(0, 1, 0, [('pin', RESET_PIN, False), ('wifi_status', 0), ('timer', 5000)])

    fixture = BootFixture(image, bytes(state), pins)
    fixture.call(0x0817d374, 115200)
    assert fixture.effects == [('uart_set_baud', 0, 115200)]
    assert struct.unpack_from('<I', image, 0x081389bc - BASE)[0] == UART_TABLE_INITIALIZED
    uart = UartFixture(image)
    uart.call(0x08137f58)
    defaults = bytes(uart.cpu.mem_read(UART_TABLE, 0x70))
    uart_base, = struct.unpack_from('<I', defaults)
    baud, = struct.unpack_from('<I', defaults, 0x1c)
    assert (uart_base, baud, defaults[0x20]) == (UART4, 460800, 0)
    uart = UartFixture(image, defaults)
    uart.call(0x0810e19c, 0)
    assert uart.effects == [('uart4_cr3', 0x180), ('uart4_cr3', 0x100), ('pin_close', 0), ('port_open', 0)]
    for cr1 in (0x200c, 0x21fc):
        polled = PolledConfigFixture(image, defaults, cr1)
        polled.call(0x081388ea, 0, 115200)
        assert struct.unpack('<4I', bytes(polled.cpu.mem_read(UART4 + 8, 16))) == (0x187, cr1 | 0x20, 0, 0)
    return {
        'status': 'NATIVE_WIFI_BOOT_AND_RESTART_SEQUENCE_EMULATED',
        'main_sha256': IMAGE_SHA, 'model_sha256': MODEL_SHA,
        'source_sha256': digest(Path(__file__).read_bytes()),
        'event_handler': hex(EVENT_HANDLER),
        'boot_reset_gpio': {'upgrade': 'PC12', 'reset': 'PJ15'},
        'events': trace,
        'uart': {'port': 0, 'default_base': hex(uart_base), 'default_baud': baud, 'driver_mode': 'DMA',
                 'close_effects': uart.effects,
                 'close_scope': 'Exact native wrapper and DMA request removal with synthetic CR3. Pin teardown is intercepted.',
                 'polled_config': {'requested_baud': 115200, 'synthetic_pclk1_hz': 45000000, 'brr': 0x187,
                                   'prior_cr1_interrupt_bits_preserved': True, 'rxne_interrupt_enabled': True}},
        'scope': 'Exact Main instructions with synthetic timer and scheduler boundaries and captured GPIO writes. No physical GPIO, radio, serial exchange or flash operation.'
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Preserve earlier Wi-Fi boot evidence')
    result = inspect()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as receipt:
        receipt.write(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'events': len(result['events']), 'output': str(args.output)}))


if __name__ == '__main__':
    main()
