"""Offline default/command/result guards for the explicit emergency restore."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ram_worker_pico_restore_host as host

class RecoveryHostTests(unittest.TestCase):
    def test_default_and_missing_readiness_do_not_touch_usb(self):
        with patch.object(host,'validate_preparation',return_value={}),patch.object(host.proven,'probe_inventory',side_effect=AssertionError('USB')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(ValueError):host.main(['--execute'])
    def test_command_has_only_explicit_recovery_entry(self):
        cmd=host.command(host.PRIVATE/'example-run')
        self.assertIn('mower_ram_worker_restore',cmd[-1]);self.assertNotIn('mower_owner_auth',cmd[-1])
        self.assertNotIn('inert_handoff',cmd[-1])
    def test_completion_requires_both_full_images_and_stage_retirement_status(self):
        log='\n'.join(('RAM_RECOVERY_COMPLETE_BASELINE_EXACT_BEFORE_BOOT',
            'RAM_RECOVERY_NORMAL_APP_AND_POST_BOOT_BASELINE_VERIFIED','RAM_RECOVERY_COMPLETE_RETIRE_STAGED_WORKER_BEFORE_FIELD_USE'))
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as d:
            run=Path(d);data=(host.PRIVATE/'auth-artifacts/candidate-full.bin').read_bytes()
            for name in ('restored-before-boot.bin','restored-after-boot.bin'):(run/name).write_bytes(data)
            host.verify(run,log)
            with self.assertRaises(ValueError):host.verify(run,log+'\nRAM_RECOVERY_STOPPED_KEEP_POWER_AND_PICO_CONNECTED')
            (run/'restored-after-boot.bin').write_bytes(data[:-1]+bytes([data[-1]^1]))
            with self.assertRaises(ValueError):host.verify(run,log)

if __name__=='__main__':unittest.main(verbosity=2)
