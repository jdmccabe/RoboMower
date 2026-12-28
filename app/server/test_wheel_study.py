from datetime import timedelta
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
            self.assertIn('early',response.json()['last_error'])
            self.assertEqual(read.call_count,1)
            self.assertEqual(read.call_args.kwargs,{'wheels':True})
            self.assertEqual(fixture.service.store.commands('location-fixture'),[])
            self.assertIn(b'wheel_left_rotation',client.get('/api/native-telemetry/export?expected_mower_id=location-fixture').content)
