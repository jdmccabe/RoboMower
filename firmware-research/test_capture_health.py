"""Public health operations and signed wire values are fixed and bounded."""
from hashlib import sha256
import json
import struct
import unittest
from unittest.mock import patch

from ble_status import Session,frame
from capture_map_locations import MODEL,decode
import capture_health as capture


class PublicHealthTests(unittest.TestCase):
    def test_only_exact_no_argument_health_getters_and_identity_are_allowed(self):
        session=capture.HealthSession(None)
        def packet(operation,arguments=b''):
            return frame(7,b'\0\xaf'+struct.pack('<HHH',*operation,len(arguments))+arguments)
        with patch.object(Session,'prepare_request',return_value=b'allowed'):
            for operation in capture.OPS:
                self.assertEqual(session.prepare_request(packet(operation)),b'allowed')
        for operation in ((4586,4),(4664,4),(4698,22),(5794,0),(4106,7)):
            with self.assertRaises(RuntimeError):session.prepare_request(packet(operation))
        with self.assertRaises(RuntimeError):session.prepare_request(packet((4106,11),b'\0'))

    def test_schema_is_public_and_matches_exact_metadata_widths_units_and_ranges(self):
        if not MODEL.is_file():self.skipTest('The original metadata is unavailable.')
        raw=MODEL.read_bytes();declared=capture.definitions()
        self.assertEqual(sha256(raw).hexdigest(),declared['metadata_sha256'])
        body=json.loads(raw)['body'];types={row['name']:row for row in body['types']}
        methods={row['family']+'.'+row['command']:row for row in body['methods']}
        for row in declared['methods']:
            original=methods[row['name']]
            self.assertIn('IAUTHENTICAITON_LEVEL_NONE',original['loginLevels'])
            self.assertFalse(original.get('inParams'))
            protocol={item['key']:item['value'] for item in original['protocol']}
            self.assertEqual(row['operation'],[int(protocol['msgType']),int(protocol['subCmd'])])
            expected=[];ranges={}
            for field in original['outParams']:
                kind=field['type'];units='';enums={}
                while kind in types:
                    definition=types[kind];units=units or definition.get('postfix','')
                    if definition.get('range'):ranges[field['name']]=definition['range']
                    if definition.get('enums'):enums={str(int(value['value'],0)):value['key'] for value in definition['enums']}
                    kind=definition['type']
                expected.append([field['name'],kind,{'bool':1,'uint8':1,'uint16':2,'sint16':2,'uint32':4,'sint32':4}[kind],units,enums])
            self.assertEqual(row['outputs'],expected)
            self.assertEqual(row['valid_ranges'],ranges)

    def test_signed_current_temperature_and_canonical_boolean_decode(self):
        row=capture.definitions()['methods'][0]
        wire=bytes((45,97))+struct.pack('<HhhB',19000,-900,-5,0)+bytes((92,))
        values=decode(row['outputs'],wire)
        self.assertEqual(values['current']['value'],-900)
        self.assertEqual(values['temperature']['value'],-5)
        self.assertFalse(values['isCharging']['value'])
        with self.assertRaises(RuntimeError):decode([['ready','bool',1,'',{}]],b'\x02')
