"""Offline post-trial readiness and immutable target gates."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import passive_verify_image as host
import ram_worker_package as package

class Gates(unittest.TestCase):
    def test_default_and_no_readiness_do_not_enumerate_usb(self):
        with patch.object(host.passive,'preparation',return_value={}),patch.object(host.probe,'probe_inventory',side_effect=AssertionError('USB access')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])
    def test_missing_retirement_or_changed_target_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(host,'PRIVATE',Path(tmp)):
            run=Path(tmp);spec=package.bundle('diagnostic')
            record=dict(mode='diagnostic',probe_mode='passive-powered',usb_probe_absent=True,
                status='PASSIVE_WORKER_BOOT_STABLE_STAGE_CLEAR_ACKNOWLEDGED_IMAGE_READBACK_PENDING',
                stage_retirement_acknowledged=True,final_login_level='00')
            (run/'result.json').write_text(json.dumps(record));(run/'expected-after.bin').write_bytes(spec['target'])
            host.admitted_trial(run)
            (run/'expected-after.bin').write_bytes(b'changed')
            with self.assertRaises(RuntimeError):host.admitted_trial(run)
            (run/'expected-after.bin').write_bytes(spec['target']);record['stage_retirement_acknowledged']=False
            (run/'result.json').write_text(json.dumps(record))
            with self.assertRaises(RuntimeError):host.admitted_trial(run)

if __name__=='__main__':unittest.main(verbosity=2)
