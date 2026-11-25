"""Health readings keep charge, condition, units and missing values distinct."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient
from .health import HealthCache
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID,SERIAL,VERSION,snapshot

ROOT=Path(__file__).resolve().parents[2]
STAMP=datetime(2026,11,10,20,0,tzinfo=timezone.utc)
SCHEMA_PATH=ROOT/'firmware-research/health_schema.json'
SCHEMA=json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))


def capture(at=STAMP):
    status={'level':45,'health':97,'voltage':19000,'current':-900,'temperature':-5,'isCharging':False,'batteryLife':92}
    singles={'batteryNbrChargingCycles':128,'isReady':True,'temperature':102,'ready':True,'isOk':True}
    rows=[]
    for spec in SCHEMA['methods']:
        values=status if spec['name']=='Battery.GetBatteryStatus' else singles
        rows.append({key:spec[key] for key in ('name','key','operation','arguments_hex')})
        rows[-1].update(result=0,started_at=at.isoformat(),observed_at=at.isoformat(),elapsed_ms=0,
            values={name:{'value':values[name],'units':unit} for name,_,_,unit,_ in spec['outputs']})
    return {'status':'PUBLIC_HEALTH_CAPTURED','schema_sha256':sha256(SCHEMA_PATH.read_bytes()).hexdigest(),
        'identity_verified':True,'identity':{'serial_number':SERIAL,'version':VERSION},
        'captured_at':at.isoformat(),'finished_at':(at+timedelta(seconds=5)).isoformat(),'queries':rows}


class Bridge:
    busy=False
    calls=0
    fail=False
    def configured(self,snapshot):return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail:raise ValueError('The health read failed.')
        return capture(datetime.now(timezone.utc))


class HealthTests(unittest.TestCase):
    def setUp(self):
        directory=ROOT/'app/private/test-workspaces'
        temp=TemporaryDirectory(dir=directory)
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.cache=HealthCache(self.root/'health')

    def test_signed_values_charge_and_condition_have_distinct_labels(self):
        self.cache.accept(snapshot(),capture())
        report=self.cache.view(snapshot(),now=STAMP+timedelta(seconds=8))
        rows={row['id']:row for row in report['rows']}
        self.assertEqual(rows['charge']['display'],'45 %')
        self.assertEqual(rows['health']['display'],'97 %')
        self.assertEqual(rows['current']['display'],'-900 mA')
        self.assertEqual(rows['battery_temperature']['display'],'-5 °C')
        self.assertEqual(rows['system_temperature']['display'],'10.2 °C')
        self.assertEqual(rows['system_temperature']['raw_value'],102)
        self.assertEqual(rows['orientation_sensor']['display'],'Reports OK')
        self.assertEqual(report['freshness'],'recent')
        self.assertEqual(self.cache.view(snapshot(),now=STAMP+timedelta(minutes=3))['freshness'],'stale')

    def test_partial_invalid_percentage_and_failed_capture_do_not_invent_health(self):
        record=capture()
        record['queries'][0]['values']['health']['value']=255
        record['queries'][-1].update(result=1,values=None)
        self.cache.accept(snapshot(),record)
        rows={row['id']:row for row in self.cache.view(snapshot(),now=STAMP)['rows']}
        self.assertEqual(rows['health']['availability'],'out_of_range')
        self.assertIsNone(rows['orientation_sensor']['value'])
        self.assertEqual(rows['orientation_sensor']['display'],'Unavailable')
        before=self.cache.path(MID).read_bytes()
        for change in ('serial','version','schema','units','signed','operation','argument','time'):
            invalid=deepcopy(record)
            if change=='serial':invalid['identity']['serial_number']+=1
            elif change=='version':invalid['identity']['version']='other'
            elif change=='schema':invalid['schema_sha256']='0'*64
            elif change=='units':invalid['queries'][0]['values']['current']['units']='A'
            elif change=='signed':invalid['queries'][0]['values']['current']['value']=65535
            elif change=='operation':invalid['queries'][0]['operation']=[4586,4]
            elif change=='argument':invalid['queries'][0]['arguments_hex']='00'
            else:invalid['queries'][0]['observed_at']=(STAMP+timedelta(minutes=2)).isoformat()
            with self.assertRaises(ValueError,msg=change):self.cache.accept(snapshot(),invalid)
            self.assertEqual(self.cache.path(MID).read_bytes(),before)

    def test_cached_get_is_passive_fixed_read_is_mower_bound_and_failure_keeps_report(self):
        bridge=Bridge()
        service=CompanionService(Store(self.root/'observations.sqlite3'),Client,health_bridge=bridge)
        self.addCleanup(service.close)
        target={'expected_mower_id':MID}
        with TestClient(create_app(service)) as browser:
            self.assertEqual(browser.get('/api/native-health',params=target).json()['status'],'not_connected')
            browser.post('/api/connect',json={'key':'fixture','secret':'fixture'})
            service.vault.forget()
            self.assertEqual(browser.get('/api/native-health',params=target).json()['status'],'needs_read')
            self.assertEqual(bridge.calls,0)
            self.assertEqual(browser.post('/api/native-health/read',json={'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(browser.post('/api/native-health/read',json={**target,'pin':'1234'}).status_code,422)
            self.assertEqual(bridge.calls,0)
            result=browser.post('/api/native-health/read',json=target)
            self.assertEqual(result.status_code,200,result.text)
            bridge.fail=True
            self.assertEqual(browser.post('/api/native-health/read',json=target).status_code,400)
            self.assertEqual(browser.get('/api/native-health',params=target).json()['capture'],result.json()['capture'])
