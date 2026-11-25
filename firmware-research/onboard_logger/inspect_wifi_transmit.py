"""Compare archived stock and diagnostic UART4 transmit setup in the emulator."""
import argparse
import json
from pathlib import Path
import struct

from check_wifi_probe import ProbeVM
from check_wifi_rom import SYNC_REQUEST
from check_wifi_uart import BOOT_RESET, CANCELLED, DMA, DRAIN, Handoff, LINK_OPEN, TX, TX_BUFFER, UART
from inspect_bindings import IMAGE_SHA, digest, load
from inspect_wifi_boot import PolledConfigFixture, UART_DMA_CONTEXT, UART_TABLE, UartFixture
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC


PROBE_SHA = 'd6602dc737e85c952d6d35e9b21a3f769b8457c33fdd99a43d827d4f0663ac3a'
CORE_SHA = '9b5d5b0c7067118a1566bc690f801eb32cfefd9e344f4e5ae8bb6fbc370f6cde'
SYMBOLS_SHA = 'b92c324cc9fe4d957bf4967b42f4ac3cd83057b44be72236e593f2ac86a5f62b'
INPUT = 0x20010000
SET_BAUD = 0x0817d374
PORT_WRITE = 0x080484ca
INIT_TX_RING = 0x0804fe90
DMA_CONFIG_POINTER = 0x200471a8
BAUD_PATH = (SET_BAUD, 0x0810e3b8, 0x08139020, 0x081388ea)
TRANSMIT_PATH = (PORT_WRITE, 0x0810e380, 0x08138fac, 0x0804ff78, 0x08139268, 0x0804ff0a,
                 0x0807ab48, 0x0807a9f4, 0x0807aad4, 0x0807ab48)


class StockTransmit(PolledConfigFixture):
    def __init__(self, image, defaults, reopened):
        super().__init__(image, defaults, 0x202c)
        self.cpu.mem_map(DMA, 0x1000)
        for start, length in ((UART_TABLE, 0x70), (UART_DMA_CONTEXT, 0x38),
                              (DMA_CONFIG_POINTER, 4), (LINK_OPEN, 16), (UART, 0x18), (DMA, 0x1000)):
            self.cpu.mem_write(start, bytes(reopened.mem_read(start, length)))
        self.path = []
        self.tx_enables = []
        for address in set(BAUD_PATH + TRANSMIT_PATH + (0x0803fa7c, 0x080371a4, 0x080371cc)):
            self.cpu.hook_add(UC_HOOK_CODE, self.boundary, begin=address, end=address)

    def boundary(self, cpu, address, size, context):
        if address in (0x0803fa7c, 0x080371a4, 0x080371cc):
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
        else:
            self.path.append(address)

    def call(self, address, *args):
        self.done = False
        return super().call(address, *args)

    def write(self, cpu, access, address, size, value, context):
        if address == TX and value & 1:
            self.tx_enables.append(bool(registers(cpu, UART + 20, 1)[0] & 0x80))
        if any(start <= address and address + size <= end for start, end in (
            (UART_TABLE, UART_TABLE + 0x24),
            (UART_DMA_CONTEXT, UART_DMA_CONTEXT + 0x38),
            (TX_BUFFER, TX_BUFFER + len(SYNC_REQUEST)),
            (LINK_OPEN + 12, LINK_OPEN + 16),
            (TX, TX + 0x18),
            (DMA + 12, DMA + 16),
            (UART, UART + 0x18),
        )):
            return
        super().write(cpu, access, address, size, value, context)


def registers(cpu, address, count):
    return struct.unpack(f'<{count}I', cpu.mem_read(address, count * 4))


def inspect(build):
    raw = (build / 'radio-probe.bin').read_bytes()
    assert digest(raw) == PROBE_SHA and digest((build / 'symbols.json').read_bytes()) == SYMBOLS_SHA
    image, _ = load()
    native = UartFixture(image)
    native.call(0x08137f58)
    defaults = bytes(native.cpu.mem_read(UART_TABLE, 0x70))
    probe = ProbeVM(build, image, defaults)
    assert digest(probe.text) == CORE_SHA and probe.text.endswith(raw)
    probe.boot()

    reopened = Handoff(build, image, defaults)
    assert reopened.begin()
    reopened.step(1, BOOT_RESET)
    reopened.step(2, DRAIN, stopped=False)
    reopened.restore(2, CANCELLED)
    stock = StockTransmit(image, defaults, reopened)
    stock.call(INIT_TX_RING, UART_DMA_CONTEXT + 0x18, TX_BUFFER, 4096)
    stock.call(SET_BAUD, 115200)
    assert tuple(stock.path) == BAUD_PATH
    stock.path.clear()
    stock.cpu.mem_write(INPUT, SYNC_REQUEST)
    assert stock.call(PORT_WRITE, 0x22, len(SYNC_REQUEST), INPUT) == len(SYNC_REQUEST)
    assert tuple(stock.path) == TRANSMIT_PATH
    assert stock.tx_enables == [True]

    stock_uart = registers(stock.cpu, UART + 8, 4)
    probe_uart = registers(probe.cpu, UART + 8, 4)
    stock_tx = registers(stock.cpu, TX, 6)
    probe_tx = registers(probe.cpu, TX, 6)
    assert stock_uart == (0x187, 0x202c, 0, 0xc0)
    assert probe_uart == (0x187, 0x200c, 0, 0xc0)
    assert stock_tx == (0x08010451, 46, UART + 4, TX_BUFFER, 0, 0x23)
    assert probe_tx == (0x08000441, 46, UART + 4, TX_BUFFER, 0, 0)
    for cpu in (stock.cpu, probe.cpu):
        assert bytes(cpu.mem_read(TX_BUFFER, 46)) == SYNC_REQUEST

    return {
        'status': 'NATIVE_UART4_AND_PROBE_TRANSMIT_SETUP_COMPARED_OFFLINE',
        'main_sha256': IMAGE_SHA,
        'probe_sha256': PROBE_SHA,
        'core_sha256': CORE_SHA,
        'symbols_sha256': SYMBOLS_SHA,
        'checker_sha256': digest(Path(__file__).read_bytes()),
        'baud': 115200,
        'modeled_pclk1_hz': 45000000,
        'frame_bytes': len(SYNC_REQUEST),
        'frame_sha256': digest(SYNC_REQUEST),
        'register_order': ['BRR', 'CR1', 'CR2', 'CR3', 'S4CR', 'S4NDTR', 'S4PAR', 'S4M0AR', 'S4M1AR', 'S4FCR'],
        'stock': [hex(value) for value in stock_uart + stock_tx],
        'probe': [hex(value) for value in probe_uart + probe_tx],
        'stock_uart_tx_dma_request_already_enabled_at_stream_enable': True,
        'scope': 'Offline CPU fixture with modeled clocks, registers and RTOS boundaries. '
                 'The fixture supplies the same frame to both paths and observes the queued DMA transfer.',
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.build), indent=2))
