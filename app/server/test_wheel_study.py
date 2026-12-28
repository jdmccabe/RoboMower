from datetime import timedelta
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from . import wheel_study
from .main import create_app
from .map_locations import timestamp
from .native_telemetry import contract, decode_capture
from .test_map_locations import site,snapshot
from .test_native_telemetry import capture
from . import test_native_telemetry_service as fixtures


def trace(count=9,dx=0,angle=0,left=240,right=240,period=500):
    record=capture(count)
    record['format']=wheel_study.FORMAT
    t=timestamp(record['samples'][0]['started_at'])
    for i,s in enumerate(record['samples']):
        rows={q['key']:q for q in s['queries']}
        s['queries']=[rows[k] for k in wheel_study.KEYS]
        for key in ('pose_before','pose_after'):
            rows[key]['values']['heading']['value']=(3590+i*angle)%3600
            rows[key]['values']['x']['value']+=i*dx
        for key,val in [('wheel_left_speed',left),('wheel_right_speed',right)]:
            rows[key]['values']['speed']['value']=val
        now=t+timedelta(milliseconds=period*i)
        s['started_at']=now.isoformat()
        for q in s['queries']:
            q['started_at']=now.isoformat()
            now+=timedelta(milliseconds=10)
            q['observed_at']=now.isoformat()
        s['finished_at']=now.isoformat()
        s['elapsed_ms']=len(s['queries'])*10
    record['finished_at']=s['finished_at']
    return record


def report(r):
    return decode_capture(r,snapshot(),site(),None)['wheel_study']


class WheelStudy(unittest.TestCase):
    def test_replay_simulator_with_sequential_wheel_reads(self):
        # Round the measured BLE period to 810 ms. Read the two wheels at
        # different instants. No internal spin, traction or rut data goes
        # into the detector. Rim speed follows the setpoint in this model.
        code="""
        import {compareEscape} from './src/wheelExperiment.ts'
        for(const patch of ['grass','firm','hung'])
          for(const turn of ['Pivot left','Pivot right','Back then left','Back then right']){
            const rows=[]
            const result=compareEscape({patch,slope:11.4,margin:.25,left:0,right:0},turn,
              v=>rows.push([v.x,v.y,v.yawDegrees,v.left,v.right]))
            console.log(JSON.stringify({patch,turn,outcome:result.outcome,rows}))
          }
        """
        lines=subprocess.check_output(['node','--input-type=module','-e',code],
                                      cwd=Path(__file__).resolve().parents[1],timeout=20).splitlines()
        self.assertEqual(len(lines),12)
        for line in lines:
            case=json.loads(line)
            rows=case['rows']
            times=range(0,len(rows)*50-100,810)
            record=trace(count=len(times),period=810)
            for sample,ms in zip(record['samples'],times):
                readings={q['key']:q['values'] for q in sample['queries']}
                for key,delay in [('pose_before',0),('pose_after',100)]:
                    x,y,yaw,*_=rows[(ms+delay)//50]
                    for channel,value in [('x',x*1000),('y',y*1000),('heading',yaw*10)]:
                        readings[key][channel]['value']=round(value)
                readings['wheel_left_speed']['speed']['value']=round(rows[(ms+30)//50][3]*1000)
                readings['wheel_right_speed']['speed']['value']=round(rows[(ms+75)//50][4]*1000)
            view=report(record)
            with self.subTest(ground=case['patch'],turn=case['turn']):
                if case['patch']=='grass' and case['turn'].startswith('Pivot'):
                    self.assertEqual(case['outcome'],'Boundary hold')
                    self.assertTrue(view['weak_turns'])
                elif case['patch']=='hung':
                    self.assertEqual(case['outcome'],'No progress')
                    self.assertLess(view['longest_run_ms'],3000)
                    self.assertFalse(view['weak_turns'])
                else:
                    self.assertEqual(case['outcome'],'Cleared')
                    self.assertFalse(view['weak_turns'] or view['candidates'] or view['pivot_drift'])

    def test_pivot_at_simulated_speed_and_observed_sampling_period(self):
        for sign in (-1,1):
            setup=dict(left=120*sign,right=-120*sign,period=810)
            stalled=report(trace(**setup))
            self.assertEqual(stalled['pivots'],9)
            self.assertEqual(stalled['candidates'],[dict(start=0,flag=4,end=8)])
            self.assertEqual(stalled['pivot_drift'],[])
            sliding=report(trace(dx=100,**setup))
            self.assertEqual(sliding['pivot_drift'],[dict(start=0,flag=4,end=8)])
            self.assertFalse(sliding['candidates'])
            for dx in (0,100):
                turning=report(trace(dx=dx,angle=278*sign,**setup))
                self.assertFalse(turning['candidates'] or turning['pivot_drift'])
        self.assertEqual(report(trace(left=120,right=120))['moving'],0)
        self.assertFalse(report(trace(left=-240,right=130,dx=100))['pivot_drift'])

    def test_switchbacks_and_bad_fixes_break_the_window(self):
        for key in ('switch','fix'):
            r=trace(left=-120,right=120,period=810,dx=120,count=8)
            for i,s in enumerate(r['samples']):
                rows={q['key']:q for q in s['queries']}
                if key=='switch' and i>=4:
                    for side in ('left','right'):
                        rows[f'wheel_{side}_speed']['values']['speed']['value']*=-1
                if key=='fix' and i==3:rows['reliable_after']['values']['isReliable']['value']=False
            result=report(r)
            self.assertLess(result['longest_run_ms'],3000)
            self.assertFalse(result['candidates'] or result['pivot_drift'])

    def test_weak_turn_with_progress_and_noisy_stationary_counters(self):
        for sign in (-1,1):
            setup=dict(count=3,period=810,left=120*sign,right=-120*sign)
            slow=report(trace(dx=50,angle=140*sign,**setup))
            self.assertEqual(slow['weak_turns'],[dict(start=0,flag=2,end=2,
                             yaw_deg=28,model_deg=55.7,differential_mm=389)])
            self.assertEqual(slow['candidates'],[])
            self.assertEqual(report(trace(angle=278*sign,**setup))['weak_turns'],[])
            broken=trace(**setup)
            next(q for q in broken['samples'][1]['queries'] if q['key']=='wheel_right_speed').update(result=1,values=None)
            self.assertEqual(report(broken)['weak_turns'],[])
        idle=trace(left=0,right=0)
        for i,s in enumerate(idle['samples']):
            next(q for q in s['queries'] if q['key']=='wheel_right_rotation')['values']['counter']['value']=i%2
        self.assertFalse(report(idle)['weak_turns'])

    def test_opposing_wheels_keep_uneven_turns_separate_from_balanced_pivots(self):
        r=trace(count=7,left=120,right=-60,angle=-90,period=750)
        def data(i,key):
            return next(q for q in r['samples'][i]['queries'] if q['key']==key)['values']
        for i in range(7):
            data(i,'orientation')['yaw']['value']=(-1790-i*100+1800)%3600-1800
        view=report(r)
        self.assertEqual(view['pivots'],0)
        self.assertEqual(view['turns'],[dict(start=0,end=6,model_deg=-116.,heading_deg=-54.,
                                             orientation_deg=-60.,review=True)])
        data(2,'sensor_ok')['isOk']['value']=False
        turn=report(r)['turns'][0]
        self.assertIsNone(turn['orientation_deg'])
        self.assertFalse(turn['review'])
        data(3,'reliable_before')['isReliable']['value']=False
        self.assertEqual([(t['start'],t['end']) for t in report(r)['turns']],[(0,2),(4,6)])
        data(1,'wheel_left_speed')['speed']['value']=-120
        data(1,'wheel_right_speed')['speed']['value']=60
        self.assertEqual([t['start'] for t in report(r)['turns']],[4])

    def test_low_progress_and_normal_maneuvers(self):
        for left,right in [(240,240),(-240,-240),(0,240),(-240,240)]:
            view=report(trace(left=left,right=right))
            self.assertEqual(view['candidates'],[dict(start=0,flag=6,end=8)])
            self.assertEqual(view['max_pair_span_ms'],20)
        for record in [trace(left=0,right=0),trace(dx=100),trace(dx=-120,left=-240,right=-240),
                       trace(angle=140,left=180,right=-180),trace(period=1600),trace(count=6)]:
            self.assertEqual(report(record)['candidates'],[])

    def test_unreliable_heading_missing_speed_or_bad_timing_breaks_evidence(self):
        for change in ('speed','position','time','heading'):
            r=trace()
            s=r['samples'][4]
            rows={q['key']:q for q in s['queries']}
            if change=='speed':rows['wheel_left_speed'].update(result=1,values=None)
            if change=='position':rows['reliable_after']['values']['isReliable']['value']=False
            if change=='time':s['elapsed_ms']=900
            if change=='heading':rows['pose_before']['values']['accuracyHeading']['value']=150
            self.assertEqual(report(r)['candidates'],[])

    def test_independent_format_and_fixed_order(self):
        self.assertEqual(len(contract()['sample']),25)
        self.assertEqual(report(trace(60))['samples'],60)
        with self.assertRaises(ValueError):report(trace(61))
        with self.assertRaises(ValueError):report(dict(trace(),format='robomower-native-telemetry-v1'))
        r=trace()
        r['samples'][0]['queries'][3]['arguments_hex']='00'
        with self.assertRaises(ValueError):report(r)

    def test_api_scope_partial_retention_and_export(self):
        fixture=fixtures.NativeTelemetryServiceTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        sha=fixture.setup_mower()
        req=dict(expected_mower_id='location-fixture',expected_map_sha256=sha)
        record=dict(trace(),status='NATIVE_TELEMETRY_PARTIAL')
        path='/api/native-telemetry/wheel-study'
        with TestClient(create_app(fixture.service)) as client, patch.object(fixture.bridge,'capture',return_value=record) as read:
            self.assertEqual(client.post(path,json=dict(req,expected_mower_id='bad')).status_code,400)
            self.assertEqual(client.post(path,json=dict(req,expected_map_sha256='f'*64)).status_code,400)
            self.assertEqual(client.post(path,json=dict(req,samples=99)).status_code,422)
            read.assert_not_called()
            response=client.post(path,json=req)
            self.assertEqual(response.status_code,200,response.text[:200])
            self.assertEqual(response.json()['latest_capture']['wheel_study']['moving'],9)
            study=response.json()['last_wheel_study']
            self.assertEqual(study['status'],'partial')
            self.assertEqual(len(study['rows']),9)
            self.assertIn('early',response.json()['last_error'])
            self.assertEqual(read.call_count,1)
            self.assertEqual(read.call_args.kwargs,{'wheels':True})
            self.assertEqual(fixture.service.store.commands('location-fixture'),[])
            self.assertIn(b'wheel_left_rotation',client.get('/api/native-telemetry/export?expected_mower_id=location-fixture').content)
            read.return_value=dict(capture(start_at=record['finished_at']),capture_id='ace56a1d-c1aa-4c44-9eec-7f8c12000002')
            later=client.post('/api/native-telemetry/read',json=req).json()
            self.assertNotIn('wheel_study',later['latest_capture'])
            self.assertEqual(later['last_wheel_study'],study)
            self.assertIsNone(fixture.service.native_telemetry.view('location-fixture','different')['last_wheel_study'])
