"""Separate fixture inbox. The current survey receiver must reject other profiles."""
import gzip
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import cbor2
from .collector_decode import decode, WHEEL_PROFILE
from .collector_protocol import encode_file
from .collector_store import CollectorProfile,CollectorStore
from .onboard_protocol import AuthenticationError
from .onboard_store import OnboardConflict
from .test_collector_delivery import DEVICE,KEY,MID,SERIAL,native_file

def sample():
    doc=cbor2.loads(gzip.decompress(native_file()))
    for row in doc['recordings']:
        fl=row['rsp'][0]['a']['fl']
        fl[4338<<16|3]={1:struct.pack('<h',-210),0:struct.pack('<h',225)}
        fl[4338<<16|14]={i:struct.pack('<Bi',i,-32769+i) for i in (0,1)}
    return doc

def file(doc):return gzip.compress(cbor2.dumps(doc),mtime=0)

class WheelDelivery(unittest.TestCase):
    def test_selector_is_required_and_echo_is_checked(self):
        self.assertFalse(decode(file(sample()))['samples'][0]['complete'])
        self.assertFalse(decode(native_file(),wheels=True)['samples'][0]['complete'])
        for op,bad in [(3,{0:bytes(2),2:bytes(2)}),(3,bytes(2)),(3,{0:b'',1:bytes(2)}),
                       (14,{1:bytes(5),0:bytes(5)})]:
            doc=sample()
            doc['recordings'][0]['rsp'][0]['a']['fl'][4338<<16|op]=bad
            self.assertFalse(decode(file(doc),wheels=True)['samples'][0]['complete'])

    def test_profile_bound_delivery_keeps_left_and_right_separate(self):
        profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY,WHEEL_PROFILE)}
        original={DEVICE:CollectorProfile(MID,SERIAL,KEY)}
        raw=encode_file(DEVICE,SERIAL,0,file(sample()),KEY,WHEEL_PROFILE)
        with TemporaryDirectory() as folder:
            store=CollectorStore(Path(folder)/'wheels.sqlite3')
            with self.assertRaises(AuthenticationError):store.accept(raw,original)
            self.assertEqual(store.accept(raw,profiles)[1]['new_samples'],12)
            self.assertEqual(store.accept(raw,profiles)[1]['new_samples'],0)
            with self.assertRaises(OnboardConflict):
                store.accept(encode_file(DEVICE,SERIAL,1,native_file(),KEY),original)
            import json
            with store.connect() as db:
                rows=[json.loads(x) for x, in db.execute('SELECT payload FROM collector_samples')]
            self.assertEqual(len(rows),12)
            for row in rows:
                self.assertTrue(row['complete'])
                r=row['readings']
                self.assertEqual(r['wheel_left_speed']['speed_mm_s'],-210)
                self.assertEqual(r['wheel_right_speed']['speed_mm_s'],225)
                self.assertEqual(r['wheel_left_rotation']['counter_raw'],-32768)
                self.assertEqual(r['wheel_right_rotation']['counter_raw'],-32769)
