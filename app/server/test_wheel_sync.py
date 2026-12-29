import gzip
import struct
import unittest

import cbor2
from .collector_decode import decode
from .collector_protocol import MAX_FILE
from .onboard_protocol import ProtocolError
from .test_collector_delivery import native_file
from .wheel_sync import compare_turns, interval, summarize
from .wheel_sync_log import decode_study


def sample(n=4,sequence=True):
    doc=cbor2.loads(gzip.decompress(native_file(range(n))))
    for i,row in enumerate(doc['recordings']):
        if sequence:row['sc']=i
        row.update(st=300+i//10,ms=300000+i*100)
        fields=row['rsp'][0]['a']
        fields['s']={k:v for k,v in fields['s'].items() if k>>16 in (5242,5000) or k==4958<<16|4}
        del fields['s'][5242<<16|11]  # Survey origin is outside the timing profile.
        fields['s'][4300<<16|2]=b'\1'
        fields['s'][4300<<16|1]=struct.pack('<iiiI',i,0,0,(2**32-70+100*i)%2**32)
        fields['fl']={5318<<16|7:{0:bytes(3)},4338<<16|3:{1:struct.pack('<h',-140),0:struct.pack('<h',160)},
            4786<<16|8:{0:b'\1'},4786<<16|11:{0:b'\1'},
            4786<<16|4:{0:struct.pack('<hhhH',0,0,(3599+2*i)%3600,(65500+i*100)%65536)}}
    return doc


def pack(doc):
    return gzip.compress(cbor2.dumps(doc),mtime=0)


class WheelClockTests(unittest.TestCase):
    def test_receipt_alignment_clips_both_wheels_and_splits_before_integrating(self):
        frames=decode_study(pack(sample(10)))['frames']
        self.assertEqual(compare_turns(frames)['windows'],[])
        for i,f in enumerate(frames):
            t=f['reference_ms']
            f.update(left_receipt_ms=t-20,right_receipt_ms=t+10,
                     left=100*i-20,right=100*i+10,session=i//5)
        out=compare_turns(frames)
        self.assertFalse(out['motion_qualified'])
        a,b=out['windows']
        self.assertEqual((a['first'],a['last'],b['first'],b['last']),(1,3,6,8))
        self.assertAlmostEqual(a['left_mm'],40)
        self.assertAlmostEqual(a['right_mm'],40)
        self.assertAlmostEqual(a['model_deg'],0)
        self.assertAlmostEqual(a['imu_deg'],.4)
        for f in frames[:5]:f['right_receipt_ms']+=250
        self.assertEqual(compare_turns(frames)['windows'],[b])
        for f in frames[:5]:f['right_receipt_ms']-=250
        frames[2]['left_receipt_ms']=frames[1]['left_receipt_ms']
        self.assertEqual(compare_turns(frames)['windows'],[b])

    def test_rollover_and_signed_wheels(self):
        for seq in (True,False):
            raw=pack(sample(100,seq))
            self.assertLess(len(raw),MAX_FILE)
            result=decode_study(raw)
            self.assertEqual(result['sequence_present'],seq)
            timing=result['timing']
            self.assertEqual(timing['longest_ms'],9900)
            self.assertEqual(timing['intervals'],99)
            first=timing['segments'][0][0]
            self.assertEqual((first['duration_ms'],first['imu_delta_deg']),(100,.2))
            self.assertEqual((first['left_mm_s'],first['right_mm_s']),(-140,160))
            self.assertFalse(timing['motion_qualified'] or timing['wheel_acquisition_time_known'])
            self.assertFalse(decode(raw)['samples'][0]['complete'])

    def test_no_bridge_across_gaps_or_lost_fields(self):
        for seq in (True,False):
            doc=sample(7,seq)
            del doc['recordings'][3]
            result=decode_study(pack(doc))['timing']
            self.assertEqual([len(s) for s in result['segments']],[2,2])

    def test_separate_receipts_explain_latency_but_cannot_mask_clock_faults(self):
        a,b=decode_study(pack(sample()))['frames'][:2]
        a.update(reference_ms=539,imu_ms=59301,pose_ticks=59363,pose_receipt_ms=644)
        b.update(reference_ms=674,imu_ms=59441,pose_ticks=59583,pose_receipt_ms=840)
        self.assertEqual(interval(a,b)[1]['clock_residual_ms'],-19)
        self.assertEqual(interval(a,{**b,'pose_ticks':59540,'pose_receipt_ms':750})[0],'clock_disagreement')
        self.assertEqual(interval(a,{**b,'pose_receipt_ms':673})[0],'clock_missing')

    def test_lost_fields_split_both_sides(self):
        for key in (4786<<16|4,4338<<16|3,4786<<16|8):
            doc=sample(7)
            del doc['recordings'][3]['rsp'][0]['a']['fl'][key][0]
            result=decode_study(pack(doc))['timing']
            self.assertEqual(result['rejected'],{'incomplete_or_unready':2})
            self.assertEqual([len(s) for s in result['segments']],[2,2])

    def test_reject_unknown_selector_or_profile(self):
        doc=sample()
        doc['recordings'][0]['rsp'][0]['a']['fl'][4338<<16|3][2]=bytes(2)
        for raw in [pack(doc),native_file(),pack(sample(101))]:
            with self.assertRaises(ProtocolError):decode_study(raw)

    def test_invalid_clocks_readiness_and_wrap(self):
        frames=decode_study(pack(sample()))['frames']
        a,b=frames[:2]
        for values in [dict(ready=False),dict(imu_ms=a['imu_ms']),dict(imu_ms=1000),
                       dict(pose_ticks=120),dict(pose_ticks=a['pose_ticks']),dict(session=2),
                       dict(reference_ms=None),dict(reference_ms=a['reference_ms']+251),
                       dict(imu_reliability_raw=0),dict(imu_ms=True),dict(yaw_tenths=1300),dict(left=1501)]:
            self.assertIsNotNone(interval(a,{**b,**values})[0],values)
        self.assertAlmostEqual(interval({**a,'yaw_tenths':1},{**b,'yaw_tenths':3599})[1]['imu_delta_deg'],-.2)
        self.assertEqual(summarize([])['longest_ms'],0)
