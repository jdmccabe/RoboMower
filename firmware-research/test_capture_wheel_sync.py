import asyncio
import struct
import unittest
from unittest.mock import patch, AsyncMock
import capture_wheel_sync as sync
import wheel_sync_profile as profile

class StationaryStudy(unittest.TestCase):
    def test_finite_profile_with_original_envelope(self):
        if not sync.native.MODEL.is_file() or not all(
                (profile.envelope.profile.PRIVATE/name).is_file() for name,_ in profile.envelope.profile.SOURCES):
            self.skipTest('Private native profile sources unavailable')
        raw,settings=profile.build()
        commands=profile.cbor2.loads(raw)['nodes'][0]['commands']
        self.assertEqual(len(commands),13)
        self.assertEqual([c['payload'] for c in commands[:4]],['01','00','00',''])
        self.assertTrue(all(c['desc']!='RoboMower.LoggingMaintenanceV1' for c in commands))
        self.assertEqual(struct.unpack('<B3x3I3B64sx',settings),
                         (1,100,100,1,1,0,0,b'Configs/RoboMowerSync1'.ljust(64,b'\0')))

    def test_return_reference_reads_split_windows(self):
        ticks=[0]
        async def read(spec):
            ticks[0]+=35
            values={f[0]:{'value':True if f[1]=='bool' else 0} for f in spec['outputs']}
            if 'time' in values:values['time']['value']=ticks[0]
            if 'speed' in values and spec['key']!='blade_rpm':values['speed']['value']=250
            return dict(result=0,values=values)
        record=dict(id='return',queries=[],frames=[],observe_return=True)
        with patch.object(sync.asyncio,'sleep',new=AsyncMock()),patch.object(sync.time,'monotonic_ns',side_effect=lambda:ticks[0]*1000000):
            asyncio.run(sync.collect(read,record))
        self.assertEqual(len(record['references']),6)
        self.assertEqual(record['timing']['rejected'],{'discontinuity':5})
        self.assertEqual([len(s) for s in record['timing']['segments']],[29]*6)
        self.assertFalse(record['timing']['motion_qualified'])

    def test_sequence_and_abort(self):
        for fail in (None,'motion','blade','read','unready','changed'):
            keys=[]
            async def get(r):
                key=r['key']
                keys.append(key)
                data={field[0]:{'value':0} for field in r['outputs']}
                if key in ('imu_ready','odometry_ready'):
                    data['isReady']['value']=fail!='unready'
                if key=='sensor_ok':data['isOk']['value']=True
                if key=='imu_reliable':data['isReliable']['value']=int(fail!='changed' or keys.count(key)==1)
                if fail=='blade' and key=='blade_rpm':data['speed']['value']=1000
                if fail=='motion' and key=='wheel_left_speed':data['speed']['value']=1
                if 'time' in data:data['time']['value']=keys.count(key)*100
                return dict(result=int(key=='wheel_right_speed' and fail=='read'),values=data)
            record=dict(id='test',queries=[],frames=[])
            with patch.object(sync.asyncio,'sleep',new=AsyncMock()),patch.object(sync,'COUNT',4):
                if fail:
                    with self.assertRaises(RuntimeError):asyncio.run(sync.collect(get,record))
                    self.assertNotIn('timing',record)
                    if fail!='changed':self.assertLessEqual(len(record['frames']),1)
                else:
                    asyncio.run(sync.collect(get,record))
                    self.assertEqual(keys,list(sync.CHECKS+sync.ORDER*4+sync.CHECKS))
                    self.assertEqual(len(record['frames']),4)
                    self.assertFalse(record['timing']['motion_qualified'])
