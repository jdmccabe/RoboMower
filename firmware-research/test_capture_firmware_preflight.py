"""Fixed firmware checks never install, authenticate or turn a weak match into approval."""
from copy import deepcopy
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock,MagicMock,patch

from ble_status import Session,frame
import capture_firmware_preflight as capture


class FirmwarePreflightTests(unittest.TestCase):
    def test_exact_private_metadata_and_signed_existing_packages_match(self):
        capture.audit_metadata()
        if not capture.package.PACKAGES.is_dir():self.skipTest('Private qualified packages are unavailable.')
        summary=capture.local_packages()
        self.assertEqual(summary,capture.definitions()['packages'])

    def test_all_conditions_include_the_owner_selected_25_percent_floor(self):
        queries=[]
        for row in capture.definitions()['methods']:
            gate=row['gate'];value=gate.get('equals',gate.get('minimum'))
            queries.append({'name':row['name'],'result':0,'values':{gate['field']:{'value':value}}})
        self.assertTrue(capture.eligible(queries))
        for index,row in enumerate(capture.definitions()['methods']):
            changed=deepcopy(queries);field=row['gate']['field'];value=changed[index]['values'][field]['value']
            changed[index]['values'][field]['value']=24 if row['gate']['id']=='battery' else not value if type(value) is bool else value+1
            self.assertFalse(capture.eligible(changed),row['gate']['id'])
        for missing in ([],queries[:-1]):self.assertFalse(capture.eligible(missing))
        changed=deepcopy(queries);changed[0].update(result=1,values=None)
        self.assertFalse(capture.eligible(changed))

    def test_only_every_exact_fingerprint_establishes_an_image_match(self):
        declared=capture.definitions()
        for label,image in declared['images'].items():
            blocks=deepcopy(image['blocks'])
            self.assertEqual(capture.image_match(blocks),label)
            self.assertIsNone(capture.image_match(blocks[:-1]))
            blocks[5]['sha256']='0'*64
            self.assertIsNone(capture.image_match(blocks))

    def test_wire_guard_allows_only_fixed_status_hash_paths_and_keepalive(self):
        session=capture.PreflightSession(None)
        def packet(op,data=b''):return frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)
        with patch.object(Session,'prepare_request',return_value=b'allowed'):
            for op,data in session.allowed:self.assertEqual(session.prepare_request(packet(op,data)),b'allowed')
        for op,data in [((4842,1),b''),((4562,0),b''),((4664,4),b'\0\0'),((4664,10),b'\2'),
                ((5296,8),b''),((5296,4),b''),((4826,5),b''),((4586,4),b''),
                ((5826,1),b'\1\1\0cxu-fw-sha256-000001\0'),((5826,1),b'\1\1\0arbitrary-file\0'),
                ((5826,1),b'\1\1\0cxu-fw-sha256-200000\0'),((4674,2),b'\0')]:
            with self.assertRaises(RuntimeError,msg=str(op)):session.prepare_request(packet(op,data))


class FirmwareCaptureFlowTests(unittest.IsolatedAsyncioTestCase):
    async def run_capture(self,battery):
        queries=[]
        for row in capture.definitions()['methods']:
            gate=row['gate'];value=battery if gate['id']=='battery' else gate['equals']
            queries.append({'name':row['name'],'result':0,'values':{gate['field']:{'value':value}}})
        state={'queries':queries}
        session=MagicMock();session.read_status=AsyncMock();session.close_link=AsyncMock()
        session.report={'queries':[{'result':0,'text':capture.VERSION},{'result':0,'payload_hex':'01000000','value':1}]}
        client=MagicMock();client.start_notify=AsyncMock();client.stop_notify=AsyncMock()
        context=MagicMock();context.__aenter__=AsyncMock(return_value=client);context.__aexit__=AsyncMock(return_value=False)
        blocks=capture.definitions()['images']['baseline']['blocks']
        hashes=AsyncMock(side_effect=[bytes.fromhex(row['sha256']) for row in blocks]);alive=AsyncMock()
        record={'blocks':[],'keep_alive':[]}
        with TemporaryDirectory() as temp,patch.object(capture,'BleakClient',return_value=context),patch.object(capture,'PreflightSession',return_value=session),patch.object(capture.asyncio,'sleep',new=AsyncMock()),patch.object(capture,'status_snapshot',new=AsyncMock(return_value=state)),patch.object(capture,'identity_again',new=AsyncMock(return_value={'serial_number':1,'version':capture.VERSION})),patch.object(capture.verifier,'read_fingerprint',new=hashes),patch.object(capture,'keep_awake',new=alive):
            await capture.capture(record,Path(temp)/'capture.json','00:11:22:33:44:55',1)
        session.close_link.assert_awaited_once();client.stop_notify.assert_awaited_once()
        return record,hashes,alive

    async def test_24_percent_captures_status_but_skips_flash_and_keepalive(self):
        record,hashes,alive=await self.run_capture(24)
        self.assertEqual(record['status'],'FIRMWARE_PREFLIGHT_CAPTURED')
        self.assertEqual(record['blocks'],[]);self.assertNotIn('after',record)
        hashes.assert_not_awaited();alive.assert_not_awaited()

    async def test_25_percent_reads_all_blocks_and_rechecks_without_installing(self):
        record,hashes,alive=await self.run_capture(25)
        self.assertEqual(record['status'],'FIRMWARE_PREFLIGHT_CAPTURED')
        self.assertEqual(hashes.await_count,128);self.assertEqual(alive.await_count,8)
        self.assertEqual(capture.image_match(record['blocks']),'baseline')
        self.assertTrue(capture.eligible(record['after']['queries']))
