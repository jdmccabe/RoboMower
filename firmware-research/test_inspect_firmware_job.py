"""Inspection entry point cannot instantiate an installer or bypass its file lease."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,Mock,patch
from uuid import uuid4

import inspect_firmware_job as host
from app.server.native_lease import NativeFileMutex


class EntryTests(unittest.TestCase):
    def test_offline_and_invalid_handoff_do_not_open_owner_journal_or_radio(self):
        with patch.object(host.reader,'local_packages'),patch.object(host,'Store',side_effect=AssertionError('owner journal')):
            self.assertEqual(host.main([]),0)
            with self.assertRaises(ValueError):host.main(['--execute','--job','bad'])
            with self.assertRaises(RuntimeError):host.main(['--execute','--job',str(uuid4()),'--request',str(uuid4()),
                '--expected-revision','1','--source-sha256','wrong'])

    def test_existing_claim_is_not_captured_again(self):
        inspection=Mock();inspection.begin.return_value={'claimed':False,'inspection':{'status':'failed'}}
        with tempfile.TemporaryDirectory(dir=host.PRIVATE/'test-workspaces') as directory,\
             patch.object(host,'PRIVATE',Path(directory)),patch.object(host,'FirmwareInspections',return_value=inspection),\
             patch.object(host,'capture',new=AsyncMock(side_effect=AssertionError('radio'))) as capture:
            code=host.main(['--execute','--job',str(uuid4()),'--request',str(uuid4()),'--expected-revision','1',
                '--source-sha256',host.sha256(Path(host.__file__).read_bytes()).hexdigest()])
            self.assertEqual(code,0);capture.assert_not_awaited()

    def test_active_executor_file_lease_prevents_inspection_claim_and_radio(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE/'test-workspaces') as directory,patch.object(host,'PRIVATE',Path(directory)),\
             patch.object(host,'FirmwareInspections') as inspections,patch.object(host,'capture',new=AsyncMock()) as capture:
            with NativeFileMutex(Path(directory)/'native-activity.lock'):
                with self.assertRaises(RuntimeError):host.main(['--execute','--job',str(uuid4()),'--request',str(uuid4()),
                    '--expected-revision','1','--source-sha256',host.sha256(Path(host.__file__).read_bytes()).hexdigest()])
            inspections.return_value.begin.assert_not_called();capture.assert_not_awaited()

    def test_failed_capture_records_failure_and_preserves_existing_raw_file(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE/'test-workspaces') as directory,patch.object(host,'PRIVATE',Path(directory)),\
             patch.object(host,'FirmwareJobs') as jobs,patch.object(host,'FirmwareInspections') as inspections,\
             patch.object(host,'capture',new=AsyncMock()) as capture:
            nonce=str(uuid4());path=Path(directory)/'firmware-inspections'/f'{nonce}.json';path.parent.mkdir();path.write_bytes(b'preserved evidence')
            inspections.return_value.begin.return_value={'claimed':True,'token':'fixture-token','inspection':{'id':nonce}}
            inspections.return_value.get.return_value={'status':'failed'}
            jobs.return_value.get.return_value={'mower_id':'fixture','serial_number':123}
            code=host.main(['--execute','--job',str(uuid4()),'--request',nonce,'--expected-revision','1',
                '--source-sha256',host.sha256(Path(host.__file__).read_bytes()).hexdigest()])
            self.assertEqual(code,1);self.assertEqual(path.read_bytes(),b'preserved evidence');capture.assert_not_awaited()
            self.assertEqual(inspections.return_value.fail.call_count,1)


class ReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_reader_delegates_only_to_fixed_public_capture_with_one_timeout(self):
        record={};path=Path('fixture.json')
        with patch.object(host.reader,'capture',new=AsyncMock()) as capture:
            await host.capture(record,path,'fixture-address',123)
            capture.assert_awaited_once_with(record,path,'fixture-address',123)


if __name__=='__main__':unittest.main(verbosity=2)
