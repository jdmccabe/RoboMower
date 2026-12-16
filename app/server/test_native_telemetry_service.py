from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import threading
import unittest
from fastapi.testclient import TestClient
from .main import create_app
from .collector_history import save_log
from .map_locations import LocationError,NativeLocationBridge
from .native_telemetry import NativeTelemetryBridge
from .onboard_frame import frame_id, verified_frame
from .onboard_protocol import encode_batch, encode_record
from .onboard_store import DeviceProfile, OnboardStore
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client,SVG,Bridge as LocationBridge
from .test_native_telemetry import capture, change
from .test_satellite_search_map import at, search_report
from .test_terrain import survey
from .test_motion_replay import heading_calibration, motion_capture
from .test_cutting_coverage import cutting_capture
from .test_onboard_protocol import DEVICE, KEY, SESSION, packet

class Bridge:
    busy=False
    def __init__(self):self.calls=0;self.fail=False;self.after=None
    def configured(self,snapshot):return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail:raise LocationError('Synthetic sensor read failed; no retry.')
        if self.after:self.after()
        return deepcopy(capture())

class NativeTelemetryServiceTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.bridge=Bridge();self.service=CompanionService(Store(Path(self.temp.name)/'data.sqlite3'),Client,map_fetcher=lambda *a:SVG,
            location_bridge=LocationBridge(),telemetry_bridge=self.bridge)
        self.addCleanup(self.service.close)

    def setup_mower(self):
        self.service.connect('fixture','fixture');self.service.site_map(download=True);self.service.read_map_locations('location-fixture')
        return self.service.maps.read('location-fixture')['source_sha256']

    def test_read_is_explicit_target_bound_and_never_sends_a_control(self):
        sha=self.setup_mower()
        with TestClient(create_app(self.service)) as client:
            self.assertEqual(client.get('/api/native-telemetry').json()['status'],'needs_read');self.assertEqual(self.bridge.calls,0)
            body={'expected_mower_id':'location-fixture','expected_map_sha256':sha}
            self.assertEqual(client.post('/api/native-telemetry/read',json={**body,'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.post('/api/native-telemetry/read',json={**body,'address':'anywhere'}).status_code,422)
            result=client.post('/api/native-telemetry/read',json=body)
            self.assertEqual(result.status_code,200);self.assertEqual(result.json()['sample_count'],1);self.assertEqual(self.bridge.calls,1)
            self.assertEqual(client.get('/api/native-telemetry/export?expected_mower_id=other').status_code,400)
            self.assertEqual(len(client.get('/api/native-telemetry/export?expected_mower_id=location-fixture').content.splitlines()),1)
            self.assertEqual(self.service.store.commands('location-fixture'),[])
            client.post('/api/demo');self.assertEqual(client.get('/api/native-telemetry').json(),{'status':'not_connected','samples':[]})

    def test_satellite_search_map_uses_saved_data_and_checks_the_exact_target(self):
        sha = self.setup_mower()
        mid = 'location-fixture'
        start = int((datetime.now(timezone.utc)-at(0)).total_seconds())+60
        record = capture(start_at=at(start-10).isoformat())
        change(record,'pose_before','x',8800)
        for query in ('pose_before','pose_after'):
            change(record,query,'y',6500)
        for query in ('driver_speed','wheel_left_speed','wheel_right_speed'):
            change(record,query,'speed',600)
        self.service.native_telemetry.accept(self.service.snapshot,self.service.maps.read(mid),self.service.locations.read(mid),record)
        for elapsed in range(0,661,60):
            self.service.activity_log.observe(search_report(start,elapsed))
        def forbidden(*args):
            raise AssertionError('Reading the incident map contacted a provider')
        self.service.client.mower = forbidden
        with TestClient(create_app(self.service)) as client:
            target = {'expected_mower_id':mid,'expected_map_sha256':sha}
            self.assertEqual(client.get('/api/satellite-search-map',params={**target,'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.get('/api/satellite-search-map',params={**target,'expected_map_sha256':'f'*64}).status_code,400)
            result = client.get('/api/satellite-search-map',params=target)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['episodes'][0]['prior_position']['point'],[9000,6500])
            self.assertEqual(result.json()['travel']['cells'][0]['distance_mm'],138)
            following_day = (at(start).date()+timedelta(days=1)).isoformat()
            narrowed = client.get('/api/satellite-search-map',params={**target,'from_day':following_day})
            self.assertEqual(narrowed.status_code,200)
            self.assertEqual(narrowed.json()['travel']['cells'],[])
            self.assertEqual(client.get('/api/satellite-search-map',params={**target,'from_day':'not-a-date'}).status_code,422)
            self.assertEqual(client.get('/api/satellite-search-map',params={**target,'from_day':following_day,
                'through_day':at(start).date().isoformat()}).status_code,400)
            self.assertEqual(self.bridge.calls,0)
            self.assertEqual(self.service.location_bridge.calls,1)

    def test_fault_episode_map_reads_saved_reports_for_the_exact_selected_map(self):
        sha = self.setup_mower()
        mid = 'location-fixture'
        start = int((datetime.now(timezone.utc)-at(0)).total_seconds())+60
        report = search_report(start,0)
        report['status'].update(error_code=9,inactive_reason='NONE')
        self.service.activity_log.observe(report)

        def unexpected(*args):
            raise AssertionError('Reading saved fault episodes contacted a provider')

        self.service.client.mower = unexpected
        path = '/api/fault-episode-map'
        query = {'expected_mower_id':mid,'expected_map_sha256':sha}
        with TestClient(create_app(self.service)) as client:
            result = client.get(path,params=query)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['episodes'][0]['code'],9)
            self.assertIsNone(result.json()['episodes'][0]['position'])
            day = at(start).date()
            narrowed = client.get(path,params={**query,'from_day':day,'through_day':day})
            self.assertEqual(narrowed.status_code,200)
            self.assertEqual(narrowed.json()['travel'],{'from_day':day.isoformat(),'through_day':day.isoformat(),
                'cells':[],'limit_reached':False})
            self.assertEqual(client.get(path,params={**query,'from_day':'bad-date'}).status_code,422)
            self.assertEqual(client.get(path,params={**query,'from_day':day+timedelta(days=1),
                'through_day':day}).status_code,400)
            self.assertEqual(client.get(path,params={**query,'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.get(path,params={**query,'expected_map_sha256':'f'*64}).status_code,400)
            self.assertEqual(self.bridge.calls,0)
            self.assertEqual(self.service.store.commands(mid),[])

    def test_failed_read_keeps_saved_samples_and_has_no_automatic_retry(self):
        sha=self.setup_mower();self.service.read_native_telemetry('location-fixture',sha);self.bridge.fail=True
        with self.assertRaises(LocationError):self.service.read_native_telemetry('location-fixture',sha)
        result=self.service.telemetry();self.assertEqual(result['sample_count'],1);self.assertIn('failed',result['last_error']);self.assertEqual(self.bridge.calls,2)

    def test_map_change_during_capture_prevents_import(self):
        sha=self.setup_mower();self.bridge.after=lambda:self.service.maps.save('location-fixture',b'<svg><polygon fill="green" points="0,0 1000,0 1000,1000"/></svg>')
        with self.assertRaisesRegex(ValueError,'map changed'):self.service.read_native_telemetry('location-fixture',sha)
        self.assertEqual(self.service.telemetry()['sample_count'],0)

    def test_sensor_and_location_readers_share_one_radio_lock(self):
        base=NativeLocationBridge();native=NativeTelemetryBridge(base)
        self.assertIs(base.lock,native.lock)
        native.configuration=lambda s:(123,'00:11:22:33:44:55')
        with base.lock:
            self.assertTrue(native.busy)
            with self.assertRaisesRegex(LocationError,'already running'):native.capture({})

    def test_onboard_status_and_export_are_read_only_and_bound_to_the_selected_mower(self):
        self.setup_mower()
        path = self.service.onboard_telemetry.path
        other = bytes(range(100, 116))
        with TestClient(create_app(self.service)) as client:
            self.assertEqual(client.get('/api/native-telemetry').json()['onboard_uploads']['status'], 'waiting_for_upload')
            self.assertFalse(path.exists(), 'Reading status must not create a receiver database')
            receiver = OnboardStore(path)
            profiles = {DEVICE:DeviceProfile('location-fixture',KEY),other:DeviceProfile('different-mower',KEY)}
            receiver.accept(packet(), profiles)
            receiver.accept(encode_batch(other,SESSION,[encode_record(sequence=0,monotonic_ms=0)],1,0,KEY), profiles)
            uploads = client.get('/api/native-telemetry').json()['onboard_uploads']
            self.assertEqual((uploads['status'], uploads['records'], uploads['sessions']), ('received', 3, 1))
            export = '/api/native-telemetry/onboard/export'
            result = client.get(export, params={'expected_mower_id':'location-fixture'})
            rows = [json.loads(line) for line in result.content.splitlines()]
            self.assertEqual(result.headers['Cache-Control'], 'no-store')
            self.assertEqual(len(rows), 3)
            self.assertEqual({row['device_id'] for row in rows}, {DEVICE.hex()})
            self.assertEqual(client.get(export, params={'expected_mower_id':'different-mower'}).status_code, 400)
            with self.assertRaisesRegex(RuntimeError, 'read-only'):
                self.service.onboard_telemetry.accept(packet(), profiles)
            client.post('/api/demo')
            self.assertEqual(client.get(export, params={'expected_mower_id':'location-fixture'}).status_code, 400)

    def test_saved_recovery_reference_is_local_and_selected_mower_bound(self):
        from .recovery_reference import build_reference, save_reference
        from .test_recovery_reference import MODEL, recorded, witnessed

        self.service.connect('fixture','fixture')
        mid = self.service.snapshot['mower']['id']
        reference = build_reference(mid, [witnessed(recorded(33,False)), witnessed(recorded(49,True))], MODEL)
        save_reference(self.service.store.path.parent, reference)

        def unexpected(*args, **kwargs):
            raise AssertionError('Recovery reference must use the PC archive')

        self.service.client.mower = unexpected
        with TestClient(create_app(self.service)) as client:
            path = '/api/recovery-reference'
            query = {'expected_mower_id': mid}
            result = client.get(path, params=query)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()['status'], 'ready')
            self.assertEqual(len(result.json()['rows']), 18)
            self.assertEqual(client.get(path, params={'expected_mower_id':'other'}).status_code, 400)
            self.assertEqual(self.bridge.calls, 0)
            client.post('/api/demo')
            self.assertEqual(client.get(path, params=query).status_code, 400)

    def test_saved_collector_history_is_local_and_selected_mower_bound(self):
        self.service.connect('fixture','fixture')
        serial = self.service.snapshot['mower']['serial_number']
        log = {'raw_ms_span': 0, 'samples': [{'ms_raw': 50, 'slope_deg': 8}]}
        save_log(self.service.store, serial, 'a'*64, log)
        save_log(self.service.store, int(serial)+1, 'b'*64, log)

        def unexpected(*args, **kwargs):
            raise AssertionError('Saved collector history must use the PC archive')

        self.service.client.mower = unexpected
        with TestClient(create_app(self.service)) as client:
            path = '/api/native-telemetry/collector'
            query = {'expected_mower_id':'location-fixture'}
            result = client.get(path, params=query)
            self.assertEqual(result.status_code, 200)
            self.assertEqual([f['sha256'] for f in result.json()['files']], ['a'*64])
            self.assertEqual(result.json()['file']['samples'], log['samples'])
            self.assertEqual(client.get(path, params={**query,'file_sha256':'b'*64}).status_code, 400)
            self.assertEqual(client.get(path, params={'expected_mower_id':'other'}).status_code, 400)
            self.assertEqual(client.get(path, params={**query,'file_sha256':'../result.json'}).status_code, 422)
            self.assertEqual(self.bridge.calls, 0)
            client.post('/api/demo')
            self.assertEqual(client.get(path, params=query).status_code, 400)

    def test_terrain_calibration_and_layer_use_saved_captures_only(self):
        map_sha = self.setup_mower()
        mower = 'location-fixture'
        site = self.service.maps.read(mower)
        registration = self.service.locations.read(mower)
        refs = []
        samples = ((10,-5,0),(10,95,400),(-90,-5,1300),(10,55,400),(70,-5,-500))
        for number, (roll,pitch,heading) in enumerate(samples,1):
            decoded = self.service.native_telemetry.accept(self.service.snapshot,site,registration,
                survey(number,roll,pitch,heading=heading))
            refs.append(decoded['capture_id'])
        reads = self.bridge.calls

        def unexpected(*args, **kwargs):
            raise AssertionError('Terrain survey must use the PC archive')

        self.service.client.mower = unexpected
        target = {'expected_mower_id':mower,'expected_map_sha256':map_sha}
        request = {**target,'level_capture_id':refs[0],'incline_capture_id':refs[1],'check_capture_id':refs[2],
                   'reference_deg':10,'expected_revision':None}
        with TestClient(create_app(self.service)) as client:
            preview=client.get('/api/terrain',params=target).json()
            self.assertEqual(preview['status'],'ready')
            self.assertEqual(preview['measurement_source'],'mower_reported')
            self.assertIsNone(preview['calibration'])
            self.assertEqual(client.post('/api/terrain/calibration',json={**request,'expected_map_sha256':'a'*64}).status_code,400)
            self.assertEqual(client.post('/api/terrain/calibration',json={**request,'slope':10}).status_code,422)
            result = client.post('/api/terrain/calibration',json=request)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['cells'][0]['slope_deg'],6.0)
            self.assertEqual(result.json()['registration_read_at'],registration['native']['read_at'])
            self.assertEqual(client.get('/api/terrain',params=target).json(),result.json())
            self.assertEqual(client.post('/api/terrain/calibration',json=request).status_code,400)
            self.assertFalse(result.json()['direction_ready'])
            request['expected_revision'] = result.json()['calibration']['revision']
            self.assertEqual(client.post('/api/terrain/calibration',json={**request,'downhill_bearing_deg':360}).status_code,422)
            directional = client.post('/api/terrain/calibration',json={**request,'downhill_bearing_deg':0})
            self.assertEqual(directional.status_code,200)
            self.assertTrue(directional.json()['direction_ready'])
            self.assertEqual(directional.json()['cells'][0]['downhill']['bearing_deg'],0)
            self.assertEqual(self.bridge.calls,reads)
            self.assertEqual(self.service.store.commands(mower),[])

    def test_saved_motion_windows_are_scoped_reads_without_provider_calls(self):
        sha = self.setup_mower()
        mid = 'location-fixture'
        site = self.service.maps.read(mid)
        registration = self.service.locations.read(mid)
        path = '/api/motion-replay-windows'
        target = {'expected_mower_id':mid,'expected_map_sha256':sha}

        def unexpected(*args):
            raise AssertionError('Saved replay must not contact the mower provider')

        self.service.client.mower = unexpected
        with TestClient(create_app(self.service)) as client:
            initial = client.get(path,params=target)
            self.assertEqual(initial.status_code,200)
            self.assertEqual(initial.json()['status'],'needs_heading_calibration')
            calibration = heading_calibration(self.service.snapshot,site,registration,self.service.store,self.service.native_telemetry)
            self.service.native_telemetry.accept(self.service.snapshot,site,registration,motion_capture())
            self.assertEqual(client.get(path,params={**target,'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.get(path,params={**target,'expected_map_sha256':'f'*64}).status_code,400)
            self.assertEqual(client.get(path,params={**target,'expected_revision':'e'*64}).status_code,400)
            result = client.get(path,params={**target,'expected_revision':calibration['revision']})
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['registration_read_at'],registration['native']['read_at'])
            self.assertEqual(len(result.json()['windows']),2)
            self.assertEqual(self.bridge.calls,0)
            self.assertEqual(self.service.location_bridge.calls,1)
            self.assertEqual(self.service.store.commands(mid),[])

    def test_cutting_history_is_local_and_uses_current_map_registration(self):
        map_sha = self.setup_mower()
        mower = 'location-fixture'
        site = self.service.maps.read(mower)
        registration = self.service.locations.read(mower)
        native = self.service.native_telemetry
        reference = native.accept(self.service.snapshot,site,registration,cutting_capture(1))
        native.accept(self.service.snapshot,site,registration,cutting_capture(2,start=(3000,125),rpm=0))
        self.service.client.mower = lambda *args: self.fail('Coverage contacted a provider')
        target = {'expected_mower_id':mower,'expected_map_sha256':map_sha}
        request = {**target,'capture_id':reference['capture_id'],'width_mm':240,'margin_mm':20,'expected_revision':None}

        with TestClient(create_app(self.service)) as client:
            self.assertEqual(client.get('/api/coverage',params=target).json()['status'],'needs_calibration')
            self.assertEqual(client.post('/api/coverage/calibration',json={**request,'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.post('/api/coverage/calibration',json={**request,'width_mm':240.5}).status_code,422)
            result = client.post('/api/coverage/calibration',json=request)
            self.assertEqual(result.status_code,200)
            cells = result.json()['cells']
            self.assertTrue(cells and all(cell['x_mm']<1000 for cell in cells))
            self.assertEqual(client.get('/api/coverage',params=target).json(),result.json())
            self.service.maps.save(mower,SVG.replace(b'20000,-10000',b'21000,-10000',1))
            new_map_sha = self.service.maps.read(mower)['source_sha256']
            self.assertEqual(client.get('/api/coverage',params=target).status_code,400)
            target['expected_map_sha256'] = new_map_sha
            self.assertEqual(client.get('/api/coverage',params=target).json()['status'],'ready')
            self.service.read_map_locations(mower)
            self.assertEqual(client.get('/api/coverage',params=target).json()['cells'],cells)
            self.assertEqual(self.bridge.calls,0)
            self.assertEqual(self.service.store.commands(mower),[])

    def test_coverage_comparison_reads_saved_windows_for_the_exact_target(self):
        sha = self.setup_mower()
        mid = 'location-fixture'
        site = self.service.maps.read(mid)
        registration = self.service.locations.read(mid)
        record = cutting_capture(1)
        decoded = self.service.native_telemetry.accept(self.service.snapshot,site,registration,record)
        day = datetime.fromisoformat(record['captured_at']).date().isoformat()
        target = {'expected_mower_id':mid,'expected_map_sha256':sha,'a_from':day,'a_through':day,'b_from':day,'b_through':day}
        path = '/api/coverage/comparison'
        self.service.client.mower = lambda *args: self.fail('Saved comparison contacted the provider')
        with TestClient(create_app(self.service)) as client:
            self.assertEqual(client.get(path,params=target).json()['status'],'needs_calibration')
            self.assertEqual(client.get(path,params={**target,'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.get(path,params={**target,'expected_map_sha256':'f'*64}).status_code,400)
            self.assertEqual(client.get(path,params={**target,'a_map_sha256':'invalid'}).status_code,422)
            self.assertEqual(client.get(path,params={**target,'a_from':'invalid'}).status_code,422)
            self.service.cutting_coverage.calibrate(self.service.snapshot,site,registration,decoded['capture_id'],240,20,None)
            self.service.maps.save(mid,SVG.replace(b'20000,-10000',b'21000,-10000',1))
            target['expected_map_sha256'] = self.service.maps.read(mid)['source_sha256']
            target['a_map_sha256'] = sha
            self.assertEqual(client.get(path,params=target).json()['status'],'ready')
            self.service.read_map_locations(mid)
            result = client.get(path,params=target)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['status'],'ready')
            self.assertTrue(result.json()['earlier_features'])
            self.assertEqual(result.json()['windows']['a']['cells'],result.json()['windows']['b']['cells'])
            self.assertEqual(self.bridge.calls,0)
            self.assertEqual(self.service.store.commands(mid),[])

    def test_onboard_frame_matches_same_origin_across_verified_area_edits(self):
        original_map = self.setup_mower()
        mower = 'location-fixture'
        frame = frame_id(450000000, 120000000)
        other_origin = frame_id(450000001, 120000000)
        records = [encode_record(sequence=index, monotonic_ms=index, frame_id=origin)
                   for index, origin in enumerate((frame, other_origin, bytes(16)))]
        receiver = OnboardStore(self.service.onboard_telemetry.path)
        receiver.accept(encode_batch(DEVICE, SESSION, records, 3, 0, KEY), {DEVICE:DeviceProfile(mower, KEY)})

        with TestClient(create_app(self.service)) as client:
            path = '/api/native-telemetry'
            before = client.get(path).json()['onboard_uploads']
            self.assertEqual((before['map_frame_ready'], before['frame_matched_records'], before['records']), (True, 1, 3))

            self.service.maps.save(mower, SVG.replace(b'20000,-10000', b'21000,-10000', 1))
            self.assertNotEqual(self.service.maps.read(mower)['source_sha256'], original_map)
            stale = client.get(path).json()['onboard_uploads']
            self.assertEqual((stale['map_frame_ready'], stale['frame_matched_records'], stale['records']), (False, 0, 3))

            self.service.read_map_locations(mower)
            restored = client.get(path).json()['onboard_uploads']
            self.assertEqual(restored, before)

        registration = self.service.locations.read(mower)
        site = self.service.maps.read(mower)
        snapshot = {'source':'cloud', 'mower':{'id':mower, 'serial_number':registration['serial_number']}}
        for name, key, value in (
            ('native', 'origin', {'latitude':45.000000001, 'longitude':12.0}),
            ('native', 'serial_number', registration['serial_number'] + 1),
            ('native', 'version', 'unknown'),
            ('calibration', 'geographic_verified', False),
        ):
            mismatched = deepcopy(registration)
            mismatched[name][key] = value
            self.assertIsNone(verified_frame(snapshot, site, mismatched), (name, key))

if __name__=='__main__':unittest.main()
