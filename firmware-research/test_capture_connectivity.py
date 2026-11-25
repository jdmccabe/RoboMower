"""Fixed public wire access, exact metadata and simulated capture; no mower."""
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import unittest
from unittest.mock import AsyncMock,patch

from ble_status import Session,frame
from capture_map_locations import MODEL,decode
import capture_connectivity as capture


class ConnectivityWireTests(unittest.TestCase):
    def test_only_fixed_public_no_argument_getters_not_auth_scan_or_network_edits(self):
        session=capture.ConnectivitySession(None)
        packet=lambda op,args=b'':frame(7,b'\0\xaf'+struct.pack('<HHH',*op,len(args))+args)
        with patch.object(Session,'prepare_request',return_value=b'allowed'):
            for operation in capture.OPS:self.assertEqual(session.prepare_request(packet(operation)),b'allowed')
        for operation in ((4664,4),(4664,10),(5916,3),(5916,27),(5916,28),(5916,42),(5916,53),(5916,55),(4738,14),(4842,1)):
            with self.subTest(operation=operation),self.assertRaises(RuntimeError):session.prepare_request(packet(operation))
        with self.assertRaises(RuntimeError):session.prepare_request(packet((5916,17),b'\0'))

    def test_schema_matches_public_metadata_widths_units_enums_and_numeric_ranges(self):
        raw=MODEL.read_bytes();schema=capture.definitions();self.assertEqual(sha256(raw).hexdigest(),schema['metadata_sha256'])
        body=json.loads(raw)['body'];types={row['name']:row for row in body['types']}
        methods={row['family']+'.'+row['command']:row for row in body['methods']}
        widths={'bool':1,'uint8':1,'sint8':1,'uint16':2,'sint16':2,'uint32':4,'sint32':4}
        for row in schema['methods']:
            original=methods[row['name']];self.assertFalse(original['inParams']);self.assertIn('IAUTHENTICAITON_LEVEL_NONE',original['loginLevels'])
            protocol={p['key']:int(p['value']) for p in original['protocol']};self.assertEqual(row['operation'],[protocol['msgType'],protocol['subCmd']])
            expected=[];ranges={}
            for field in original['outParams']:
                kind=field['type'];unit='';enums={}
                while kind in types:
                    definition=types[kind];unit=unit or definition.get('postfix','');bounds=definition.get('range',{})
                    if 'start' in bounds and 'stop' in bounds:ranges[field['name']]=bounds
                    if definition.get('enums'):enums={str(int(value['value'],0)):value['key'] for value in definition['enums']}
                    kind=definition['type']
                expected.append([field['name'],kind,widths[kind],unit,enums])
            self.assertEqual(row['outputs'],expected);self.assertEqual(row['valid_ranges'],ranges)

    def test_signed_rssi_and_canonical_boolean_wire_values(self):
        rows={row['name']:row for row in capture.definitions()['methods']}
        self.assertEqual(decode(rows['Wifi.GetRssi']['outputs'],bytes([183]))['rssi'],{'value':-73,'units':'dBm'})
        with self.assertRaises(RuntimeError):decode(rows['Wifi.IsConnected']['outputs'],b'\2')
        with self.assertRaises(RuntimeError):decode(rows['Wifi.GetRssi']['outputs'],b'\0\0')


class ConnectivityCaptureTests(unittest.IsolatedAsyncioTestCase):
    async def test_json_enum_keys_decode_known_wire_codes_without_touching_sealed_decoder(self):
        session=capture.ConnectivitySession(None);session.channel=7
        row=next(row for row in capture.definitions()['methods'] if row['name']=='Wifi.GetOwner')
        reply=frame(7,b'\1\xaf'+struct.pack('<HHBH',5916,52,0,1)+b'\0')
        with patch.object(session,'exchange',new=AsyncMock(return_value=reply)):
            result=await session.getter(row)
        self.assertEqual(result['values']['owner']['enum'],'IWIFI_OWNER_OPERATOR')

    async def run_capture(self,version=capture.VERSION):
        client=AsyncMock();client.__aenter__.return_value=client
        session=AsyncMock();session.report={'queries':[]};session.receive=lambda *args:None
        async def identity(*args,**kwargs):
            session.report['queries']=[{'result':0,'text':version},{'result':0,'payload_hex':'01000000','value':1}]
        session.read_status.side_effect=identity
        async def getter(row):return {'name':row['name'],'result':0}
        session.getter.side_effect=getter
        with TemporaryDirectory(dir=capture.ROOT.parent/'app/private/test-workspaces') as temp:
            record={'queries':[]}
            with (patch.object(capture,'BleakClient',return_value=client),patch.object(capture,'ConnectivitySession',return_value=session),
                    patch.object(capture.asyncio,'sleep',new=AsyncMock())):
                if version==capture.VERSION:await capture.capture(record,Path(temp)/'capture.json','AA:BB:CC:DD:EE:FF',1)
                else:
                    with self.assertRaises(RuntimeError):await capture.capture(record,Path(temp)/'capture.json','AA:BB:CC:DD:EE:FF',1)
        return record,session,client

    async def test_identity_then_one_pass_through_ten_getters_and_close(self):
        record,session,client=await self.run_capture()
        self.assertEqual(record['status'],'PUBLIC_CONNECTIVITY_CAPTURED');self.assertTrue(record['identity_verified'])
        self.assertEqual(session.getter.await_count,10);session.close_link.assert_awaited_once();client.stop_notify.assert_awaited_once()

    async def test_identity_mismatch_closes_before_connection_getters(self):
        record,session,client=await self.run_capture('unexpected version')
        self.assertNotIn('identity_verified',record);session.getter.assert_not_awaited();session.close_link.assert_awaited_once()
