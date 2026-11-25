from copy import deepcopy
from datetime import datetime, timezone
import math
from pathlib import Path
import tempfile
import unittest
import json

from .map_locations import LocationCache, LocationError, geo_to_local, local_to_geo, VERSION,decode_rows

STAMP='2026-11-03T14:15:00+00:00'
NOW=datetime(2026,11,3,14,15,10,tzinfo=timezone.utc)
SERIAL=123456789
MID='location-fixture'


def capture():
    origin={'latitude':45.0,'longitude':12.0}
    lat,lon=local_to_geo(origin,(9000,6000))
    def scalars(values,units=''):
        return {k:{'value':v,'units':units} for k,v in values.items()}
    rows=[('ChargingStation.GetTowerPosition',(4692,19),scalars({'x':1200,'y':2300},'mm')),
          ('ChargingStation.GetDockingEntryPosition',(4692,20),scalars({'x':4500,'y':2300},'mm')),
          ('ChargingStation.GetInstallationState',(4692,23),scalars({'installationState':0})),
          ('LocalPosition.IsReady',(5242,8),scalars({'isReady':True})),
          ('LocalPosition.IsReliable',(5242,9),scalars({'isReliable':True})),
          ('LocalPosition.GetCoordinate2D',(5242,0),scalars({'x':9000,'y':6000,'accuracy':31},'mm')),
          ('LocalPosition.GetOrigin',(5242,11),scalars({'longitude':120000000,'latitude':450000000},'0.1 micro degree')),
          ('LocalPosition.GetOriginAltitude',(5242,16),scalars({'altitude':100000},'mm')),
          ('ReferenceStation.GetInstalledPosition',(5650,6),{**scalars({'longitude':120000000,'latitude':450000000},'0.1 micro degree'),**scalars({'altitude':100000},'mm')}),
          ('ReferenceStation.GetCurrentPosition',(5650,5),{**scalars({'longitude':120000000,'latitude':450000000},'0.1 micro degree'),**scalars({'altitude':100000},'mm')}),
          ('Position.GetPosition',(5264,0),scalars({'latitude':round(lat*1e7),'longitude':round(lon*1e7)},'0.1 micro degree'))]
    return {'status':'PUBLIC_LOCATIONS_CAPTURED','identity_verified':True,'identity':{'serial_number':SERIAL,'version':VERSION},
            'captured_at':STAMP,'finished_at':STAMP,'queries':[{'name':name,'operation':list(op),'result':0,'values':data,'observed_at':STAMP} for name,op,data in rows]}


def site():
    return {'status':'ready','mower_id':MID,'source_sha256':'a'*64,'bounds':[-10000,-10000,20000,20000],
            'features':[{'id':'dock-line','kind':'connection','shape':'polyline','points':[[1200,2300],[4500,2300]]}]}


def snapshot():
    lat,lon=local_to_geo({'latitude':45,'longitude':12},(25000,6000))
    return {'source':'cloud','mower':{'id':MID,'serial_number':SERIAL},'observed_at':STAMP,
            'positions':[{'latitude':lat,'longitude':lon}]}


def with_gps(record,age_seconds=0):
    path=Path(__file__).resolve().parents[2]/'firmware-research/map_location_schema.json'
    methods=json.loads(path.read_text(encoding='utf-8'))['quality_methods']
    lat,lon=local_to_geo({'latitude':45,'longitude':12},(12000,6500))
    values={'gpsFix':3,'unixTime':int(datetime.fromisoformat(STAMP).timestamp())-age_seconds,
            'latitude':round(lat*1e7),'longitude':round(lon*1e7),'horizontal':2500,'numSatUsed':18}
    record['quality_queries']=[]
    for method in methods:
        out={name:{'value':False if kind=='bool' else 0,'units':units} for name,kind,width,units,enums in method['outputs']}
        if method['name']=='Gnss.GetPvtData':
            for name,value in values.items():out[name]['value']=value
        if method['name']=='GnssRtk.GetRtkSolution':out['solution']['value']=1
        record['quality_queries'].append({'name':method['name'],'operation':method['operation'],'result':0,'values':out,'observed_at':STAMP})
    next(q for q in record['queries'] if q['name']=='LocalPosition.IsReliable')['values']['isReliable']['value']=False
    return record


class LocationTests(unittest.TestCase):
    def test_signed_16_bit_readings_keep_their_sign_and_exact_bounds(self):
        declared={'Battery.GetBatteryCurrent':{'operation':[4106,8],'outputs':[['current','sint16',2,'mA',{}]]}}
        row={'name':'Battery.GetBatteryCurrent','operation':[4106,8],'result':0,'observed_at':STAMP,
             'values':{'current':{'value':-32768,'units':'mA'}}}
        values,_=decode_rows([row],declared,STAMP)
        self.assertEqual(values['Battery.GetBatteryCurrent']['current'],-32768)
        for value in (-32769,32768,65535,True):
            row['values']['current']['value']=value
            with self.assertRaises(LocationError):decode_rows([row],declared,STAMP)

    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.cache=LocationCache(Path(self.temp.name)/'locations')

    def test_equator_east_and_north_are_independent_wgs84_checks(self):
        origin={'latitude':0,'longitude':0}
        x,y=geo_to_local(origin,{'latitude':0,'longitude':1})
        self.assertAlmostEqual(x,6378137*math.sin(math.radians(1))*1000,places=3)
        self.assertAlmostEqual(y,0,places=4)
        lat,lon=local_to_geo(origin,(1000,0))
        self.assertAlmostEqual(lat,0,places=11)
        self.assertAlmostEqual(lon,math.degrees(math.atan(1/6378137)),places=11)
        lat,lon=local_to_geo(origin,(0,1000))
        self.assertGreater(lat,0)
        self.assertAlmostEqual(lon,0,places=11)
        for bad in ({'latitude':91,'longitude':12},{'latitude':45,'longitude':float('nan')}):
            with self.assertRaises(LocationError):geo_to_local(bad,origin)

    def test_exact_dock_and_origin_reference_markers_with_reported_quality(self):
        result=self.cache.accept(snapshot(),site(),capture(),now=NOW)
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['calibration']['dock_endpoint_error_mm'],0)
        self.assertLess(result['calibration']['native_global_error_mm'],20)
        byid={m['id']:m for m in result['markers']}
        self.assertEqual(byid['mower']['point'],[9000,6000])
        self.assertEqual(byid['mower']['accuracy_mm'],31)
        self.assertEqual(byid['charging_station']['point'],[1200,2300])
        self.assertAlmostEqual(byid['epos_reference']['point'][0],0,places=5)
        self.assertAlmostEqual(byid['epos_reference']['point'][1],0,places=5)
        self.assertTrue(byid['epos_reference']['available'])
        self.assertEqual(byid['cloud_gps']['source'],'cloud_gps')
        self.assertIsNone(byid['cloud_gps']['accuracy_mm'])
        self.assertAlmostEqual(result['cloud_separation_m'],16,places=3)

    def test_failed_identity_units_or_map_registration_cannot_replace_last_good(self):
        self.cache.accept(snapshot(),site(),capture(),now=NOW)
        for kind in ('serial','version','units','frame'):
            raw=capture()
            if kind=='serial':raw['identity']['serial_number']=SERIAL+1
            if kind=='version':raw['identity']['version']='Unknown version'
            if kind=='units':next(q for q in raw['queries'] if q['name']=='LocalPosition.GetOrigin')['values']['latitude']['units']='micro degree'
            if kind=='frame':raw['queries'][0]['values']['x']['value']=-1200
            with self.assertRaises(LocationError):self.cache.accept(snapshot(),site(),raw,now=NOW)
            self.assertEqual(self.cache.view(snapshot(),site(),now=NOW)['markers'][0]['point'],[9000,6000])

    def test_map_and_mower_changes_hide_old_markers(self):
        self.cache.accept(snapshot(),site(),capture(),now=NOW)
        changed=site();changed['source_sha256']='b'*64
        self.assertEqual(self.cache.view(snapshot(),changed,now=NOW)['status'],'map_changed')
        other=snapshot();other['mower']['id']='another-mower'
        self.assertEqual(self.cache.view(other,site(),now=NOW)['status'],'needs_read')
        moved_serial=snapshot();moved_serial['mower']['serial_number']=SERIAL+1
        self.assertEqual(self.cache.view(moved_serial,site(),now=NOW)['status'],'needs_read')

    def test_stale_and_unreported_reference_are_explicit(self):
        raw=capture()
        ref=next(q for q in raw['queries'] if q['name']=='ReferenceStation.GetInstalledPosition')
        ref['values']['latitude']['value']=ref['values']['longitude']['value']=0
        self.cache.accept(snapshot(),site(),raw,now=NOW)
        later=datetime(2026,11,3,14,20,tzinfo=timezone.utc)
        result=self.cache.view(snapshot(),site(),now=later)
        byid={m['id']:m for m in result['markers']}
        self.assertTrue(byid['mower']['stale'])
        self.assertFalse(byid['epos_reference']['available'])
        self.assertIsNone(byid['epos_reference']['point'])

    def test_unreliable_new_sample_retains_last_good_mower_point(self):
        self.cache.accept(snapshot(),site(),capture(),now=NOW)
        raw=capture();raw['captured_at']='2026-11-03T14:15:09+00:00'
        next(q for q in raw['queries'] if q['name']=='LocalPosition.IsReliable')['values']['isReliable']['value']=False
        result=self.cache.accept(snapshot(),site(),raw,now=NOW)
        self.assertEqual(result['markers'][0]['point'],[9000,6000])
        self.assertTrue(result['markers'][0]['stale'])
        self.assertIn('unreliable',result['markers'][0]['note'].lower())

    def test_fresh_timestamped_gps_is_an_explicit_approximate_fallback(self):
        self.cache.accept(snapshot(),site(),capture(),now=NOW)
        result=self.cache.accept(snapshot(),site(),with_gps(capture()),now=NOW)
        byid={m['id']:m for m in result['markers']}
        self.assertEqual(byid['mower']['source'],'nearby_gps')
        self.assertLess(math.dist(byid['mower']['point'],[12000,6500]),20)
        self.assertEqual(byid['mower']['accuracy_mm'],2500)
        self.assertFalse(byid['mower']['stale'])
        self.assertEqual(byid['mower']['fix_at'],STAMP)
        self.assertEqual(byid['last_rtk']['point'],[9000,6000])
        self.assertTrue(byid['last_rtk']['stale'])
        self.assertEqual(result['quality']['rtk_solution'],'float')
        self.assertEqual(result['status'],'partial')

    def test_stale_receiver_packet_cannot_masquerade_as_a_current_position(self):
        self.cache.accept(snapshot(),site(),capture(),now=NOW)
        result=self.cache.accept(snapshot(),site(),with_gps(capture(),age_seconds=600),now=NOW)
        self.assertEqual(result['markers'][0]['source'],'nearby_rtk')
        self.assertTrue(result['markers'][0]['stale'])


if __name__=='__main__':unittest.main()
