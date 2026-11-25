"""Connection snapshots keep public radio reports separate from PC/cloud status."""
from pathlib import Path
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID,SERIAL,VERSION,snapshot
from .native_connectivity import ConnectivityCache,contract,SCHEMA_SHA256

ROOT=Path(__file__).resolve().parents[2]
STAMP=datetime(2026,11,13,1,0,tzinfo=timezone.utc)


def capture(at=STAMP):
    defaults={'available':True,'enabled':True,'numberOfSavedAccessPoints':2,'maxSavedAccessPoints':8,'connected':True,
        'rssi':-73,'owner':0,'connectToIotGw':True,'status':1,'strength':0,'connects':7,'disconnects':6,
        'disconnectsByUser':2,'upTime':3600,'downTime':120}
    queries=[]
    for spec in contract().values():
        queries.append({key:spec[key] for key in ('name','key','operation','arguments_hex')})
        queries[-1].update(result=0,started_at=at.isoformat(),observed_at=at.isoformat(),elapsed_ms=0,
            values={name:{'value':defaults[name],'units':unit} for name,_,_,unit,_ in spec['outputs']})
    return {'status':'PUBLIC_CONNECTIVITY_CAPTURED','schema_sha256':SCHEMA_SHA256,'captured_at':at.isoformat(),
        'finished_at':(at+timedelta(seconds=5)).isoformat(),'identity_verified':True,
        'identity':{'serial_number':SERIAL,'version':VERSION},'queries':queries}


class Bridge:
    busy=False
    calls=0
    fail=False
    def configured(self,snapshot):return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail:raise ValueError('The connection read failed.')
        return capture(datetime.now(timezone.utc))


class ConnectivityRouteTests(unittest.TestCase):
    def test_saved_connection_report_is_passive_and_available_without_hardware_contact(self):
        with TemporaryDirectory(dir=ROOT/'app/private/test-workspaces') as temp:
            service=CompanionService(Store(Path(temp)/'observations.sqlite3'),Client)
            self.addCleanup(service.close)
            with TestClient(create_app(service)) as browser:
                response=browser.get('/api/native-connectivity',params={'expected_mower_id':MID})
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.json(),{'status':'not_connected'})

    def test_saved_get_does_not_read_hardware_and_failed_or_changed_read_keeps_old_report(self):
        with TemporaryDirectory(dir=ROOT/'app/private/test-workspaces') as temp:
            bridge=Bridge();service=CompanionService(Store(Path(temp)/'observations.sqlite3'),Client,connectivity_bridge=bridge)
            self.addCleanup(service.close);target={'expected_mower_id':MID}
            with TestClient(create_app(service)) as browser:
                browser.post('/api/connect',json={'key':'fixture','secret':'fixture'});service.vault.forget()
                self.assertEqual(browser.get('/api/native-connectivity',params=target).json()['status'],'needs_read')
                self.assertEqual(bridge.calls,0)
                self.assertEqual(browser.post('/api/native-connectivity/read',json={'expected_mower_id':'other'}).status_code,400)
                self.assertEqual(browser.post('/api/native-connectivity/read',json={**target,'scan':True}).status_code,422)
                self.assertEqual(bridge.calls,0)
                first=browser.post('/api/native-connectivity/read',json=target);self.assertEqual(first.status_code,200,first.text)
                before=service.connectivity.path(MID).read_bytes();bridge.fail=True
                self.assertEqual(browser.post('/api/native-connectivity/read',json=target).status_code,400)
                self.assertEqual(browser.get('/api/native-connectivity',params=target).json()['capture'],first.json()['capture'])
                def replaced(saved):
                    record=capture(datetime.now(timezone.utc));service.snapshot=deepcopy(service.snapshot)
                    service.snapshot['mower']['serial_number']=str(SERIAL+1);return record
                bridge.capture=replaced
                self.assertEqual(browser.post('/api/native-connectivity/read',json=target).status_code,400)
                self.assertEqual(service.connectivity.path(MID).read_bytes(),before)

    def test_native_bridge_uses_firmware_job_gate_before_opening_bluetooth(self):
        from .map_locations import LocationError
        with TemporaryDirectory(dir=ROOT/'app/private/test-workspaces') as temp:
            service=CompanionService(Store(Path(temp)/'observations.sqlite3'),Client);self.addCleanup(service.close)
            bridge=service.connectivity_bridge
            self.assertIs(bridge.lock,service.location_bridge.lock)
            with (patch.object(service.firmware_jobs,'busy',return_value=True),patch.object(bridge,'configuration',return_value=(SERIAL,'AA:BB:CC:DD:EE:FF')),
                    patch('app.server.public_reports.subprocess.run',side_effect=AssertionError('Hardware process launched'))):
                with self.assertRaises(LocationError):bridge.capture(snapshot())


class ConnectivityCacheTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.cache=ConnectivityCache(Path(temp.name)/'connections')

    def rows(self,record):
        self.cache.accept(snapshot(),record)
        report=self.cache.view(snapshot(),now=STAMP+timedelta(seconds=8))
        return report,{row['id']:row for row in report['rows']}

    def test_signed_signal_roles_totals_and_unread_ip_are_distinct(self):
        report,rows=self.rows(capture())
        self.assertEqual(len(rows),17);self.assertEqual(rows['wifi_rssi']['display'],'-73 dBm')
        self.assertEqual(rows['wifi_owner']['display'],'Operator');self.assertEqual(rows['amc_status']['display'],'Connected')
        self.assertEqual(rows['cellular_signal']['display'],'0 %');self.assertEqual(rows['amc_up']['display'],'3600 s')
        self.assertEqual(report['ip_address']['status'],'not_read');self.assertEqual(report['freshness'],'recent')
        self.assertEqual(self.cache.view(snapshot(),now=STAMP+timedelta(minutes=3))['freshness'],'stale')
        self.assertEqual(self.cache.view(snapshot(),now=STAMP-timedelta(minutes=1))['freshness'],'clock_mismatch')

    def test_disconnected_signal_unknown_codes_and_failed_fields_are_not_invented(self):
        record=capture()
        def values(method):return next(row['values'] for row in record['queries'] if row['name']==method)
        values('Wifi.IsConnected')['connected']['value']=False
        values('Wifi.GetOwner')['owner']['value']=255
        values('Wifi.GetNumberOfSavedAccessPoints')['numberOfSavedAccessPoints']['value']=9
        values('AutomowerConnect.GetAllStatus')['strength']['value']=255
        next(row for row in record['queries'] if row['name']=='AutomowerConnect.GetConnectionStats').update(result=1,values=None)
        _,rows=self.rows(record)
        self.assertEqual(rows['wifi_rssi']['display'],'Not connected');self.assertEqual(rows['wifi_rssi']['raw_value'],-73)
        self.assertEqual(rows['wifi_owner']['display'],'Unknown code 255')
        self.assertEqual(rows['wifi_saved']['availability'],'out_of_range');self.assertEqual(rows['cellular_signal']['availability'],'out_of_range')
        self.assertEqual(rows['amc_up']['display'],'Unavailable');self.assertIsNone(rows['amc_up']['read_at'])

    def test_tampered_or_wrong_mower_capture_never_replaces_accepted_values(self):
        self.cache.accept(snapshot(),capture());before=self.cache.path(MID).read_bytes()
        for change in ('serial','version','schema','width','bool','units','operation','argument','missing','duplicate','clock','status'):
            record=capture();first=record['queries'][0]
            if change=='serial':record['identity']['serial_number']+=1
            elif change=='version':record['identity']['version']='other'
            elif change=='schema':record['schema_sha256']='0'*64
            elif change=='width':next(row for row in record['queries'] if row['name']=='Wifi.GetRssi')['values']['rssi']['value']=128
            elif change=='bool':first['values']['available']['value']=1
            elif change=='units':first['values']['available']['units']='%'
            elif change=='operation':first['operation']=[5916,3]
            elif change=='argument':first['arguments_hex']='00'
            elif change=='missing':record['queries'].pop()
            elif change=='duplicate':record['queries'][-1]=deepcopy(first)
            elif change=='clock':first['observed_at']=(STAMP+timedelta(minutes=3)).isoformat()
            else:record['status']='PUBLIC_CONNECTIVITY_STOPPED'
            with self.subTest(change=change),self.assertRaises(ValueError):self.cache.accept(snapshot(),record)
            self.assertEqual(self.cache.path(MID).read_bytes(),before)
