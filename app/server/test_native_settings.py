"""Native settings keep enum zero, availability and source clocks distinct."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from .native_settings import NativeSettingsCache,NativeSettingsBridge
from .map_locations import LocationError
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID,SERIAL,VERSION,snapshot

ROOT=Path(__file__).resolve().parents[2]
STAMP=datetime(2026,11,10,20,0,tzinfo=timezone.utc)
SCHEMA_PATH=ROOT/'firmware-research/native_settings_schema.json'
SCHEMA=json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))


def capture(at=STAMP):
    values={
        'Headlights.GetAllSettings':{'available':True,'errorIndicationEnabled':True,'scheme':0},
        'Autotimer.GetAllSettings':{'available':False,'enabled':True,'sensitivity':2},
        'SpotCutting.GetAllSettings':{'available':True,'enabled':False,'sensitivity':2},
        'ChargingStation.GetEcoModeEnabled':{'ecoModeEnabled':True},
        'ChargingStation.GetMowerHouseInstalled':{'mowerHouseInstalled':False},
    }
    rows=[]
    for spec in SCHEMA['methods']:
        row={key:spec[key] for key in ('name','key','operation','arguments_hex')}
        row.update(result=0,started_at=at.isoformat(),observed_at=at.isoformat(),elapsed_ms=0,
            values={name:{'value':values[spec['name']][name],'units':unit} for name,_,_,unit,_ in spec['outputs']})
        rows.append(row)
    return {'status':'PUBLIC_NATIVE_SETTINGS_CAPTURED','schema_sha256':sha256(SCHEMA_PATH.read_bytes()).hexdigest(),
        'identity_verified':True,'identity':{'serial_number':SERIAL,'version':VERSION},
        'captured_at':at.isoformat(),'finished_at':(at+timedelta(seconds=5)).isoformat(),'queries':rows}


class Bridge:
    busy=False
    calls=0
    fail=False
    def configured(self,snapshot):return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail:raise ValueError('The settings read failed.')
        return capture(datetime.now(timezone.utc))


class NativeSettingsTests(unittest.TestCase):
    def setUp(self):
        directory=ROOT/'app/private/test-workspaces'
        temp=TemporaryDirectory(dir=directory);self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.cache=NativeSettingsCache(self.root/'native-settings')

    def test_zero_lighting_enum_and_unavailable_stored_values_are_not_coerced(self):
        self.cache.accept(snapshot(),capture())
        report=self.cache.view(snapshot(),now=STAMP+timedelta(seconds=8))
        groups={row['id']:row for row in report['groups']}
        lighting=groups['headlights']['settings'][0]
        self.assertEqual(lighting['value'],0)
        self.assertIs(type(lighting['value']),int)
        self.assertEqual(lighting['display'],'Always ON')
        self.assertEqual(lighting['choices'][0],{'value':0,'label':'Always ON'})
        self.assertFalse(groups['automatic_timer']['available'])
        self.assertTrue(groups['automatic_timer']['settings'][0]['value'])
        self.assertEqual(report['freshness'],'recent')
        self.assertEqual(self.cache.view(snapshot(),now=STAMP+timedelta(minutes=3))['freshness'],'stale')

    def test_unknown_enum_failed_getter_and_invalid_capture_preserve_evidence(self):
        record=capture();record['queries'][0]['values']['scheme']['value']=77
        record['queries'][2].update(result=1,values=None)
        self.cache.accept(snapshot(),record)
        groups={row['id']:row for row in self.cache.view(snapshot(),now=STAMP)['groups']}
        self.assertEqual(groups['headlights']['settings'][0]['display'],'Unknown code 77')
        self.assertIsNone(groups['spot_cutting']['available'])
        self.assertIsNone(groups['spot_cutting']['settings'][0]['value'])
        before=self.cache.path(MID).read_bytes()
        for change in ('serial','version','schema','operation','argument','boolean','enum','time'):
            invalid=deepcopy(record)
            if change=='serial':invalid['identity']['serial_number']+=1
            elif change=='version':invalid['identity']['version']='other'
            elif change=='schema':invalid['schema_sha256']='0'*64
            elif change=='operation':invalid['queries'][0]['operation']=[4722,1]
            elif change=='argument':invalid['queries'][0]['arguments_hex']='00'
            elif change=='boolean':invalid['queries'][0]['values']['available']['value']=1
            elif change=='enum':invalid['queries'][0]['values']['scheme']['value']=False
            else:invalid['queries'][0]['observed_at']=(STAMP+timedelta(minutes=2)).isoformat()
            with self.assertRaises(ValueError,msg=change):self.cache.accept(snapshot(),invalid)
            self.assertEqual(self.cache.path(MID).read_bytes(),before)

    def test_passive_cache_fixed_read_and_failure_do_not_send_setting_changes(self):
        bridge=Bridge();service=CompanionService(Store(self.root/'observations.sqlite3'),Client,settings_bridge=bridge)
        self.addCleanup(service.close);target={'expected_mower_id':MID}
        with TestClient(create_app(service)) as browser:
            self.assertEqual(browser.get('/api/native-settings',params=target).json()['status'],'not_connected')
            browser.post('/api/connect',json={'key':'fixture','secret':'fixture'});service.vault.forget()
            self.assertEqual(browser.get('/api/native-settings',params=target).json()['status'],'needs_read')
            self.assertEqual(bridge.calls,0)
            self.assertEqual(browser.post('/api/native-settings/read',json={'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(browser.post('/api/native-settings/read',json={**target,'pin':'1234'}).status_code,422)
            result=browser.post('/api/native-settings/read',json=target)
            self.assertEqual(result.status_code,200,result.text)
            bridge.fail=True
            self.assertEqual(browser.post('/api/native-settings/read',json=target).status_code,400)
            self.assertEqual(browser.get('/api/native-settings',params=target).json()['capture'],result.json()['capture'])

    def test_real_bridge_reuses_lock_and_accepts_only_the_fixed_capture_path(self):
        shared=SimpleNamespace(lock=threading.Lock())
        bridge=NativeSettingsBridge(shared,root=self.root)
        self.assertIs(bridge.lock,shared.lock)
        bridge.configuration=lambda unused:(SERIAL,'00:11:22:33:44:55')
        bridge.capture_root.mkdir(parents=True)
        path=bridge.capture_root/'fixture.json';path.write_text(json.dumps(capture()),encoding='utf-8')
        response=SimpleNamespace(returncode=0,stdout=json.dumps({'status':'PUBLIC_NATIVE_SETTINGS_CAPTURED','output':str(path)}))
        with patch('app.server.public_reports.subprocess.run',return_value=response) as run:
            self.assertEqual(bridge.capture(snapshot()),capture())
            self.assertEqual(run.call_args.args[0],[str(bridge.python),str(bridge.script),'--execute',
                '--address','00:11:22:33:44:55','--serial',str(SERIAL)])
            self.assertNotIn('input',run.call_args.kwargs)
            shared.lock.acquire()
            try:
                with self.assertRaises(LocationError):bridge.capture(snapshot())
                self.assertEqual(run.call_count,1)
            finally:shared.lock.release()
            outside=self.root/'outside.json';outside.write_bytes(path.read_bytes())
            response.stdout=json.dumps({'status':'PUBLIC_NATIVE_SETTINGS_CAPTURED','output':str(outside)})
            with self.assertRaises(LocationError):bridge.capture(snapshot())
            self.assertFalse(shared.lock.locked())
