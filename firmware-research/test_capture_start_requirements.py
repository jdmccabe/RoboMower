"""Public getter framing and exact metadata checks without hardware."""
import json
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from ble_status import Session, frame
from capture_map_locations import decode
import capture_start_requirements as capture


class PublicStartRequirementsTests(unittest.TestCase):
    def test_outgoing_guard_rejects_motion_latch_changes_and_authentication(self):
        session=object.__new__(capture.StartSession)
        for operation in ((4586,4),(4586,9),(4466,19),(4466,20),(4464,7),(4664,4),(4664,10)):
            with self.assertRaises(RuntimeError):
                session.prepare_request(frame(7,b'\0\xaf'+struct.pack('<HHH',*operation,0)))
        with self.assertRaises(RuntimeError):
            session.prepare_request(frame(7,b'\0\xaf'+struct.pack('<HHH',4464,5,1)+b'\0'))
        with patch.object(Session,'prepare_request',return_value=b'allowed'):
            self.assertEqual(session.prepare_request(frame(7,b'\0\xaf'+struct.pack('<HHH',4464,5,0))),b'allowed')

    def test_scalar_decoder_keeps_gate_bits_independent_and_rejects_noncanonical_values(self):
        _,outputs=capture.definitions()[(4466,10)]
        values=decode(outputs,bytes((1,0,0,1)))
        self.assertIs(values['wheelsOkToStart']['value'],True)
        self.assertIs(values['bladeOkToStart']['value'],False)
        with self.assertRaises(RuntimeError):
            decode(outputs,bytes((1,2,0,1)))
        with self.assertRaises(RuntimeError):
            decode(outputs,bytes((1,0,0)))

    def test_schema_matches_public_zero_argument_methods_in_original_metadata_when_available(self):
        path=Path(__file__).resolve().parent/'private/main-p21na-112-3-model.json'
        if not path.is_file():
            self.skipTest('The private original metadata is unavailable.')
        body=json.loads(path.read_text(encoding='utf-8'))['body']
        types={row['name']:row for row in body['types']}
        seen=set()
        for method in body['methods']:
            protocol={row['key']:row['value'] for row in method.get('protocol',[])}
            operation=(int(protocol.get('msgType',-1)),int(protocol.get('subCmd',-1)))
            if operation not in capture.OPS:
                continue
            self.assertIn('IAUTHENTICAITON_LEVEL_NONE',method['loginLevels'])
            self.assertFalse(method.get('inParams'))
            self.assertEqual(capture.definitions()[operation][0],method['family']+'.'+method['command'])
            declared=capture.definitions()[operation][1]
            expected=[]
            for param in method['outParams']:
                name=param['type']
                units=''
                enums={}
                visited=set()
                while name in types:
                    self.assertNotIn(name,visited)
                    visited.add(name)
                    scalar=types[name]
                    units=units or scalar.get('postfix','')
                    if scalar.get('enums'):
                        enums={int(row['value'],0):row['key'] for row in scalar['enums']}
                    name=scalar['type']
                width={'bool':1,'uint8':1,'uint16':2,'uint32':4,'sint32':4}[name]
                expected.append([param['name'],name,width,units,enums])
            self.assertEqual(declared,expected)
            seen.add(operation)
        self.assertEqual(seen,set(capture.OPS))
