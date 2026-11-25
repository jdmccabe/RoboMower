"""Async bridge roundtrip and failure preservation; no hardware access."""
import asyncio
import unittest
import ble_pinless_transfer as transfer
from test_wifi_file_probe import Filesystem,FILENAME


class Session:
    def __init__(self,fault=None):self.fs=Filesystem(fault=fault);self.keepalives=0
    async def rpc(self,major,minor,data):
        await asyncio.sleep(0);return self.fs(major,minor,data)


async def awake(session):session.keepalives+=1


class AdmissionTests(unittest.TestCase):
    def test_native_four_byte_zero_error_is_accepted(self):
        transfer.admit_file_state(b'\2',bytes(4),b'\0',b'\0')

    def test_active_error_other_state_or_pin_login_is_rejected(self):
        for values in ((b'\6',bytes(4),b'\0',b'\0'),(b'\2',b'\1\0\0\0',b'\0',b'\0'),
                       (b'\2',bytes(4),b'\1',b'\0'),(b'\2',bytes(4),b'\0',b'\2')):
            with self.assertRaises(RuntimeError):transfer.admit_file_state(*values)

    def test_bad_or_missing_native_field_width_is_rejected(self):
        for state,error in ((b'\2',b'\0'),(b'\2\0',bytes(4)),(b'',bytes(4)),(b'\2',b'')):
            with self.assertRaises(RuntimeError):transfer.admit_file_state(state,error,b'\0',b'\0')


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_original_full_roundtrip_runs_serially_through_async_bridge(self):
        session=Session();report={}
        await transfer.roundtrip(session,FILENAME,report,keep_awake=awake)
        self.assertTrue(report['content_verified'] and report['cleanup_verified'])
        self.assertFalse(session.fs.files);self.assertGreater(session.keepalives,1)

    async def test_corrupt_read_fails_and_retains_cleanup_result(self):
        session=Session('corrupt');report={}
        with self.assertRaisesRegex(RuntimeError,'content differs'):
            await transfer.roundtrip(session,FILENAME,report,keep_awake=awake)
        self.assertTrue(report['cleanup_verified']);self.assertFalse(session.fs.files)

    async def test_ambiguous_write_is_not_replayed_and_own_file_removed(self):
        session=Session('timeout');report={}
        with self.assertRaises(TimeoutError):
            await transfer.roundtrip(session,FILENAME,report,keep_awake=awake)
        self.assertEqual(session.fs.write_calls,1)
        self.assertTrue(report['cleanup_verified']);self.assertFalse(session.fs.files)

    async def test_only_random_test_path_is_admitted(self):
        session=Session()
        with self.assertRaisesRegex(RuntimeError,'inert filename'):
            await transfer.roundtrip(session,'firmware.bin',{},keep_awake=awake)
        self.assertFalse(session.fs.calls)


if __name__=='__main__':unittest.main(verbosity=2)
