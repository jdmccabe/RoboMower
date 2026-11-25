"""Public security reports retain raw values, Unicode, provenance and failed reads."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from .security_settings import SecurityCache,NativeSecurityBridge
from .map_locations import LocationError
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID,SERIAL,VERSION,snapshot

ROOT=Path(__file__).resolve().parents[2]
STAMP=datetime(2026,11,11,7,0,tzinfo=timezone.utc)
SCHEMA_PATH=ROOT/'firmware-research/security_schema.json'
SCHEMA=json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))


def capture(at=STAMP):
    data={
        'TheftProtection.GetAllSettings':{'StopProtectionEnabled':False,'MotionAlarmEnabled':True,'StopAlarmEnabled':False,'AlarmDuration':60},
        'TheftProtection.GetAllStatus':{'motionAlarmState':0,'geofenceAlarmState':3,'stopButtonAlarmState':0,'errorCode':0,'alarmStatus':0},
        'GeoFence.GetAllSettings':{'available':True,'enabled':False,'centerPositionSettable':True,'radius':500,'longitude':-895012345,'latitude':430123456},
        'GeoFence.GetRadius':{'radius':500},'GeoFence.GetState':{'state':0},'GeoFence.GetStatus':{'status':0},
        'Calendar.GetTime':{'time':0},'System.GetUserMowerName':{'name':'Mäher 草🌱'},'Authentication.GetBlockedTime':{'blockedTime':0}}
    rows=[]
    for spec in SCHEMA['methods']:
        row={key:spec[key] for key in ('name','key','operation','arguments_hex')}
        row.update(result=0,started_at=at.isoformat(),observed_at=at.isoformat(),elapsed_ms=0,
            values={name:{'value':data[spec['name']][name],'units':unit} for name,_,_,unit,_ in spec['outputs']})
        rows.append(row)
    return {'status':'PUBLIC_SECURITY_CAPTURED','schema_sha256':sha256(SCHEMA_PATH.read_bytes()).hexdigest(),
        'identity_verified':True,'identity':{'serial_number':SERIAL,'version':VERSION},
        'captured_at':at.isoformat(),'finished_at':(at+timedelta(seconds=5)).isoformat(),'queries':rows}


class Bridge:
    busy=False
    calls=0
    fail=False
    def configured(self,snapshot):return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail:raise ValueError('The security read failed.')
        return capture(datetime.now(timezone.utc))


class SecuritySettingsTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.cache=SecurityCache(self.root/'security')

    def view(self,record):
        self.cache.accept(snapshot(),record)
        return self.cache.view(snapshot(),now=STAMP+timedelta(seconds=8))

    def test_report_keeps_unicode_zero_clock_and_coordinate_scale(self):
        report=self.view(capture());rows={row['id']:row for row in report['rows']}
        self.assertEqual(len(rows),21)
        self.assertEqual(rows['mower_name']['display'],'Mäher 草🌱')
        self.assertEqual(rows['clock']['display'],'1970-01-01 00:00:00')
        self.assertEqual(rows['clock']['raw_value'],0)
        self.assertEqual(report['clock_timezone'],'unverified')
        self.assertEqual(rows['longitude']['display'],'-89.5012345°')
        self.assertEqual(rows['latitude']['display'],'43.0123456°')
        self.assertEqual(rows['longitude']['raw_value'],-895012345)
        self.assertEqual(rows['radius']['display'],'500 m')
        self.assertEqual(rows['radius_raw']['units'],'')
        self.assertEqual(rows['geofence_state']['display'],'Inside')
        self.assertEqual(rows['geofence_status']['display'],'Outside')
        self.assertEqual(rows['alarm_status']['display'],'Idle')
        self.assertEqual(rows['geofence_available']['display'],'Yes')
        self.assertEqual(rows['pin_after_stop']['value'],False)
        self.assertEqual(report['freshness'],'recent')
        self.assertEqual(self.cache.view(snapshot(),now=STAMP+timedelta(minutes=3))['freshness'],'stale')

    def test_empty_name_failed_getter_and_unknown_enum_remain_distinct(self):
        record=capture();record['queries'][7]['values']['name']['value']=''
        record['queries'][1].update(result=1,values=None)
        record['queries'][4]['values']['state']['value']=127
        rows={row['id']:row for row in self.view(record)['rows']}
        self.assertEqual(rows['mower_name']['display'],'Empty name')
        self.assertEqual(rows['mower_name']['availability'],'reported')
        self.assertEqual(rows['alarm_status']['display'],'Unavailable')
        self.assertIsNone(rows['alarm_status']['value'])
        self.assertEqual(rows['geofence_state']['display'],'Unknown code 127')
        self.assertEqual(rows['geofence_state']['availability'],'unknown_code')

    def test_invalid_coordinates_and_declared_ranges_are_visible(self):
        record=capture();record['queries'][2]['values']['latitude']['value']=1000000000
        record['queries'][3]['values']['radius']['value']=0
        record['queries'][0]['values']['AlarmDuration']['value']=0
        rows={row['id']:row for row in self.view(record)['rows']}
        for key in ('latitude','radius','alarm_duration'):
            self.assertEqual(rows[key]['availability'],'out_of_range')
        self.assertEqual(rows['latitude']['raw_value'],1000000000)

    def test_rejected_record_keeps_previous_capture(self):
        record=capture();self.view(record);before=self.cache.path(MID).read_bytes()
        for change in ('serial','version','schema','units','integer','string','nul','too_long','surrogate','operation','argument','time','duplicate'):
            invalid=deepcopy(record)
            if change=='serial':invalid['identity']['serial_number']+=1
            elif change=='version':invalid['identity']['version']='other'
            elif change=='schema':invalid['schema_sha256']='0'*64
            elif change=='units':invalid['queries'][3]['values']['radius']['units']='cm'
            elif change=='integer':invalid['queries'][3]['values']['radius']['value']=True
            elif change in ('string','nul','too_long','surrogate'):
                invalid['queries'][7]['values']['name']['value']={'string':4,'nul':'a\0b','too_long':'🌱'*11,'surrogate':'\ud800'}[change]
            elif change=='operation':invalid['queries'][0]['operation']=[4736,0]
            elif change=='argument':invalid['queries'][0]['arguments_hex']='00'
            elif change=='duplicate':invalid['queries'][1]=invalid['queries'][0]
            else:invalid['queries'][0]['observed_at']=(STAMP+timedelta(minutes=2)).isoformat()
            with self.assertRaises(ValueError,msg=change):self.cache.accept(snapshot(),invalid)
            self.assertEqual(self.cache.path(MID).read_bytes(),before)

    def test_cached_get_and_fixed_read_are_identity_bound_and_failure_retains_report(self):
        bridge=Bridge();service=CompanionService(Store(self.root/'observations.sqlite3'),Client,security_bridge=bridge)
        self.addCleanup(service.close);target={'expected_mower_id':MID}
        with TestClient(create_app(service)) as browser:
            self.assertEqual(browser.get('/api/native-security',params=target).json()['status'],'not_connected')
            browser.post('/api/connect',json={'key':'fixture','secret':'fixture'});service.vault.forget()
            self.assertEqual(browser.get('/api/native-security',params=target).json()['status'],'needs_read')
            self.assertEqual(bridge.calls,0)
            self.assertEqual(browser.post('/api/native-security/read',json={'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(browser.post('/api/native-security/read',json={**target,'pin':'1234'}).status_code,422)
            self.assertEqual(bridge.calls,0)
            result=browser.post('/api/native-security/read',json=target)
            self.assertEqual(result.status_code,200,result.text)
            bridge.fail=True
            self.assertEqual(browser.post('/api/native-security/read',json=target).status_code,400)
            self.assertEqual(browser.get('/api/native-security',params=target).json()['capture'],result.json()['capture'])

    def test_newer_cache_and_changed_identity_are_not_replaced_by_stale_capture(self):
        newer=capture(STAMP+timedelta(seconds=10));self.cache.accept(snapshot(),newer)
        self.cache.accept(snapshot(),capture())
        self.assertEqual(self.cache.view(snapshot(),now=STAMP+timedelta(seconds=20))['capture']['finished_at'],newer['finished_at'])
        other=snapshot();other['mower']['serial_number']=str(SERIAL+1)
        self.assertEqual(self.cache.view(other)['status'],'needs_read')

    def test_selected_mower_change_during_read_is_not_cached(self):
        bridge=Bridge();service=CompanionService(Store(self.root/'observations.sqlite3'),Client,security_bridge=bridge)
        self.addCleanup(service.close);service.connect('fixture','fixture');service.vault.forget()
        def switched(snapshot):
            service.snapshot=deepcopy(snapshot);service.snapshot['mower']['serial_number']=str(SERIAL+1)
            return capture(datetime.now(timezone.utc))
        with patch.object(bridge,'capture',side_effect=switched):
            with self.assertRaisesRegex(ValueError,'changed during the security read'):service.read_security(MID)
        self.assertFalse(service.security.path(MID).is_file())

    def test_bridge_uses_shared_lock_fixed_reader_and_no_pin_argument(self):
        lock=threading.Lock();location=type('Location',(),{'lock':lock})()
        bridge=NativeSecurityBridge(location,root=self.root)
        self.assertIs(bridge.lock,lock)
        self.assertEqual(bridge.script,self.root/'firmware-research/capture_security.py')
        with patch.object(bridge,'configuration',return_value=(SERIAL,'00:11:22:33:44:55')):
            lock.acquire()
            try:
                with patch('app.server.public_reports.subprocess.run') as run:
                    with self.assertRaisesRegex(LocationError,'already running'):bridge.capture(snapshot())
                    run.assert_not_called()
            finally:lock.release()
            path=bridge.capture_root/'fixture.json';path.parent.mkdir(parents=True);path.write_text(json.dumps(capture()))
            completed=type('Process',(),{'returncode':0,'stdout':json.dumps({'status':'PUBLIC_SECURITY_CAPTURED','output':str(path)})})()
            with patch('app.server.public_reports.subprocess.run',return_value=completed) as run:
                self.assertEqual(bridge.capture(snapshot())['status'],'PUBLIC_SECURITY_CAPTURED')
                self.assertEqual(run.call_args.args[0],[str(bridge.python),str(bridge.script),'--execute','--address','00:11:22:33:44:55','--serial',str(SERIAL)])
            self.assertFalse(lock.locked())
