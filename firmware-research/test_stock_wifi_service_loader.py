"""Run the archived bootloader on both new staged payloads; SPI is synthetic."""
import struct
import unittest

import prepare_stock_wifi_service_workers as package
from test_native_staged_loader import NativeBoot, staged, RAM_ENTRY, RAM_STACK, IMAGE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2


SPI_BUFFER = struct.unpack_from('<I', IMAGE, 0x1cfcc)[0]
assert SPI_BUFFER == 0x200178ac


class TailFailureBoot(NativeBoot):
    def __init__(self, data, poison=False):
        self.poison, self.failed_reads = poison, []
        super().__init__(data)

    def hook(self, cpu, address, size, user):
        if address == 0x08000482:
            destination, offset, count = [cpu.reg_read(r) for r in
                                          (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)]
            if offset+count > len(self.data):
                self.failed_reads.append((offset, count))
                if self.poison:
                    assert destination == SPI_BUFFER and count == 64
                    cpu.mem_write(destination, b'\xa5'*count)
        super().hook(cpu, address, size, user)


class StockWifiLoaderTests(unittest.TestCase):
    def test_exact_pair_loads_and_enters_the_expected_ram_vector(self):
        for mode in ('diagnostic', 'restore'):
            with self.subTest(mode=mode):
                payload, _, _, _ = package.build(mode)
                native = NativeBoot(staged(payload))
                native.run()
                self.assertEqual(native.entered, {'entry': RAM_ENTRY, 'msp': RAM_STACK})
                self.assertEqual(bytes(native.cpu.mem_read(0x20000000, len(payload))), payload)

    def test_corrupt_payload_never_enters_execution(self):
        payload, _, _, _ = package.build('diagnostic')
        changed = bytearray(staged(payload))
        changed[-1] ^= 1
        native = NativeBoot(bytes(changed))
        self.assertEqual(native.run(), 0)
        self.assertIsNone(native.entered)

    def test_final_read_failure_can_reuse_exact_padding_but_mismatched_bytes_fail(self):
        payload, _, _, _ = package.build('diagnostic')
        incomplete = staged(payload)[:-1]
        native = TailFailureBoot(incomplete)
        native.run()
        self.assertEqual(native.failed_reads, [(len(incomplete)-63, 64)])
        self.assertEqual(native.entered, {'entry': RAM_ENTRY, 'msp': RAM_STACK})
        self.assertEqual(bytes(native.cpu.mem_read(0x20000000, len(payload))), payload)
        # This is a documented native-loader limit, not proof of a complete
        # source read. The host must verify full bytes and EOF before staging.
        poisoned = TailFailureBoot(incomplete, poison=True)
        self.assertEqual(poisoned.run(), 0)
        self.assertEqual(poisoned.failed_reads, native.failed_reads)
        self.assertIsNone(poisoned.entered)


if __name__ == '__main__':
    unittest.main(verbosity=2)
