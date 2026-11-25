"""Wire limits for public inventory reads and its one empty-cache refresh."""
import json
import asyncio
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from ble_status import Session,frame
import capture_firmware_inventory as capture


class PublicFirmwareInventoryTests(unittest.TestCase):
    def test_discovery_count_must_settle_before_any_indexed_reads(self):
        class FakeSession:
            def __init__(self,counts):
                self.counts=iter(counts)
                self.reads=0
            async def read_field(self,key):
                if key!='count':raise AssertionError('Discovery issued an indexed read')
                self.reads+=1
                return {'value':next(self.counts)}
        async def run():
            inventory={}
            session=FakeSession([11,13,13,13])
            with patch.object(asyncio,'sleep'):
                self.assertEqual(await capture.settle_count(session,inventory,11),13)
            self.assertEqual(session.reads,4)
            self.assertTrue(inventory['discovery_stable'])
            inventory={}
            session=FakeSession([0]*7)
            with patch.object(asyncio,'sleep'):
                self.assertIsNone(await capture.settle_count(session,inventory,0))
            self.assertEqual(session.reads,7)
            self.assertFalse(inventory['discovery_stable'])
        asyncio.run(run())

    def test_indexed_getters_are_bounded_and_refresh_is_consumed_once(self):
        session=object.__new__(capture.InventorySession)
        session.node_count=2
        def packet(operation,arguments=b''):
            return frame(7,b'\0\xaf'+struct.pack('<HHH',*operation,len(arguments))+arguments)
        for operation in ((4586,4),(4664,4),(4664,10),(4842,1),(5296,8)):
            with self.assertRaises(RuntimeError):
                session.prepare_request(packet(operation))
        for index in (2,32,0xffffffff):
            with self.assertRaises(RuntimeError):
                session.prepare_request(packet((5794,3),struct.pack('<I',index)))
        with self.assertRaises(RuntimeError):
            session.prepare_request(packet((5794,3)))
        with self.assertRaises(RuntimeError):
            session.prepare_request(packet((5794,0)))
        with patch.object(Session,'prepare_request',return_value=b'allowed'):
            self.assertEqual(session.prepare_request(packet((5794,3),struct.pack('<I',1))),b'allowed')
            session.allow_refresh=True
            self.assertEqual(session.prepare_request(packet((5794,0))),b'allowed')
            with self.assertRaises(RuntimeError):
                session.prepare_request(packet((5794,0)))

    def test_string_and_board_types_preserve_empty_and_zero_without_guesses(self):
        self.assertEqual(capture.decode('ascii',b'\0'),'')
        self.assertEqual(capture.decode('version',b'\0\0'),'0.0')
        self.assertEqual(capture.decode('version',bytes((2,18))),'18.2')
        self.assertEqual(capture.decode('ascii64',b'112.3'+bytes(59)),'112.3')
        for kind,data in (('version',b'\0'),('uint32',b'\0'),('ascii64',b'112.3'),('ascii',b'bad\xff'),('none',b'\0')):
            with self.assertRaises((RuntimeError,UnicodeError)):
                capture.decode(kind,data)

    def test_schema_matches_public_metadata_and_index_types(self):
        root=Path(__file__).resolve().parent
        model=root/'private/main-p21na-112-3-model.json'
        if not model.is_file():
            self.skipTest('The private original metadata is unavailable.')
        body=json.loads(model.read_text(encoding='utf-8'))['body']
        declared={tuple(row['operation']):row for row in capture.definitions().values()}
        seen=set()
        for method in body['methods']:
            protocol={row['key']:row['value'] for row in method.get('protocol',[])}
            operation=(int(protocol.get('msgType',-1)),int(protocol.get('subCmd',-1)))
            if operation not in declared:
                continue
            self.assertIn('IAUTHENTICAITON_LEVEL_NONE',method['loginLevels'])
            definition=declared[operation]
            self.assertEqual(method.get('inParams') or [],definition['metadata_inputs'])
            self.assertEqual(method.get('outParams') or [],definition['metadata_outputs'])
            if definition['input']=='index':
                self.assertEqual(method['inParams'][0]['type'],'tISystemNodeInfo_NodeIndex')
            else:
                self.assertFalse(method.get('inParams'))
            seen.add(operation)
        self.assertEqual(seen,set(capture.OPS))
