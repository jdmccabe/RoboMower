"""C1-specific recovery admission; native I/O is never opened here."""
from pathlib import Path
import types
import unittest
from unittest.mock import patch

import native_autofota_recovery as binding

path = Path(__file__).with_name('test_fota_flag_baseline_recovery.py')
source = path.read_text()
anchor = 'import fota_flag_baseline_recovery as host'
assert source.count(anchor) == 1
source = source.replace(anchor, 'from native_autofota_recovery import recovery as host')
fixture = types.ModuleType('_c1_recovery_checks')
fixture.__file__ = str(path)
exec(compile(source, str(path)+'[exact-c1-recovery]', 'exec'), fixture.__dict__)
class Recovery(fixture.Recovery):
    def test_preparation_requires_explicit_owner_screen_report(self):
        # Offline sealing needs no owner. The live C1 recovery always does.
        with patch.object(binding, 'OWNER_SCREEN_VERIFIED', False):
            with self.assertRaisesRegex(RuntimeError, 'Fresh normal-screen'):
                binding.new_record('restore')


class C1Admission(unittest.TestCase):
    def test_dark_screen_report_does_not_admit_live_recovery(self):
        with patch.object(binding, 'OWNER_SCREEN_VERIFIED', False):
            with self.assertRaisesRegex(RuntimeError, 'Fresh normal-screen'):
                binding.new_record('invalidate')
        with self.assertRaisesRegex(RuntimeError, 'Fresh normal-screen'):
            binding.main(['--execute', 'invalidate'])

    def test_fixed_pair_and_inherited_gate_binding(self):
        restore = binding.reviewed_failure()
        self.assertEqual(restore['before_sha'], binding.install.DIAG_SHA)
        self.assertEqual(restore['after_sha'], binding.install.BASE_SHA)
        self.assertEqual(restore['name'], 'cxu-fc6d965737359c87.bin')
        self.assertNotEqual(binding.recovery.PRIVATE, binding.install.PRIVATE)
        self.assertFalse(binding.OWNER_SCREEN_VERIFIED)


if __name__ == '__main__':
    unittest.main(verbosity=2)
