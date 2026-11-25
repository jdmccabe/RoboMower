"""Exercise the stock active flush boundary without a filesystem or mower."""
import struct
import unittest

from onboard_logger import inspect_bindings as native
from test_collector_acquisition_route import AcquisitionFixture, CONTEXT, POST, REGS
from unicorn import arm_const as arm


FLUSH = 0x080B6356
LOGGER, HANDLE = 0xC056DFD4, 4
BUFFER = LOGGER + HANDLE * 0x13C
CHANNEL = CONTEXT + 8 * 0xE40
LOCK, UNLOCK, WRITE_EVENT = 0x0803722E, 0x080371F8, 0x080E5419


class FlushFixture(AcquisitionFixture):
    def __init__(self, image, *, state, active, busy, length, locked):
        super().__init__(image, 8, state)
        self.cpu.mem_map(0xC056D000, 0x2000)
        for address in (LOGGER, 0x200471F6):
            self.cpu.mem_write(address, b'\1')
        self.cpu.mem_write(LOGGER + 4, struct.pack('<I', 0x1111))
        for index in range(6):
            self.cpu.mem_write(LOGGER + 0x1C + index * 0x13C, struct.pack('<IB', index, int(index == HANDLE)))
        self.cpu.mem_write(BUFFER + 0xE6, bytes([active]))
        self.cpu.mem_write(BUFFER + 0xE8 + 4 * active, struct.pack('<I', length))
        self.cpu.mem_write(BUFFER + 0xF0 + 1 - active, bytes([busy]))
        self.cpu.mem_write(CHANNEL + 0xBD4, struct.pack('<I', HANDLE))
        self.locked = locked
        for address in (LOCK, UNLOCK):
            self.cpu.hook_add(native.UC_HOOK_CODE, self.stub, begin=address, end=address)

    def write(self, cpu, access, address, size, value, user):
        if BUFFER + 0xE6 <= address and address + size <= BUFFER + 0xF2:
            return
        super().write(cpu, access, address, size, value, user)

    def stub(self, cpu, address, size, user):
        if address not in (LOCK, UNLOCK, POST):
            super().stub(cpu, address, size, user)
            return
        r0, r1, r2 = (cpu.reg_read(reg) for reg in REGS[:3])
        if address == LOCK:
            assert (r0, r1) == (0x1111, 1)
        elif address == UNLOCK:
            assert r0 == 0x1111 and self.locked
        else:
            self.posts.append((r0, r1, r2))
        cpu.reg_write(REGS[0], int(self.locked))
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))


class SegmentFileFixture(native.NativeFixture):
    PATH, DATA = 0x20012000, 0x20012100
    OPEN, WRITE, CLOSE = 0x08051C28, 0x08051CCE, 0x08051C48

    def __init__(self, image, *, opened, written, count, closed):
        super().__init__(image)
        self.flags = opened, written, count, closed
        self.cpu.mem_write(self.PATH, b'owned.cbor.gzip\0')
        self.cpu.mem_write(self.DATA, b'testdata')
        self.calls = []
        for address in (self.OPEN, self.WRITE, self.CLOSE):
            self.cpu.hook_add(native.UC_HOOK_CODE, self.stub, begin=address, end=address)

    def stub(self, cpu, address, size, user):
        r0, r1, r2, r3 = (cpu.reg_read(reg) for reg in REGS)
        opened, written, count, closed = self.flags
        if address == self.OPEN:
            assert (r0, r2, r3) == (0, self.PATH, 0x36) and native.STACK - 64 <= r1 < native.STACK
            cpu.mem_write(r1, struct.pack('<I', 0x1234))
            result = opened
        elif address == self.WRITE:
            assert (r0, r1, r2) == (0x1234, 8, self.DATA) and native.STACK - 64 <= r3 < native.STACK
            cpu.mem_write(r3, struct.pack('<I', count))
            result = written
        else:
            assert r0 == 0x1234
            result = closed
        self.calls.append(address)
        cpu.reg_write(REGS[0], int(result))
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))


class FlushBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image, _ = native.load()

    def test_active_flush_swaps_only_a_nonempty_buffer_with_an_available_alternate(self):
        cases = ((7, 0, 0, 394, True, True), (6, 1, 0, 394, True, True),
                 (7, 0, 0, 0, True, False), (7, 0, 1, 394, True, False),
                 (0, 0, 0, 394, True, False), (7, 0, 0, 394, False, False))
        for state, active, busy, length, locked, swapped in cases:
            with self.subTest(state=state, active=active, busy=busy, length=length, locked=locked):
                vm = FlushFixture(self.image, state=state, active=active, busy=busy, length=length, locked=locked)
                vm.call(FLUSH, 8)
                self.assertEqual(bytes(vm.cpu.mem_read(CHANNEL + 0xBE0, 1)), bytes([state]))
                self.assertEqual(bytes(vm.cpu.mem_read(BUFFER + 0xE6, 1)), bytes([1 - active if swapped else active]))
                self.assertEqual(vm.posts, [(1, HANDLE, WRITE_EVENT)] if swapped else [])

    def test_segment_writer_closes_once_but_does_not_propagate_close_failure(self):
        for opened, written, count, closed, accepted in ((True, True, 8, True, True),
                (True, True, 8, False, True), (True, False, 8, True, False),
                (True, True, 7, True, False), (False, False, 0, False, False)):
            with self.subTest(opened=opened, written=written, count=count, closed=closed):
                vm = SegmentFileFixture(self.image, opened=opened, written=written, count=count, closed=closed)
                self.assertEqual(vm.call(0x08059494, 0, vm.PATH, vm.DATA, 8), int(accepted))
                self.assertEqual(vm.calls, [vm.OPEN, vm.WRITE, vm.CLOSE] if opened else [vm.OPEN])


if __name__ == '__main__':
    unittest.main(verbosity=2)
