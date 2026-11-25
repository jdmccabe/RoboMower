"""Execute native 112.3 link handlers offline, with explicit environment mocks.

The native command decoder, acknowledgement handler, protocol selector and
message encoders execute unchanged. Transport queues, list lookup and the
application callback are mocked. This is not an entire mower emulation.
"""
import hashlib
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools/firmware-analysis-deps'))
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                              UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
from ble_status import frame, valid_frame
from wifi_link_probe import VersionConversation

IMAGE = (ROOT / 'private/first-write-test-20261023/artifacts/original-full.bin').read_bytes()
IMAGE_SHA = '5f65b6dc6e3952d911c55f69ef4deac486330fe10622400ca70f72af3d375ea9'
CHANNEL = 0x80280201
ENTRY, PHY, PAYLOAD = 0x20010000, 0x20018000, 0x20019000
RETURN, CALLBACK = 0x08020100, 0x08020120
STACK = 0x20050000


class NativeLink:
    def __init__(self):
        assert hashlib.sha256(IMAGE).hexdigest() == IMAGE_SHA
        self.cpu = c = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        c.mem_map(0x08000000, 0x200000)
        c.mem_write(0x08000000, IMAGE)
        c.mem_protect(0x08000000, 0x200000, UC_PROT_READ | UC_PROT_EXEC)
        c.mem_map(0x20000000, 0x60000)
        c.mem_map(0x10000000, 0x10000)
        c.mem_write(ENTRY + 4, struct.pack('<I', CHANNEL))
        c.mem_write(ENTRY + 12, struct.pack('<I', 0xFFFFFFFF))
        c.mem_write(ENTRY + 20, struct.pack('<I', 2048))
        c.mem_write(ENTRY + 24, struct.pack('<I', CALLBACK | 1))
        c.mem_write(PHY, struct.pack('<IB', 1, 4))
        # Native protocol-registration slot: protocol1 with a non-null callback.
        c.mem_write(0x200383B4 + 0x5AC, struct.pack('<B3xI', 1, CALLBACK | 1))
        self.packet = None
        self.frames, self.events, self.associations = [], [], []
        self.returned = False
        c.hook_add(UC_HOOK_CODE, self.hook)

    def reg(self, n):
        return self.cpu.reg_read((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)[n])

    def word(self, address):
        return int.from_bytes(self.cpu.mem_read(address, 4), 'little')

    def finish(self, value=1):
        self.cpu.reg_write(UC_ARM_REG_R0, value)
        self.cpu.reg_write(UC_ARM_REG_PC, self.cpu.reg_read(UC_ARM_REG_LR))

    def hook(self, _cpu, address, _size, _data):
        if address == RETURN:
            self.returned = True
            self.cpu.emu_stop()
        elif address == CALLBACK:
            self.events.append((self.reg(0), self.reg(1)))
            self.finish()
        elif address == 0x080477EE:
            # Pop one already validated frame from the native receive queue.
            assert self.packet is not None and valid_frame(self.packet)
            p = self.packet
            self.cpu.mem_write(self.reg(0), struct.pack('<I', 1))
            self.cpu.mem_write(self.reg(1), struct.pack('<IIB3x', 0xFD, int.from_bytes(p[4:8], 'little'), p[8]))
            self.cpu.mem_write(self.reg(2), struct.pack('<I', len(p[10:-2])))
            self.cpu.mem_write(self.reg(3), struct.pack('<I', PAYLOAD))
            self.cpu.mem_write(PAYLOAD, p[10:-2])
            self.finish()
        elif address == 0x08035FDC:
            table, key = self.reg(0), self.reg(1)
            assert table in (0x2003EF2C, 0x200383B8), hex(table)
            self.finish(ENTRY if table == 0x200383B8 and key == CHANNEL else 0)
        elif address == 0x08035D9E:
            assert self.reg(0) == 1
            self.finish(PHY)
        elif address == 0x08047BBA:
            self.associations.append((self.reg(0), self.reg(1)))
            self.finish()
        elif address == 0x08047878:
            # Release the mocked physical receive queue entry.
            self.finish()
        elif address == 0x0803E9B0:
            self.finish(123456)  # Deterministic system tick for link activity.
        elif address == 0x0804777A:
            assert self.reg(0) == CHANNEL and self.reg(1) == 1
            self.finish(0xFFFFFFFF)  # No forwarded/relayed link.
        elif address == 0x08046948:
            assert self.reg(0) == 1
            self.finish(2048)  # Physical transport's maximum frame size.
        elif address == 0x08047858:
            # Capture a native send descriptor before the physical queue.
            assert self.reg(0) == 1 and self.reg(1) & 0xFF == 0xFD
            sp = self.cpu.reg_read(UC_ARM_REG_SP)
            size, data = self.word(sp), self.word(sp + 4)
            assert 0 < size <= 4096
            self.frames.append(frame(self.reg(2), bytes(self.cpu.mem_read(data, size)), self.reg(3) & 0xFF))
            self.finish()
        else:
            allowed = ((0x0805827C, 0x08058332), (0x080583CA, 0x08058400),
                       (0x080585E4, 0x08058648), (0x080586A0, 0x080588E8),
                       (0x08046298, 0x080462A0), (0x0804632C, 0x0804634C),
                       (0x080465B4, 0x080465BA), (0x08046724, 0x08046770),
                       (0x08046A88, 0x08046A98), (0x0803AA02, 0x0803AA26),
                       (0x0803AB00, 0x0803AB50), (0x0803AC8E, 0x0803ACE0),
                       (0x0803A860, 0x0803A898), (0x0803A946, 0x0803A988),
                       (0x080467A4, 0x08046804), (0x0803AB9A, 0x0803ABAC))
            assert any(lo <= address < hi for lo, hi in allowed), f'Unmodeled native function {address:08X}'

    def run(self, address, *args):
        self.returned = False
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.cpu.reg_write(register, value)
        self.cpu.reg_write(UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
        self.cpu.emu_start(address | 1, RETURN + 2, count=20000)
        assert self.returned, 'Native handler exceeded its instruction bound'
        assert self.cpu.reg_read(UC_ARM_REG_SP) == STACK, 'Native stack was not restored'

    def receive(self, packet):
        self.packet = packet
        self.run(0x080586A0, 0x200)


class NativeLinkTests(unittest.TestCase):
    def test_native_encoder_reproduces_the_live_hello(self):
        native = NativeLink()
        native.run(0x0805827C, 1, 0, CHANNEL)
        recorded = (ROOT / 'private/wireless-update-20261024/lan-test-20261024T203316Z/request-1.bin').read_bytes()
        self.assertEqual(native.frames, [recorded])

    def test_native_successful_ack_accepts_the_probe_reply(self):
        native = NativeLink()
        reply = VersionConversation().accept(frame(0, b'\0' + struct.pack('<I', CHANNEL), 0))[0]
        native.receive(reply)
        self.assertIn((0x00CB0005, CHANNEL), native.events)
        self.assertEqual(native.word(ENTRY + 12), 1)
        self.assertEqual(native.associations, [(CHANNEL, 1)])
        self.assertEqual(native.frames, [frame(0, b'\x1c' + struct.pack('<I', CHANNEL), 0)])

    def test_native_failed_ack_does_not_associate(self):
        native = NativeLink()
        native.receive(frame(0, b'\x01\0' + struct.pack('<I', CHANNEL), 0))
        self.assertEqual(native.events, [(0x00CB0006, CHANNEL)])
        self.assertEqual(native.associations, [])
        self.assertEqual(native.frames, [])

    def test_native_ack_for_unknown_link_does_not_associate(self):
        native = NativeLink()
        native.receive(frame(0, b'\x01\x01' + struct.pack('<I', CHANNEL + 1), 0))
        self.assertEqual(native.events, [])
        self.assertEqual(native.frames, [])

    def test_native_protocol_selection_matches_probe_expectation(self):
        native = NativeLink()
        native.receive(frame(0, b'\x01\x01' + struct.pack('<I', CHANNEL), 0))
        native.frames.clear()
        native.receive(frame(CHANNEL, b'\x08\x01', 0))
        self.assertEqual(native.cpu.mem_read(ENTRY + 16, 1), b'\x01')
        self.assertEqual(native.frames, [frame(CHANNEL, b'\x09\x01\x01', 0)])

    def test_native_unknown_protocol_is_rejected(self):
        native = NativeLink()
        native.receive(frame(0, b'\x01\x01' + struct.pack('<I', CHANNEL), 0))
        native.frames.clear()
        native.receive(frame(CHANNEL, b'\x08\x7f', 0))
        self.assertEqual(native.cpu.mem_read(ENTRY + 16, 1), b'\0')
        self.assertEqual(native.frames, [frame(CHANNEL, b'\x09\0\x7f', 0)])

    def test_native_packet_limit_reply_format_and_limit_enforcement(self):
        for advertised, expected in ((512, 512), (2048, 2048), (4096, 2048)):
            with self.subTest(advertised=advertised):
                native = NativeLink()
                native.run(0x080585FA, 1, 0, CHANNEL, advertised)
                reply = frame(0, b'\x1d' + struct.pack('<II', CHANNEL, advertised), 0)
                self.assertEqual(native.frames, [reply])
                native.receive(reply)
                self.assertEqual(native.word(ENTRY + 20), expected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
