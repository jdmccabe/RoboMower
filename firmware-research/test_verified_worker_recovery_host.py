"""Explicit-recovery admission and independent native-output checks."""
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import verified_worker_recovery_host as host

EVIDENCE=host.PRIVATE/'recovery-offline-20261030T134545277175Z'

class RecoveryGates(unittest.TestCase):
    def test_default_and_missing_readiness_never_enumerate_usb(self):
        with patch.object(host,'preparation',return_value={}),patch.object(host.verifier.probe,'probe_inventory',side_effect=AssertionError('USB access')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])
    def test_recovery_is_exact_new_baseline(self):
        self.assertEqual(host.package.sha(host.validate_artifacts()),host.package.BASE_SHA)
    def test_native_complete_before_boot_does_not_claim_postboot_or_stage_cleanup(self):
        log=(EVIDENCE/'openocd.log').read_text(errors='replace').split('OFFLINE_RAM_RECOVERY_PASS candidate')[0]
        proof=host.verify(EVIDENCE/'candidate',log)
        self.assertTrue(proof['postboot_proof_pending']);self.assertTrue(proof['stage_retirement_pending'])
        self.assertEqual(proof['programmed_sectors'],2)
        with self.assertRaises(RuntimeError):host.verify(EVIDENCE/'candidate',log.replace('RAM_RECOVERY_NATIVE_COMPLETE_POSTBOOT_AND_STAGE_CLEAR_PENDING','missing'))
        with self.assertRaises(RuntimeError):host.verify(EVIDENCE/'candidate',log.replace('RAM_RECOVERY_ERASE_PROGRAM_SECTOR_6','RAM_RECOVERY_ERASE_PROGRAM_SECTOR_21'))
    def test_changed_full_readback_is_rejected(self):
        log=(EVIDENCE/'openocd.log').read_text(errors='replace').split('OFFLINE_RAM_RECOVERY_PASS candidate')[0]
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as tmp:
            run=Path(tmp)
            for source in (EVIDENCE/'candidate').iterdir():
                if source.is_file():(run/source.name).write_bytes(source.read_bytes())
            path=run/'restored-before-boot.bin';data=bytearray(path.read_bytes());data[0]^=1;path.write_bytes(data)
            with self.assertRaises(RuntimeError):host.verify(run,log)
    def test_owned_activation_fresh_power_and_one_attempt_are_required(self):
        now=datetime.now(timezone.utc);spec=host.package.bundle('diagnostic')
        record=dict(mode='diagnostic',stage_acknowledged=True,stage_rpc_result=0,stage_reply_bytes=0,
            expected_after_sha256=spec['after_sha'],staged_payload_name=spec['name'],staged_payload_sha256=host.package.sha(spec['payload']),
            restart_transmission_begun=True,power_measurement_utc=now.isoformat(),
            live_queries=[dict(result=0,text='40.16_Main-App-P21NA_112.3'),dict(result=0,value=123456789),dict(result=0,value=75),
                          *[dict(result=0,value=v) for v in (1,0,0,0)]])
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as tmp,patch.object(host.package,'bundle',return_value=spec) as bundle:
            run=Path(tmp);path=run/'result.json';path.write_text(json.dumps(record))
            host.admit_trial(run,now);bundle.assert_called_with('diagnostic',signed=True)
            for key,value in (('stage_acknowledged',False),('restart_transmission_begun',False),('staged_payload_name','wrong.bin')):
                path.write_text(json.dumps(dict(record,**{key:value})))
                with self.assertRaises(RuntimeError):host.admit_trial(run,now)
            path.write_text(json.dumps(record))
            with self.assertRaises(RuntimeError):host.admit_trial(run,now+timedelta(minutes=16))
            (run/'pico-recovery-attempt.json').write_text('{}')
            with self.assertRaises(RuntimeError):host.admit_trial(run,now)

if __name__=='__main__':unittest.main(verbosity=2)
