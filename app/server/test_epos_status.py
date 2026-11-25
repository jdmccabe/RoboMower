"""EPOS reports from the existing nearby read and its saved observations."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from fastapi.testclient import TestClient

from .main import create_app
from .map_locations import LocationCache
from .service import CompanionService
from .store import Store
from .test_map_location_service import Bridge, Client
from .test_map_locations import MID, NOW, STAMP, capture, site, snapshot, with_gps


def quality_capture(at=STAMP):
    record=with_gps(capture())
    record.update(captured_at=at,finished_at=at)
    values={
        'Epos.GetAvailable':True, 'Epos.GetEnabled':True,
        'ReferenceStation.GetAvailable':True, 'ReferenceStation.GetSignalQuality':75,
        'ReferenceStation.GetCorrectionDataChannel':0, 'Gnss.GetGpsFix':3, 'Gnss.IsReady':True,
    }
    for row in record['queries']+record['quality_queries']:
        row['observed_at']=at
        if row['name'] in values:
            next(iter(row['values'].values()))['value']=values[row['name']]
    set_quality(record,'Gnss.GetPvtData','unixTime',int(datetime.fromisoformat(at).timestamp()))
    return record


def set_quality(record,name,field,value):
    row=next(row for row in record['quality_queries'] if row['name']==name)
    if value is None:
        row.update(result=1,values={})
    else:
        row['values'][field]['value']=value


class EposStatusTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temporary=TemporaryDirectory(dir=root)
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.cache=LocationCache(self.root/'locations')

    def test_map_read_reports_reference_and_float_without_claiming_a_fixed_position(self):
        record=quality_capture()
        set_quality(record,'EposService.GetSignalQuality','signalQuality',None)
        self.cache.accept(snapshot(),site(),record,now=NOW)
        report=self.cache.epos_status(snapshot(),now=NOW)
        self.assertEqual(report['freshness'],'recent')
        observed=report['observation']
        self.assertEqual(observed['read_at'],STAMP)
        self.assertTrue(observed['epos_enabled'])
        self.assertFalse(observed['cloud']['enabled'])
        self.assertIsNone(observed['cloud']['signal_percent'])
        self.assertEqual(observed['reference'],{'installed_position_reported':True,'available':True,
                                               'channel':'rtcm_over_radio868','signal_percent':75})
        self.assertEqual(observed['gnss_fix'],'3d_fix')
        self.assertEqual(observed['rtk_solution'],'float')
        self.assertFalse(observed['local_reliable'])
        self.assertIsNone(observed['local_accuracy_mm'])
        self.assertEqual(observed['gps_fix_at'],STAMP)
        self.assertEqual(observed['gps_accuracy_mm'],2500)

    def test_cloud_link_and_service_fault_are_distinct_and_failed_values_stay_missing(self):
        record=quality_capture()
        set_quality(record,'EposService.GetEnabled','enabled',True)
        set_quality(record,'EposService.GetConnectionStatus','connectionStatus',3)
        set_quality(record,'EposService.GetState','state',2)
        set_quality(record,'EposService.GetServiceStatus','status',5)
        set_quality(record,'ReferenceStation.GetAvailable','available',None)
        set_quality(record,'ReferenceStation.GetSignalQuality','signalQuality',0)
        set_quality(record,'GnssRtk.GetRtkSolution','solution',255)
        self.cache.accept_epos_status(snapshot(),record)
        observed=self.cache.epos_status(snapshot(),now=NOW)['observation']
        self.assertEqual(observed['cloud']['connection'],'connected')
        self.assertEqual(observed['cloud']['state'],'wants_correction_data')
        self.assertEqual(observed['cloud']['service_status'],'no_connection_to_data_provider')
        self.assertIsNone(observed['reference']['available'])
        self.assertEqual(observed['reference']['signal_percent'],0)
        self.assertIsNone(observed['rtk_solution'])

    def test_freshness_uses_original_packet_age_and_wrong_identity_is_hidden(self):
        record=quality_capture()
        first=NOW-timedelta(seconds=91)
        record['quality_queries'][0]['observed_at']=first.isoformat()
        self.cache.accept_epos_status(snapshot(),record)
        report=self.cache.epos_status(snapshot(),now=NOW)
        self.assertEqual(report['freshness'],'stale')
        self.assertEqual(report['observation']['oldest_read_at'],first.isoformat())
        self.assertEqual(self.cache.epos_status(snapshot(),now=first)['freshness'],'clock_mismatch')
        changed=snapshot()
        changed['mower']['serial_number']+=1
        self.assertEqual(self.cache.epos_status(changed,now=NOW)['status'],'needs_read')

    def test_legacy_cache_is_readable_and_newest_same_mower_observation_wins(self):
        self.cache.accept(snapshot(),site(),quality_capture(),now=NOW)
        path=self.cache.path(MID)
        previous=json.loads(path.read_text(encoding='utf-8'))
        previous['native'].pop('epos_observation')
        path.write_text(json.dumps(previous),encoding='utf-8')
        legacy=self.cache.epos_status(snapshot(),now=NOW)['observation']
        self.assertTrue(legacy['legacy'])
        self.assertEqual(legacy['rtk_solution'],'float')
        self.assertIsNone(legacy['cloud']['enabled'])
        self.cache.accept_epos_status(snapshot(),quality_capture(NOW.isoformat()))
        self.cache.accept_epos_status(snapshot(),quality_capture())
        self.assertEqual(self.cache.epos_status(snapshot(),now=NOW)['observation']['read_at'],NOW.isoformat())
        later=NOW+timedelta(seconds=10)
        self.cache.accept(snapshot(),site(),quality_capture(later.isoformat()),now=later)
        self.assertEqual(self.cache.epos_status(snapshot(),now=later)['observation']['read_at'],later.isoformat())

    def test_cache_and_explicit_read_routes_work_before_map_download(self):
        class QualityBridge(Bridge):
            def capture(self,snapshot):
                super().capture(snapshot)
                return quality_capture(datetime.now(timezone.utc).isoformat())

        bridge=QualityBridge()
        service=CompanionService(Store(self.root/'observations.sqlite3'),Client,location_bridge=bridge,
                                 map_fetcher=lambda *_:self.fail('EPOS status attempted a map download.'))
        self.addCleanup(service.close)
        with TestClient(create_app(service)) as browser:
            url='/api/epos-status'
            self.assertEqual(browser.get(url).json()['status'],'not_connected')
            browser.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            self.assertEqual(browser.get(url).json()['status'],'needs_read')
            self.assertEqual(browser.post(url+'/read',json={'expected_mower_id':'another-mower'}).status_code,400)
            self.assertEqual(browser.post(url+'/read',json={'expected_mower_id':MID,'address':'unexpected'}).status_code,422)
            self.assertEqual(bridge.calls,0)
            reply=browser.post(url+'/read',json={'expected_mower_id':MID})
            self.assertEqual(reply.status_code,200)
            self.assertEqual(reply.json()['observation']['reference']['signal_percent'],75)
            self.assertEqual(bridge.calls,1)
            self.assertFalse(service.locations.path(MID).exists())
            self.assertEqual(browser.get(url).headers['cache-control'],'no-store')
            bridge.fail=True
            self.assertNotEqual(browser.post(url+'/read',json={'expected_mower_id':MID}).status_code,200)
            self.assertEqual(browser.get(url).json()['observation'],reply.json()['observation'])
            self.assertEqual(bridge.calls,2)
            browser.post('/api/demo')
            self.assertEqual(browser.get(url).json(),{'status':'not_connected'})
