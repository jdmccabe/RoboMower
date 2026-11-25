"""Retained activation reuses the qualified owner gates without re-uploading."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

import native_delivery_retained_install as retained
import native_delivery_install as install
from test_native_delivery_install import Radio,item,ready
from test_owner_package_transfer import FixedPackageFiles


class RetainedTests(unittest.IsolatedAsyncioTestCase):
    async def test_retained_diagnostic_is_read_through_eof_before_one_owner_stage_and_cycle(self):
        target = item(); radio = Radio(target)
        radio.native_files.data = {name:bytearray(raw) for name,raw in target['files'].items()}
        session = retained.RetainedSession(radio,target,dict(response=False,fragment_delay_seconds=0.005))
        radio.session = session
        with tempfile.TemporaryDirectory() as directory,patch.object(retained.asyncio,'sleep',AsyncMock()):
            record = {}; await install.program(session,target,Path(directory),record,'1234',lambda:None)
        self.assertTrue(session.files.verify_only)
        self.assertEqual(radio.operations[(4826,5)],0)
        self.assertEqual(radio.operations[(4664,4)],1)
        self.assertEqual(radio.operations[install.STAGE],1)
        self.assertEqual(radio.operations[install.owner.CYCLE],1)
        self.assertEqual(session.files.verified,set(target['files']))

    async def test_connected_backend_still_blocks_activation_before_login(self):
        target = item(); state = ready(); state['connection'] = 2
        radio = Radio(target,state=state)
        session = retained.RetainedSession(radio,target,dict(response=False,fragment_delay_seconds=0))
        radio.session = session
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeError):
                await install.program(session,target,Path(directory),{},'1234',lambda:None)
        self.assertFalse(session.login_attempted or session.stage_sent or session.cycle_sent)
        self.assertEqual(radio.operations[(4826,2)],0)


class ReceiptTests(unittest.TestCase):
    def test_partial_or_wrong_or_unclosed_package_receipt_cannot_arm_retained_installation(self):
        target = item(); target['release_sha256'] = 'release'
        gate = FixedPackageFiles(target['files'],verify_only=True)
        gate.read_bytes = {name:len(raw) for name,raw in target['files'].items()}
        gate.verified = set(target['files'])
        doc = dict(status='SIGNED_LOGGING_AND_RESTORE_FILES_BLE_BYTE_VERIFIED_NOT_STAGED',
                   release_sha256='release',link_close_verified=True,blocks=list(range(128)),
                   pin_requests=0,stage_requests=0,cycle_requests=0,transfer=gate.report())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'result.json'
            path.write_text(json.dumps(doc))
            with patch.object(retained,'RECEIPT',path):
                self.assertEqual(len(retained.receipt(target)),64)
                for key,value in (('status','PENDING'),('link_close_verified',False),('stage_requests',1)):
                    bad = dict(doc); bad[key] = value; path.write_text(json.dumps(bad))
                    with self.assertRaises(RuntimeError): retained.receipt(target)
                bad = json.loads(json.dumps(doc)); bad['transfer']['files'][0]['readback_bytes'] -= 1
                path.write_text(json.dumps(bad))
                with self.assertRaises(RuntimeError): retained.receipt(target)


if __name__ == '__main__': unittest.main()
