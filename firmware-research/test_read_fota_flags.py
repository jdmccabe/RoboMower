"""Reject broad access, malformed replies and duplicate requests offline."""
import struct
import unittest
from unittest.mock import AsyncMock, Mock, patch

from ble_status import frame
import read_fota_flags as reader


class ReaderTests(unittest.IsolatedAsyncioTestCase):
    def test_only_exact_reads_and_needed_public_auth_requests_are_admitted(self):
        for data in reader.host.patch.READ_ARGUMENTS:
            reader.audit((4804,2),data)
        for group,offset,size in ((600,2,1),(600,14,2),(600,0,16),(601,0,1)):
            with self.assertRaises(RuntimeError):
                reader.audit((4804,2),struct.pack('<III',group,offset,size))
        for op in ((4804,3),(5296,4),(5296,8),(4842,1),(4842,2),(4562,0),(4664,4),(4586,5),(5000,0)):
            with self.assertRaises(RuntimeError):reader.audit(op,b'')
        with self.assertRaises(RuntimeError):reader.audit((4664,10),b'\3')
        with self.assertRaises(RuntimeError):reader.audit((5826,1),b'arbitrary-file')

    def test_decoder_never_substitutes_false_for_invalid_native_cache(self):
        self.assertEqual(reader.decode(1,b''),{'valid':False,'value':None,'native_result':1})
        for value in (0,1,255):
            self.assertEqual(reader.decode(0,bytes([value])+bytes(39))['value'],value)
        for result,raw in ((1,bytes(40)),(5,b''),(0,b''),(0,bytes(39)),(0,b'\0\1'+bytes(38))):
            with self.assertRaises(RuntimeError):reader.decode(result,raw)

    async def test_four_reads_once_preserve_valid_and_invalid_evidence(self):
        record = {'settings_reads':[]}
        get = AsyncMock(side_effect=[(0,b'\1'+bytes(39)),(0,bytes(40)),(1,b''),(0,bytes(40))])
        persist = Mock()
        await reader.read_flags(get,record,persist)
        self.assertEqual([x['offset'] for x in record['settings_reads']],[0,1,12,14])
        self.assertEqual(get.await_count,4)
        self.assertIsNone(record['settings_reads'][2]['decoded']['value'])
        refused = {'settings_reads':[]}
        get = AsyncMock(return_value=(5,b''))
        with self.assertRaises(RuntimeError):await reader.read_flags(get,refused,persist)
        self.assertEqual(get.await_count,1)
        self.assertEqual(refused['settings_reads'][0]['result'],5)

    async def test_transport_rejects_duplicate_read_auth_and_pin_helpers(self):
        session = reader.ReadSession(Mock(write_gatt_char=AsyncMock()))
        data = struct.pack('<III',600,0,1)
        packet = frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4804,2,len(data))+data)
        session.prepare_request(packet)
        with self.assertRaisesRegex(RuntimeError,'replayed'):session.prepare_request(packet)
        for method in (session.request,session.check):
            with self.assertRaisesRegex(RuntimeError,'PIN helper'):await method('unused')
        session.client.write_gatt_char.assert_not_awaited()
        session.authenticating = True
        session.report['sent_packets'].append('private challenge bytes')
        self.assertEqual(session.report['sent_packets'][-1],'<service authentication redacted>')

    def test_offline_default_and_missing_readiness_cannot_contact_hardware(self):
        with patch.object(reader,'capture',side_effect=AssertionError('No hardware')), patch.object(reader.host,'NativeOperationGate',side_effect=AssertionError('No lease')):
            self.assertEqual(reader.main([]),0)
            with self.assertRaisesRegex(RuntimeError,'readiness'):reader.main(['--capture'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
