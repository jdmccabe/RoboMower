"""The dormant spot-sensitivity probe can only change 2 -> 3 -> 2 once."""
from hashlib import sha256
import json
import struct
import time
import unittest

from ble_status import frame
from capture_map_locations import MODEL
import spot_sensitivity_probe as probe


class SpotProbeTests(unittest.TestCase):
    def session(self):
        session=probe.ProbeSession(None)
        session.identity_verified=True
        session.observed_at=time.monotonic()
        return session

    def packet(self,session,value):
        return frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4710,4,1)+bytes((value,)))

    def test_two_distinct_one_shot_writes_use_current_transaction_ids(self):
        session=self.session();spot={'available':True,'enabled':False,'sensitivity':2}
        with self.assertRaises(RuntimeError):session.prepare_request(self.packet(session,3))
        session.arm('apply',2,spot)
        first=session.prepare_request(self.packet(session,3))
        with self.assertRaises(RuntimeError):session.prepare_request(self.packet(session,3))
        spot['sensitivity']=3;session.observed_at=time.monotonic();session.arm('restore',2,spot)
        second=session.prepare_request(self.packet(session,2))
        self.assertNotEqual(first[11],second[11])
        self.assertNotEqual(first[11],0)
        self.assertNotEqual(second[11],0)
        with self.assertRaises(RuntimeError):session.prepare_request(self.packet(session,2))

    def test_identity_state_enabled_flag_expected_value_and_age_gate_every_write(self):
        for change in ('identity','state','enabled','available','sensitivity','age'):
            session=self.session();spot={'available':True,'enabled':False,'sensitivity':2};state=2
            if change=='identity':session.identity_verified=False
            elif change=='state':state=5
            elif change=='enabled':spot['enabled']=True
            elif change=='available':spot['available']=False
            elif change=='sensitivity':spot['sensitivity']=1
            else:session.observed_at-=6
            with self.assertRaises(RuntimeError,msg=change):session.arm('apply',state,spot)
        session=self.session();session.arm('apply',2,{'available':True,'enabled':False,'sensitivity':2})
        with self.assertRaises(RuntimeError):session.prepare_request(self.packet(session,4))
        session.observed_at-=6
        with self.assertRaises(RuntimeError):session.prepare_request(self.packet(session,3))

    def test_metadata_declares_exact_public_state_spot_and_sensitivity_operations(self):
        if not MODEL.is_file():self.skipTest('The original metadata is unavailable.')
        raw=MODEL.read_bytes();document=probe.definitions()
        self.assertEqual(sha256(raw).hexdigest(),document['metadata_sha256'])
        body=json.loads(raw)['body'];methods={row['family']+'.'+row['command']:row for row in body['methods']}
        types={row['name']:row for row in body['types']}
        def specs(parameters):
            result=[]
            for field in parameters:
                kind=field['type'];units='';enums={}
                while kind in types:
                    definition=types[kind];units=units or definition.get('postfix','')
                    if definition.get('enums'):enums={int(value['value'],0):value['key'] for value in definition['enums']}
                    kind=definition['type']
                result.append([field['name'],kind,{'bool':1,'uint8':1,'uint16':2,'sint16':2,'uint32':4,'sint32':4}[kind],units,enums])
            return result
        for row in document['methods']:
            original=methods[row['name']]
            self.assertIn('IAUTHENTICAITON_LEVEL_NONE',original['loginLevels'])
            protocol={item['key']:item['value'] for item in original['protocol']}
            self.assertEqual(row['operation'],[int(protocol['msgType']),int(protocol['subCmd'])])
            self.assertEqual(row['inputs'],specs(original.get('inParams',[])))
            self.assertEqual(row['outputs'],specs(original.get('outParams',[])))
        setter=methods['SpotCutting.SetSensitivity']
        self.assertEqual(setter['inParams'][0]['type'],'tISpotCutting_Sensitivity')
        self.assertFalse(setter['outParams'])
        declared={row['key']:row for row in document['methods']}
        self.assertEqual(declared['state']['outputs'][0][4][2],'IMOWERAPP_STATE_STOPPED')
        self.assertEqual(declared['setter']['inputs'][0][4][2],'ISPOTCUTTING_SENSITIVITY_MEDIUM')
        self.assertEqual(declared['setter']['inputs'][0][4][3],'ISPOTCUTTING_SENSITIVITY_HIGH')

    def test_other_setters_login_and_update_are_rejected(self):
        session=self.session()
        for operation in ((4710,2),(4722,1),(4664,4),(5296,8),(4586,4)):
            packet=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*operation,0))
            with self.assertRaises(RuntimeError):session.prepare_request(packet)
