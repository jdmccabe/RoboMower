"""Public security capture preserves native types and rejects all edits/login."""
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock,MagicMock,patch

from ble_status import frame
import capture_security as security


class SecurityCaptureTests(unittest.TestCase):
    def test_original_public_interfaces_widths_and_name_codec_match(self):
        if not security.MODEL.is_file():self.skipTest('Original private metadata is unavailable.')
        security.audit_metadata()
        declared=security.definitions();methods={row['name']:row for row in declared['methods']}
        self.assertEqual(len(methods),9)
        self.assertEqual(methods['System.GetUserMowerName']['outputs'],[['name','utf16le',42,'',{}]])
        self.assertEqual(methods['Calendar.GetTime']['outputs'],[['time','uint32',4,'s',{}]])
        self.assertEqual(declared['geofence_coordinate_scale'],10000000)

    def test_utf16_name_stops_at_aligned_nul_without_losing_unicode(self):
        row=next(row for row in security.definitions()['methods'] if row['name']=='System.GetUserMowerName')
        encoded=('Mäher 草🌱\0').encode('utf-16-le').ljust(42,b'\0')
        self.assertEqual(security.decode_values(row,encoded),{'name':{'value':'Mäher 草🌱','units':''}})
        self.assertEqual(security.decode_values(row,bytes(42)),{'name':{'value':'','units':''}})
        for payload in (b'a',bytes(40),b'\0\xd8'+bytes(40)):
            with self.assertRaises(RuntimeError):security.decode_values(row,payload)

    def test_negative_coordinates_and_distinct_zero_geofence_enums(self):
        rows={row['name']:row for row in security.definitions()['methods']}
        values=security.decode_values(rows['GeoFence.GetAllSettings'],struct.pack('<???Hii',True,False,True,500,-895012345,430123456))
        self.assertEqual(values['longitude']['value'],-895012345)
        state=security.decode_values(rows['GeoFence.GetState'],b'\0')['state']
        status=security.decode_values(rows['GeoFence.GetStatus'],b'\0')['status']
        self.assertEqual(state['enum'],'GEOFENCE_STATE_INSIDE')
        self.assertEqual(status['enum'],'IGEOFENCE_OUTSIDE')

    def test_unknown_enum_and_zero_clock_remain_values(self):
        rows={row['name']:row for row in security.definitions()['methods']}
        self.assertEqual(security.decode_values(rows['Calendar.GetTime'],bytes(4))['time']['value'],0)
        unknown=security.decode_values(rows['GeoFence.GetState'],b'\x7f')['state']
        self.assertEqual(unknown['value'],127);self.assertEqual(unknown['enum'],'UNKNOWN_NATIVE_VALUE')

    def test_only_the_nine_no_argument_getters_and_identity_are_allowed(self):
        session=security.SecuritySession(None)
        with patch.object(security.Session,'prepare_request',return_value=b'allowed'):
            for operation in security.OPS|set(security.IDENTITY):
                self.assertEqual(session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*operation,0))),b'allowed')
        for operation,data in (((4664,4),b'\0\0'),((4664,14),b''),((4664,10),b'\2'),((4736,0),b'\0'),
                ((4734,1),b'\1'),((5296,8),b''),((4586,4),b''),((4736,22),b'\0')):
            with self.assertRaises(RuntimeError):session.prepare_request(frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*operation,len(data))+data))


class SecurityWireTests(unittest.IsolatedAsyncioTestCase):
    async def test_getter_uses_utf16_codec_and_preserves_failed_result(self):
        session=security.SecuritySession(None)
        row=next(row for row in security.definitions()['methods'] if row['name']=='System.GetUserMowerName')
        payload=('Mäher 草🌱\0').encode('utf-16-le').ljust(42,b'\0')
        def response(code,data,length=None):
            return frame(session.channel,b'\1\xaf'+struct.pack('<HHBH',*row['operation'],code,len(data) if length is None else length)+data)
        session.exchange=AsyncMock(return_value=response(0,payload))
        result=await session.getter(row)
        self.assertEqual(result['values']['name']['value'],'Mäher 草🌱')
        self.assertEqual(result['operation'],[4698,3]);self.assertEqual(result['arguments_hex'],'')
        session.exchange.return_value=response(1,b'')
        result=await session.getter(row);self.assertEqual(result['result'],1);self.assertIsNone(result['values'])
        session.exchange.return_value=response(0,payload,length=40)
        with self.assertRaisesRegex(RuntimeError,'Malformed security reply'):await session.getter(row)

    async def test_wrong_identity_closes_link_before_any_security_getter(self):
        session=MagicMock();session.close_link=AsyncMock();session.getter=AsyncMock();session.read_status=AsyncMock()
        session.report={'queries':[{'result':0,'text':security.VERSION},{'result':0,'payload_hex':'01000000','value':1}]}
        client=MagicMock();client.start_notify=AsyncMock();client.stop_notify=AsyncMock()
        context=MagicMock();context.__aenter__=AsyncMock(return_value=client);context.__aexit__=AsyncMock(return_value=False)
        record={'queries':[],'identity_verified':False}
        with TemporaryDirectory() as temp,patch.object(security,'BleakClient',return_value=context),patch.object(security,'SecuritySession',return_value=session),patch.object(security.asyncio,'sleep',new=AsyncMock()):
            with self.assertRaisesRegex(RuntimeError,'expected mower serial'):await security.capture(record,Path(temp)/'capture.json','00:11:22:33:44:55',2)
        session.getter.assert_not_awaited();session.close_link.assert_awaited_once();client.stop_notify.assert_awaited_once()
        self.assertFalse(record['identity_verified'])
