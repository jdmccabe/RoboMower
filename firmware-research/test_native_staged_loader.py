"""Offline execution of the unchanged bootloader's staged RAM-loader path.

Only external SPI reads and two platform critical-section calls are mocked.
The native header checks, copies and additive checksum routines execute. The
synthetic RAM payload is intercepted at entry and never runs. No mower access.
"""
import hashlib
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools/firmware-analysis-deps'))
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

IMAGE = (ROOT / 'private/first-write-test-20261023/artifacts/original-full.bin').read_bytes()
IMAGE_SHA = '5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9'
STACK, RETURN, HEADER_OUT = 0x10000800, 0x08020100, 0x2001F000
RAM_ENTRY, RAM_STACK = 0x20000008, 0x2004F000


def inert_payload(size=127):
    assert size >= 8
    return struct.pack('<II', RAM_STACK, RAM_ENTRY | 1) + bytes((n * 37 + 11) % 256 for n in range(size - 8))


def staged(payload, declared_size=None, fmt=1, offset=24):
    header = struct.pack('<IIIII', fmt, len(payload) if declared_size is None else declared_size,
                         sum(payload), 0, offset)
    return header + struct.pack('<I', sum(header)) + payload


class NativeBoot:
    def __init__(self, data, fail_offset=None):
        assert hashlib.sha256(IMAGE).hexdigest() == IMAGE_SHA
        c = self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        c.mem_map(0x08000000, 0x200000)
        c.mem_write(0x08000000, IMAGE)
        c.mem_protect(0x08000000, 0x200000, UC_PROT_READ | UC_PROT_EXEC)
        c.mem_map(0x10000000, 0x10000)
        c.mem_map(0x20000000, 0x50000)  # Physical SRAM limit: 320 KiB.
        c.mem_map(0xC0000000, 0x100000)
        self.data, self.fail_offset = data, fail_offset
        self.reads, self.entered, self.returned = [], None, False
        c.hook_add(UC_HOOK_CODE, self.hook)

    def finish(self, value):
        self.cpu.reg_write(UC_ARM_REG_R0, value)
        self.cpu.reg_write(UC_ARM_REG_PC, self.cpu.reg_read(UC_ARM_REG_LR))

    def hook(self, _cpu, address, _size, _data):
        if address == RETURN:
            self.returned = True
            self.cpu.emu_stop()
        elif address == RAM_ENTRY:
            self.entered = {'entry': address, 'msp': self.cpu.reg_read(UC_ARM_REG_SP)}
            self.cpu.emu_stop()  # Never execute synthetic payload instructions.
        elif address == 0x08000482:
            dest = self.cpu.reg_read(UC_ARM_REG_R0)
            offset = self.cpu.reg_read(UC_ARM_REG_R1)
            count = self.cpu.reg_read(UC_ARM_REG_R2)
            self.reads.append((offset, count))
            if offset == self.fail_offset or offset + count > len(self.data):
                self.finish(0)
            else:
                self.cpu.mem_write(dest, self.data[offset:offset + count])
                self.finish(1)
        elif address in (0x08002F58, 0x08002F60):
            self.finish(1)  # Platform critical-section boundary; no peripheral I/O.
        else:
            allowed = ((0x0801CE04, 0x0801CFB0), (0x0801CDC0, 0x0801CDD4),
                       (0x08001C60, 0x08001D34))
            assert any(lo <= address < hi for lo, hi in allowed), f'Unexpected boot function {address:08X}'

    def run(self, header_only=False):
        self.cpu.reg_write(UC_ARM_REG_R0, HEADER_OUT)
        self.cpu.reg_write(UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
        address = 0x0801CE04 if header_only else 0x0801CF5C
        self.cpu.emu_start(address | 1, RETURN + 2, count=5000000)
        assert self.returned or self.entered, 'Native loader exceeded its instruction bound'
        if self.returned:
            assert self.cpu.reg_read(UC_ARM_REG_SP) == STACK
        return self.cpu.reg_read(UC_ARM_REG_R0)


class NativeStagedLoaderTests(unittest.TestCase):
    def test_native_loads_verified_payload_via_sdram_then_enters_sram_vector(self):
        for size in (64, 65, 127, 128, 4097):
            with self.subTest(size=size):
                payload = inert_payload(size)
                native = NativeBoot(staged(payload))
                native.run()
                self.assertEqual(native.entered, {'entry': RAM_ENTRY, 'msp': RAM_STACK})
                self.assertEqual(native.cpu.mem_read(0xC0000000, size), payload)
                self.assertEqual(native.cpu.mem_read(0x20000000, size), payload)
                self.assertEqual(native.reads[0], (0, 24))
                self.assertTrue(all(count <= 64 for _, count in native.reads[1:]))
                self.assertEqual(sum(count for _, count in native.reads[1:]), size)

    def test_bad_header_checksum_never_reads_payload(self):
        data = bytearray(staged(inert_payload()))
        data[20] ^= 1
        native = NativeBoot(bytes(data))
        self.assertEqual(native.run(), 0)
        self.assertIsNone(native.entered)
        self.assertEqual(native.reads, [(0, 24)])

    def test_corrupt_payload_never_copies_into_execution_sram(self):
        data = bytearray(staged(inert_payload()))
        data[-1] ^= 1
        native = NativeBoot(bytes(data))
        self.assertEqual(native.run(), 0)
        self.assertIsNone(native.entered)
        self.assertEqual(native.cpu.mem_read(0x20000000, 8), bytes(8))

    def test_failed_external_read_does_not_enter_payload(self):
        for fail_offset in (0, 24, 88):
            with self.subTest(offset=fail_offset):
                native = NativeBoot(staged(inert_payload()), fail_offset=fail_offset)
                self.assertEqual(native.run(), 0)
                self.assertIsNone(native.entered)

    def test_native_header_limit_is_larger_than_safe_sram_payload(self):
        # The eventual host must enforce the tighter main-app staging limit.
        for declared, expected in ((0, 0), (0x50000, 1), (0x100000, 1), (0x100001, 0)):
            with self.subTest(declared=declared):
                native = NativeBoot(staged(inert_payload(), declared_size=declared))
                self.assertEqual(native.run(header_only=True), expected)
                self.assertIsNone(native.entered)

    def test_native_header_does_not_validate_format_or_offset_fields(self):
        native = NativeBoot(staged(inert_payload(), fmt=2, offset=99))
        self.assertEqual(native.run(header_only=True), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
