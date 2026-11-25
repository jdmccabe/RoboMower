"""Host admission, physical-proof verification and bounded read-only protocol."""
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wireless_verifier_host as host

CONTROLLER=host.PRIVATE/'controller-offline-20261030T062005186870Z'

class Gates(unittest.TestCase):
    def test_default_and_missing_readiness_never_reach_hardware(self):
        with patch.object(host,'preparation',return_value=({},{})),patch.object(host,'program',side_effect=AssertionError('hardware')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(RuntimeError):host.main(['--execute'])
    def test_sealed_artifact_reproduces(self):
        self.assertEqual(host.validate_artifacts()['candidate_sha256'],host.CANDIDATE_SHA)
    def test_fixed_complete_coverage_and_changed_or_missing_blocks(self):
        image=(host.ARTIFACTS/'candidate-full.bin').read_bytes()
        blocks=[dict(offset=o,sha256=hashlib.sha256(image[o:o+host.builder.BLOCK]).hexdigest()) for o in range(0,len(image),host.builder.BLOCK)]
        host.check_blocks(blocks,image)
        for changed in (blocks[:-1],blocks[1:]+blocks[:1],[dict(blocks[0],sha256='bad')]+blocks[1:]):
            with self.assertRaises(RuntimeError):host.check_blocks(changed,image)
    def test_recovery_power_must_be_fresh_and_from_matching_device(self):
        now=datetime.now(timezone.utc)
        record=dict(power_measurement_utc=now.isoformat(),live_queries=[dict(result=0,text='40.16_Main-App-P21NA_112.3'),
            dict(result=0,value=123456789),dict(result=0,value=80),*[dict(result=0,value=v) for v in (1,0,0,0)]])
        host.admit_recovery_power(record,now+timedelta(minutes=5))
        with self.assertRaises(RuntimeError):host.admit_recovery_power(record,now+timedelta(minutes=16))
        record['live_queries'][2]['value']=19
        with self.assertRaises(RuntimeError):host.admit_recovery_power(record,now)
    def test_controller_proof_requires_full_image_scope_and_cleanup(self):
        log=(CONTROLLER/'openocd.log').read_text(errors='replace').split('OFFLINE_WIRELESS_VERIFIER_CONTROLLER_PASS install_success')[0]
        run=CONTROLLER/'install_success'
        proof=host.verify_program(run,'install',log)
        self.assertEqual(proof['before_boot_sha256'],host.CANDIDATE_SHA)
        with self.assertRaises(RuntimeError):host.verify_program(run,'install',log.replace('OWNER_AUTH_DEBUG_SETTINGS_RESTORED','missing'))
        with self.assertRaises(RuntimeError):host.verify_program(run,'install',log.replace('candidate ERASE_AND_WRITE_SECTOR 21','candidate ERASE_AND_WRITE_SECTOR 6'))
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as tmp:
            changed=Path(tmp)
            for path in run.iterdir():
                if path.is_file():(changed/path.name).write_bytes(path.read_bytes())
            data=bytearray((changed/'candidate-before-boot.bin').read_bytes());data[0]^=1
            (changed/'candidate-before-boot.bin').write_bytes(data)
            with self.assertRaises(RuntimeError):host.verify_program(changed,'install',log)

class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_exact_read_command_and_fixed_reply_shape(self):
        from ble_status import frame
        class Session:
            channel=123
            async def exchange(self,request,predicate):
                data=b'\1\1\0'+host.builder.PREFIX+b'1fc000\0'
                self_request=frame(123,b'\0\xaf'+bytes.fromhex('c2160100')+len(data).to_bytes(2,'little')+data)
                assert request==self_request
                response=frame(123,b'\1\xaf'+bytes.fromhex('c2160100')+b'\0'+b'\x24\0'+b'\x20\0\0\0'+b'H'*32)
                assert predicate(response)
                return response
        self.assertEqual(await host.read_fingerprint(Session(),0x1fc000),b'H'*32)
    async def test_invalid_address_never_sends_a_frame(self):
        class Session:
            async def exchange(self,*args):raise AssertionError('Request sent')
        for offset in (-1,1,0x200000,True):
            with self.assertRaises(RuntimeError):await host.read_fingerprint(Session(),offset)
    async def test_denied_or_short_reply_is_never_retried(self):
        from ble_status import frame
        class Session:
            channel=123;calls=0
            async def exchange(self,*args):
                self.calls+=1
                return frame(123,b'\1\xaf'+bytes.fromhex('c2160100')+b'\x05\0\0')
        session=Session()
        with self.assertRaises(RuntimeError):await host.read_fingerprint(session,0)
        self.assertEqual(session.calls,1)

if __name__=='__main__':unittest.main(verbosity=2)
