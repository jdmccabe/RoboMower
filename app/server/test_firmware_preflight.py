"""A complete fixed-image compatibility report remains distinct from install permission."""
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
from .firmware_preflight import FirmwarePreflightCache,NativeFirmwarePreflightBridge
from .map_locations import LocationError
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID,SERIAL,VERSION,snapshot

ROOT=Path(__file__).resolve().parents[2]
STAMP=datetime(2026,11,11,8,0,tzinfo=timezone.utc)
SCHEMA_PATH=ROOT/'firmware-research/firmware_preflight_schema.json'
SCHEMA=json.loads(SCHEMA_PATH.read_bytes())


def capture(at=STAMP,image='baseline',battery=25):
    def state(stamp):
        rows=[]
        for spec in SCHEMA['methods']:
            gate=spec['gate'];value=battery if gate['id']=='battery' else gate['equals'];field,_,_,unit,_=spec['outputs'][0]
            row={key:spec[key] for key in ('name','key','operation','arguments_hex')}
            row.update(result=0,started_at=stamp.isoformat(),observed_at=stamp.isoformat(),elapsed_ms=0,values={field:{'value':value,'units':unit}})
            rows.append(row)
        return {'captured_at':stamp.isoformat(),'finished_at':stamp.isoformat(),'queries':rows}
    blocks=[];alive=[]
    if battery>=25:
        for index,row in enumerate(SCHEMA['images'][image]['blocks']):
            stamp=(at+timedelta(seconds=2+index*.01)).isoformat()
            if index%16==0:alive.append({'before_block':index,'started_at':stamp,'observed_at':stamp,'result':0})
            blocks.append({**row,'started_at':stamp,'observed_at':stamp})
    return {'status':'FIRMWARE_PREFLIGHT_CAPTURED','schema_sha256':sha256(SCHEMA_PATH.read_bytes()).hexdigest(),
        'reader_sha256':sha256((ROOT/'firmware-research/capture_firmware_preflight.py').read_bytes()).hexdigest(),
        'identity_verified':True,'identity':{'serial_number':SERIAL,'version':VERSION},'identity_observed_at':at.isoformat(),
        'local_packages_verified':True,'packages':SCHEMA['packages'],'before':state(at+timedelta(seconds=1)),
        'blocks':blocks,'keep_alive':alive,'after':state(at+timedelta(seconds=5)) if blocks else None,
        'identity_after':{'serial_number':SERIAL,'version':VERSION,'observed_at':(at+timedelta(seconds=4)).isoformat()} if blocks else None,
        'captured_at':at.isoformat(),'finished_at':(at+timedelta(seconds=6)).isoformat()}


class Bridge:
    busy=False
    calls=0
    fail=False
    def configured(self,snapshot):return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail:raise ValueError('The preflight read failed.')
        return capture(datetime.now(timezone.utc))


class FirmwarePreflightTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.cache=FirmwarePreflightCache(self.root/'firmware-preflight')

    def report(self,record,now=None):
        self.cache.accept(snapshot(),record)
        return self.cache.view(snapshot(),now=now or STAMP+timedelta(seconds=8))

    def test_complete_image_and_25_percent_checks_are_compatibility_not_install_permission(self):
        report=self.report(capture())
        self.assertEqual(report['compatibility'],'matched')
        self.assertEqual(report['image']['matched'],'baseline')
        self.assertEqual(report['image']['blocks_checked'],128)
        self.assertTrue(all(row['passed'] for row in report['gates']))
        self.assertEqual(report['minimum_battery_percent'],25)
        self.assertEqual(len(report['packages']),2)
        self.assertIs(report['installation_available'],False)
        self.assertEqual(report['freshness'],'recent')
        self.assertEqual(self.cache.view(snapshot(),now=STAMP+timedelta(minutes=3))['freshness'],'stale')

    def test_low_battery_skips_fingerprints_and_does_not_claim_an_image(self):
        report=self.report(capture(battery=24))
        self.assertEqual(report['compatibility'],'blocked')
        self.assertEqual(report['image']['status'],'not_checked')
        self.assertIsNone(report['image']['sha256'])
        battery=next(row for row in report['gates'] if row['id']=='battery')
        self.assertFalse(battery['passed']);self.assertEqual(battery['value'],24)

    def test_known_diagnostic_unknown_image_and_changed_state_stay_distinct(self):
        self.assertEqual(self.report(capture(image='diagnostic'))['image']['matched'],'diagnostic')
        unknown=capture(STAMP+timedelta(seconds=10));unknown['blocks'][5]['sha256']='0'*64
        report=self.report(unknown)
        self.assertEqual(report['compatibility'],'image_unrecognized');self.assertIsNone(report['image']['sha256'])
        changed=capture(STAMP+timedelta(seconds=20));row=changed['after']['queries'][1];row['values']['mowerState']['value']=5
        report=self.report(changed)
        self.assertEqual(report['compatibility'],'state_changed')
        gate=next(row for row in report['gates'] if row['id']=='state')
        self.assertEqual((gate['before_value'],gate['value']),(2,5));self.assertFalse(gate['passed'])

    def test_invalid_or_incomplete_proofs_do_not_replace_the_last_valid_report(self):
        record=capture();self.report(record);before=self.cache.path(MID).read_bytes()
        for change in ('identity','schema','reader','local_pair','signature','missing_block','duplicate_block','block_time','keep_alive','after_identity','width','failed_getter_values','status_order'):
            invalid=deepcopy(record)
            if change=='identity':invalid['identity']['serial_number']+=1
            elif change=='schema':invalid['schema_sha256']='0'*64
            elif change=='reader':invalid['reader_sha256']='0'*64
            elif change=='local_pair':invalid['local_packages_verified']=False
            elif change=='signature':invalid['packages']['restore']['files']['cxu-dd753bdd36455597.sig']['sha256']='0'*64
            elif change=='missing_block':invalid['blocks'].pop()
            elif change=='duplicate_block':invalid['blocks'][1]['offset']=0
            elif change=='block_time':invalid['blocks'][1]['observed_at']=(STAMP+timedelta(minutes=3)).isoformat()
            elif change=='keep_alive':invalid['keep_alive'].pop()
            elif change=='after_identity':invalid['identity_after']['serial_number']+=1
            elif change=='width':invalid['before']['queries'][1]['values']['mowerState']['value']=256
            elif change=='failed_getter_values':invalid['before']['queries'][0]['result']=1
            else:invalid['before']['queries'].reverse()
            with self.assertRaises(ValueError,msg=change):self.cache.accept(snapshot(),invalid)
            self.assertEqual(self.cache.path(MID).read_bytes(),before)

    def test_cache_get_is_passive_and_explicit_read_rejects_pin_or_arbitrary_mode(self):
        bridge=Bridge();service=CompanionService(Store(self.root/'observations.sqlite3'),Client,firmware_preflight_bridge=bridge)
        self.addCleanup(service.close);target={'expected_mower_id':MID}
        with TestClient(create_app(service)) as browser:
            self.assertEqual(browser.get('/api/firmware-preflight',params=target).json()['status'],'not_connected')
            browser.post('/api/connect',json={'key':'fixture','secret':'fixture'});service.vault.forget()
            self.assertEqual(browser.get('/api/firmware-preflight',params=target).json()['status'],'needs_read')
            for extra in ({'pin':'1234'},{'mode':'restore'},{'operation':[4842,1]}):
                self.assertEqual(browser.post('/api/firmware-preflight/read',json={**target,**extra}).status_code,422)
            self.assertEqual(bridge.calls,0)
            result=browser.post('/api/firmware-preflight/read',json=target)
            self.assertEqual(result.status_code,200,result.text)
            bridge.fail=True
            self.assertEqual(browser.post('/api/firmware-preflight/read',json=target).status_code,400)
            self.assertEqual(browser.get('/api/firmware-preflight',params=target).json()['capture'],result.json()['capture'])

    def test_identity_change_during_read_is_not_saved(self):
        bridge=Bridge();service=CompanionService(Store(self.root/'observations.sqlite3'),Client,firmware_preflight_bridge=bridge)
        self.addCleanup(service.close);service.connect('fixture','fixture');service.vault.forget()
        def switched(snapshot):
            service.snapshot=deepcopy(snapshot);service.snapshot['mower']['serial_number']=str(SERIAL+1)
            return capture(datetime.now(timezone.utc))
        with patch.object(bridge,'capture',side_effect=switched):
            with self.assertRaisesRegex(ValueError,'changed during the firmware checks'):service.read_firmware_preflight(MID)
        self.assertFalse(service.firmware_preflight.path(MID).is_file())

    def test_bridge_is_fixed_and_shared_lock_timeout_does_not_change_legacy_readers(self):
        lock=threading.Lock();location=type('Location',(),{'lock':lock})()
        bridge=NativeFirmwarePreflightBridge(location,root=self.root)
        from .security_settings import NativeSecurityBridge
        self.assertEqual(NativeSecurityBridge(location,root=self.root).timeout_seconds,70)
        self.assertEqual(bridge.timeout_seconds,120);self.assertIs(bridge.lock,lock)
        with patch.object(bridge,'configuration',return_value=(SERIAL,'00:11:22:33:44:55')):
            lock.acquire()
            try:
                with patch('app.server.public_reports.subprocess.run') as run:
                    with self.assertRaisesRegex(LocationError,'already running'):bridge.capture(snapshot())
                    run.assert_not_called()
            finally:lock.release()
            path=bridge.capture_root/'fixture.json';path.parent.mkdir(parents=True);path.write_text(json.dumps(capture()))
            done=type('Process',(),{'returncode':0,'stdout':json.dumps({'status':'FIRMWARE_PREFLIGHT_CAPTURED','output':str(path)})})()
            with patch('app.server.public_reports.subprocess.run',return_value=done) as run:
                self.assertEqual(bridge.capture(snapshot())['status'],'FIRMWARE_PREFLIGHT_CAPTURED')
                self.assertEqual(run.call_args.kwargs['timeout'],120)
                self.assertEqual(run.call_args.args[0],[str(bridge.python),str(bridge.script),'--execute','--address','00:11:22:33:44:55','--serial',str(SERIAL)])
        self.assertFalse(lock.locked())
