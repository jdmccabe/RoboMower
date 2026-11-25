"""Check the exact scheduled radio probe image and matched flash workers."""
import json
import struct
import unittest

import prepare_radio_probe as patch
from test_collector_diagnostics import BASE, PolicyVM
from test_collector_read_workers import CollectorFlashVM, CollectorWorkerTests as WorkerTests


class ProbePolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = patch.build(BASE)

    def test_result_read_adds_only_the_exact_service_marker(self):
        before, after = PolicyVM(BASE), PolicyVM(self.image)
        self.assertEqual(before.run(patch.RESULT, payload=patch.ARGUMENT), 5)
        self.assertEqual(after.run(patch.RESULT, payload=patch.ARGUMENT), 0)
        for level in (0, 1, 3, 4, 5):
            self.assertEqual(after.run(patch.RESULT, payload=patch.ARGUMENT, level=level),
                             before.run(patch.RESULT, payload=patch.ARGUMENT, level=level))
        for payload in (b'', patch.ownership.ARGUMENT, bytes(4), patch.ARGUMENT + b'x'):
            self.assertEqual(after.run(patch.RESULT, payload=payload), 5)
        self.assertEqual(after.run(patch.RESULT, payload=patch.ARGUMENT, input_pointer=0), 5)

    def test_native_access_is_preserved_for_other_operations(self):
        before, after = PolicyVM(BASE), PolicyVM(self.image)
        offset = patch.original.ACCESS_TABLE - patch.original.FLASH
        end = offset + patch.original.ACCESS_COUNT * 8
        for major, minor, _ in struct.iter_unpack('<HHI', BASE[offset:end]):
            for level in range(6):
                op = major, minor
                self.assertEqual(after.run(op, level=level), before.run(op, level=level), (op, level))
        self.assertEqual(after.run(patch.START), 0)

    def test_exact_checked_arm_bytes_and_only_fixed_sectors_changed(self):
        blob, entries = patch.qualified_arm(patch.ARM_BUILD)
        start = patch.ARM_ADDRESS - patch.original.FLASH
        self.assertEqual(self.image[start:start + len(blob)], blob)
        for entry, table in zip(entries, (patch.START_TABLE, patch.ownership.DISPATCH)):
            self.assertEqual(struct.unpack_from('<I', self.image, table - patch.original.FLASH + 4)[0], entry | 1)
        self.assertEqual(self.image[:0x20000], BASE[:0x20000])
        self.assertEqual(self.image[0x40000:0x1e0000], BASE[0x40000:0x1e0000])
        patch.original.check_footer(self.image)


class ProbeWorkerTests(WorkerTests):
    @classmethod
    def setUpClass(cls):
        packages = json.loads((patch.OUTPUT / 'manifest.json').read_bytes())['packages']
        cls.metadata, cls.restore_metadata = packages['diagnostic'], packages['restore']
        cls.payload = (patch.OUTPUT / 'diagnostic' / cls.metadata['payload_filename']).read_bytes()
        cls.restore = (patch.OUTPUT / 'restore' / cls.restore_metadata['payload_filename']).read_bytes()
        cls.before = (patch.OUTPUT / 'diagnostic/expected-before.bin').read_bytes()
        cls.target = (patch.OUTPUT / 'diagnostic/target-full.bin').read_bytes()
        assert cls.before == BASE and cls.target == patch.build(BASE)
        fixture = CollectorFlashVM(cls.payload, stop_validated=True)
        assert fixture.run() == 'validated' and not fixture.erases and not fixture.programs
        cls.snapshot = fixture.validation_snapshot


if __name__ == '__main__':
    unittest.main(verbosity=2)
