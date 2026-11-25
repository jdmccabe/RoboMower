"""Public settings snapshot reads never authorize setters or owner login."""
from hashlib import sha256
import json
import struct
import unittest
from unittest.mock import patch

from ble_status import Session,frame
from capture_map_locations import MODEL,decode
import capture_native_settings as capture


class PublicSettingsTests(unittest.TestCase):
    def test_fixed_getters_only_no_setter_login_or_arguments(self):
        session=capture.SettingsSession(None)
        def packet(operation,arguments=b''):
            return frame(7,b'\0\xaf'+struct.pack('<HHH',*operation,len(arguments))+arguments)
        with patch.object(Session,'prepare_request',return_value=b'allowed'):
            for operation in capture.OPS:
                self.assertEqual(session.prepare_request(packet(operation)),b'allowed')
        for operation in ((4722,1),(4722,3),(4460,5),(4460,7),(4710,2),(4710,4),(4692,3),(4692,5),(4664,4),(5296,8)):
            with self.assertRaises(RuntimeError):session.prepare_request(packet(operation))
        with self.assertRaises(RuntimeError):session.prepare_request(packet((4722,5),b'\0'))

    def test_schema_matches_public_metadata_and_enum_descriptions(self):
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
            outputs=[];labels={}
            for field in original['outParams']:
                kind=field['type'];units='';enums={}
                while kind in types:
                    definition=types[kind];units=units or definition.get('postfix','')
                    if definition.get('enums'):
                        enums={int(value['value'],0):value['key'] for value in definition['enums']}
                        labels[field['name']]={str(int(value['value'],0)):value['description'] for value in definition['enums']}
                    kind=definition['type']
                outputs.append([field['name'],kind,{'bool':1,'uint8':1,'uint16':2,'sint16':2,'uint32':4,'sint32':4}[kind],units,enums])
            self.assertEqual(row['outputs'],outputs)
            self.assertEqual(row['enum_labels'],labels)

    def test_zero_enum_is_always_on_and_unknown_codes_are_retained(self):
        row=capture.definitions()['methods'][0]
        values=decode(row['outputs'],bytes((1,0,0)))
        self.assertEqual(values['scheme']['value'],0)
        self.assertEqual(values['scheme']['enum'],'IHEADLIGHTS_SCHEME_ALWAYS_ON')
        self.assertTrue(values['available']['value'])
        unknown=decode(row['outputs'],bytes((0,0,77)))
        self.assertEqual(unknown['scheme']['value'],77)
        self.assertEqual(unknown['scheme']['enum'],'UNKNOWN_NATIVE_VALUE')
        with self.assertRaises(RuntimeError):decode(row['outputs'],bytes((2,0,1)))
