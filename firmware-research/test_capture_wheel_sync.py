import asyncio
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
import capture_wheel_sync as sync
import wheel_sync_profile as profile

class StationaryStudy(unittest.TestCase):
    def test_discovery_requires_three_recent_target_reports(self):
        def scan(events, record):
            def scanner(detection_callback):
                context=AsyncMock()
                async def start():
                    for address,rssi in events:
                        detection_callback(SimpleNamespace(address=address),SimpleNamespace(rssi=rssi))
                context.__aenter__.side_effect=start
                return context
            with patch.object(sync,'BleakScanner',new=scanner):
                asyncio.run(sync.wait_nearby('AA',record,clock=iter([1,8,9,10,11]).__next__,timeout=.05))
        weak=[('aa',-62),('aa',-66),('ab',-55),('aa',-90),('aa',-62)]
        record={}
        with self.assertRaises(TimeoutError):scan(weak,record)
        self.assertEqual(record,{})
        scan(weak+[('aa',-76)],record)
        self.assertEqual(record,{'nearby_rssi':-76})

    def test_trip_must_still_match_after_discovery(self):
        with patch.object(sync,'wait_nearby',new=AsyncMock()),patch.object(sync,'target',return_value=(1,'other')), \
                patch.object(sync.native,'BleakClient') as connect:
            with self.assertRaises(RuntimeError):
                asyncio.run(sync.capture(1,'aa',dict(approach_id='trip')))
            connect.assert_not_called()

    def test_approach_requires_a_new_report_for_the_same_trip(self):
        command=dict(id='trip',kind='ParkAtMaintenancePoint',created_at='1970-01-01T00:00:10+00:00',status='accepted')
        st=dict(state='IN_OPERATION',mode='POI',activity='LEAVING',inactive_reason='NONE')
        def match(status=st,source=11000,c=command):
            return sync.approach_matches(dict(commands=[c],snapshot=dict(status=status,source_timestamp=source)),'trip')
        with patch.object(sync.time,'time',return_value=13):
            self.assertTrue(match())
            self.assertFalse(match(source=9900))
            self.assertFalse(match(c=dict(command,id='other')))
            self.assertFalse(match(c=dict(command,status='uncertain')))
            for change in [dict(mode='HOME'),dict(activity='STOPPED_IN_GARDEN'),dict(inactive_reason='SEARCHING_FOR_SATELLITES')]:
                self.assertFalse(match(dict(st,**change)))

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
        for flags,n in [(dict(observe_return=True),6),(dict(approach_id='trip'),12)]:
            ticks[0]=0
            record=dict(id='travel',queries=[],frames=[],**flags)
            with patch.object(sync.asyncio,'sleep',new=AsyncMock()),patch.object(sync.time,'monotonic_ns',side_effect=lambda:ticks[0]*1000000):
                asyncio.run(sync.collect(read,record))
            self.assertEqual(len(record['references']),n)
            self.assertEqual(record['timing']['rejected'],{'discontinuity':n-1})
            self.assertEqual([len(s) for s in record['timing']['segments']],[29]*n)
            self.assertEqual(len(record['comparison']['windows']),n)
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
