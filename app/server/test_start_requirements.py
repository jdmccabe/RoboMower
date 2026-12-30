"""Fixed public start-state reads and their cached, device-bound app reports."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from .main import create_app
from .map_locations import LocationError,NativeLocationBridge,VERSION
from .service import CompanionService
from .start_requirements import NativeStartBridge,StartRequirements
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID, SERIAL, snapshot


ROOT=Path(__file__).resolve().parents[2]
STAMP=datetime(2026,11,10,18,0,tzinfo=timezone.utc)


def capture(at=STAMP):
    raw=(ROOT/'firmware-research/start_requirements_schema.json').read_bytes()
    methods=json.loads(raw)['methods']
    rows=[]
    for method in methods:
        values={name:{'value':False if kind=='bool' else 0,'units':units}
                for name,kind,width,units,enums in method['outputs']}
        rows.append({'name':method['name'],'operation':method['operation'],'result':0,
                     'values':values,'observed_at':at.isoformat()})
    record={'status':'PUBLIC_START_REQUIREMENTS_CAPTURED','identity_verified':True,
            'identity':{'serial_number':SERIAL,'version':VERSION},'schema_sha256':sha256(raw).hexdigest(),
            'captured_at':at.isoformat(),'finished_at':(at+timedelta(seconds=2)).isoformat(),'queries':rows}
    set_value(record,'MowerApp.GetState','mowerState',2)
    set_value(record,'StopButton.IsActivated','isActivated',True)
    set_value(record,'StopButton.IsDeactivationBlocked','isDeactivationBlocked',True)
    set_value(record,'SafetySupervisor.GetWheelTwoSeparateActionsStatus','active',True)
    set_value(record,'SafetySupervisor.GetBladeTwoSeparateActionsStatus','active',True)
    set_value(record,'SafetySupervisor.GetBladeGateStatus','lifted',True)
    set_value(record,'SafetySupervisor.GetBladeGateStatus','needWarningSound',True)
    set_value(record,'Battery.GetBatteryLevel','batteryLevel',70)
    return record


def set_value(record,name,field,value):
    row=next(row for row in record['queries'] if row['name']==name)
    row['values'][field]['value']=value


class Bridge:
    busy=False
    def __init__(self):
        self.calls=0
        self.fail=False
    def configured(self,snapshot):
        return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail:
            raise ValueError('The nearby read failed.')
        return capture(datetime.now(timezone.utc))


class StartRequirementsTests(unittest.TestCase):
    def setUp(self):
        root=ROOT/'app/private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temporary=TemporaryDirectory(dir=root)
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.cache=StartRequirements(self.root/'start-requirements')

    def test_reports_latches_and_motor_reasons_without_claiming_a_raw_stop_read(self):
        self.cache.accept(snapshot(),capture())
        report=self.cache.view(snapshot(),now=STAMP+timedelta(seconds=5))
        self.assertEqual(report['freshness'],'recent')
        readings={row['id']:row for row in report['rows']}
        self.assertEqual(readings['application_state']['display'],'Stopped')
        self.assertEqual(readings['software_stop']['display'],'Active')
        self.assertEqual(readings['wheel_latch']['display'],'Active')
        self.assertEqual(readings['physical_stop']['availability'],'restricted')
        self.assertIsNone(readings['physical_stop']['value'])
        self.assertIsNone(readings['internal_state']['value'])
        blade=next(group for group in report['reason_groups'] if group['id']=='blade')
        self.assertFalse(blade['allowed'])
        self.assertEqual({reason['id'] for reason in blade['active']},{'lifted','needWarningSound'})
        self.assertIs(readings['lift']['value'],True)
        self.assertNotIn('payload_hex',json.dumps(report))
        self.assertNotIn('serial_number',json.dumps(report))
        self.assertGreater(report['fresh_for_ms'],0)
        self.assertEqual(self.cache.view(snapshot(),now=STAMP+timedelta(minutes=2))['freshness'],'stale')
        self.assertEqual(self.cache.view(snapshot(),now=STAMP-timedelta(seconds=10))['freshness'],'clock_mismatch')

    def test_failed_getter_stays_unknown_and_invalid_capture_retains_previous(self):
        record=capture()
        row=next(row for row in record['queries'] if row['name']=='SafetySupervisor.GetBladeGateStatus')
        row.update(result=1,values=None)
        self.cache.accept(snapshot(),record)
        report=self.cache.view(snapshot(),now=STAMP)
        blade=next(group for group in report['reason_groups'] if group['id']=='blade')
        self.assertFalse(blade['known'])
        self.assertEqual(blade['active'],[])
        self.assertIsNone(next(row for row in report['rows'] if row['id']=='lift')['value'])
        before=self.cache.path(MID).read_bytes()
        for change in ('identity','version','schema','type','operation','time'):
            changed=deepcopy(capture())
            if change=='identity':changed['identity']['serial_number']+=1
            elif change=='version':changed['identity']['version']='unverified'
            elif change=='schema':changed['schema_sha256']='0'*64
            elif change=='type':set_value(changed,'StopButton.IsActivated','isActivated',1)
            elif change=='operation':changed['queries'][0]['operation']=[4586,4]
            else:changed['queries'][0]['observed_at']=(STAMP+timedelta(minutes=4)).isoformat()
            with self.assertRaises(ValueError,msg=change):
                self.cache.accept(snapshot(),changed)
            self.assertEqual(self.cache.path(MID).read_bytes(),before)
        wrong=snapshot()
        wrong['mower']['serial_number']+=1
        self.assertEqual(self.cache.view(wrong)['status'],'needs_read')

    def test_http_cached_reads_are_passive_and_explicit_read_is_fixed(self):
        bridge=Bridge()
        service=CompanionService(Store(self.root/'observations.sqlite3'),Client,start_bridge=bridge,
                                 map_fetcher=lambda *_:self.fail('The status read downloaded a map.'))
        self.addCleanup(service.close)
        query={'expected_mower_id':MID}
        with TestClient(create_app(service)) as browser:
            self.assertEqual(browser.get('/api/start-requirements',params=query).json()['status'],'not_connected')
            browser.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            service.vault.forget()
            self.assertEqual(browser.get('/api/start-requirements',params=query).json()['status'],'needs_read')
            self.assertEqual(browser.get('/api/stop-history',params=query).json(),
                             dict(mower_id=MID,received_at=None,attempts=[]))
            self.assertEqual(browser.get('/api/stop-history',params=dict(expected_mower_id='other')).status_code,400)
            self.assertEqual(bridge.calls,0)
            endpoint='/api/start-requirements/read'
            self.assertEqual(browser.post(endpoint,json={'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(browser.post(endpoint,json={**query,'pin':'1234'}).status_code,422)
            self.assertEqual(browser.post(endpoint,json=query,headers={'Origin':'https://other.invalid'}).status_code,403)
            self.assertEqual(bridge.calls,0)
            reply=browser.post(endpoint,json=query)
            self.assertEqual(reply.status_code,200,reply.text)
            self.assertEqual(bridge.calls,1)
            stored=reply.json()['capture']
            self.assertEqual(browser.get('/api/start-requirements',params=query).json()['capture'],stored)
            self.assertEqual(bridge.calls,1)
            self.assertEqual(browser.get('/api/start-requirements',params=query).headers['cache-control'],'no-store')
            bridge.fail=True
            self.assertEqual(browser.post(endpoint,json=query).status_code,400)
            self.assertEqual(browser.get('/api/start-requirements',params=query).json()['capture'],stored)
            browser.post('/api/demo')
            self.assertEqual(browser.get('/api/start-requirements',params=query).json()['status'],'not_connected')

    def test_saved_report_detects_tampering_and_bridge_uses_the_nearby_lock(self):
        self.cache.accept(snapshot(),capture())
        path=self.cache.path(MID)
        document=json.loads(path.read_text(encoding='utf-8'))
        set_value(document['capture'],'StopButton.IsActivated','isActivated',False)
        path.write_text(json.dumps(document),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'checksum'):
            self.cache.view(snapshot())
        base=NativeLocationBridge(self.root)
        bridge=NativeStartBridge(base,self.root)
        self.assertIs(bridge.lock,base.lock)
