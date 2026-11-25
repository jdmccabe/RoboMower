from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from .map_locations import LocationCache, timestamp
from .motion_replay import saved_replay_windows
from .native_telemetry import NativeTelemetry
from .store import Store
from .terrain import TerrainSurvey
from .test_map_locations import MID, NOW, STAMP, capture as locations, site, snapshot
from .test_native_telemetry import capture
from .test_terrain import survey


def motion_capture(number=4, count=2):
    record = capture(count,(timestamp(STAMP)+timedelta(minutes=number)).isoformat())
    record['capture_id'] = str(UUID(int=number))
    for sample in record['samples']:
        index = sample['index']
        pause = timedelta(seconds=index)
        for key in ('started_at','finished_at'):
            sample[key] = (timestamp(sample[key])+pause).isoformat()
        sample['elapsed_ms'] = (timestamp(sample['finished_at'])-timestamp(sample['started_at'])).total_seconds()*1000
        queries = {query['key']:query for query in sample['queries']}
        for query in queries.values():
            for key in ('started_at','observed_at'):
                query[key] = (timestamp(query[key])+pause).isoformat()
        for key,offset in (('pose_before',0),('pose_after',120)):
            queries[key]['values']['x']['value'] = 9000+300*index+offset
            queries[key]['values']['heading']['value'] = 400
        for key in ('driver_speed','wheel_left_speed','wheel_right_speed'):
            queries[key]['values']['speed']['value'] = 400
    record['finished_at'] = record['samples'][-1]['finished_at']
    return record


def heading_calibration(snapshot_data, map_data, registration, store, native):
    refs = [survey(1,10,-5),survey(2,10,95,heading=400),survey(3,-90,-5,heading=1300)]
    for reference in refs:
        native.accept(snapshot_data,map_data,registration,reference)
    return TerrainSurvey(store,native).calibrate(snapshot_data,[ref['capture_id'] for ref in refs],10,None,90,
        site=map_data,registration=registration)


class MotionReplayTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name)/'replay.sqlite3')
        self.native = NativeTelemetry(self.store)
        self.cache = LocationCache(Path(temp.name)/'locations')
        self.site = site()
        self.cache.accept(snapshot(),self.site,locations(),now=NOW)
        self.registration = self.cache.read(MID)
        self.calibration = heading_calibration(snapshot(),self.site,self.registration,self.store,self.native)

    def view(self):
        return saved_replay_windows(snapshot(),self.site,self.registration,self.calibration,self.native)

    def test_separate_windows_preserve_receipt_time_and_end_fix(self):
        record = motion_capture()
        self.native.accept(snapshot(),self.site,self.registration,record)
        view = self.view()
        self.assertEqual(view['status'],'ready')
        self.assertEqual(view['calibration_revision'],self.calibration['revision'])
        latest,first = view['windows']
        self.assertEqual([latest['sample_index'],first['sample_index']],[1,0])
        self.assertEqual(first['anchor'],{'point':[9000,6000],'headingDeg':90,'positionErrorMm':31,'headingErrorDeg':.5})
        windows = {query['key']:query for query in record['samples'][0]['queries']}
        start = timestamp(windows['pose_before']['observed_at'])
        end = timestamp(windows['pose_after']['observed_at'])
        self.assertEqual(first['started_at'],start.isoformat())
        self.assertEqual(first['step']['endMs'],round((end-start).total_seconds()*1000))
        self.assertEqual(first['step']['leftMmS'],400)
        self.assertEqual(first['step']['rightMmS'],400)
        self.assertEqual(first['step']['driverMmS'],400)
        self.assertEqual(first['step']['fix'],{'point':[9120,6000],'headingDeg':90,
            'positionErrorMm':31,'headingErrorDeg':.5,'reliable':True,'sameFrame':True})
        self.assertGreater((timestamp(latest['started_at'])-end).total_seconds(),1)
        self.assertEqual(latest['anchor']['point'],[9300,6000])

    def test_malformed_motion_brackets_do_not_supply_windows(self):
        for number,case in enumerate(('missing','range','position','heading','clock','long','speed_span'),4):
            record = motion_capture(number,1)
            sample = record['samples'][0]
            queries = {query['key']:query for query in sample['queries']}
            if case=='missing':
                queries['wheel_right_speed'].update(result=1,values=None)
            elif case=='range':
                queries['wheel_left_speed']['values']['speed']['value'] = 1501
            elif case=='position':
                queries['reliable_after']['values']['isReliable']['value'] = False
            elif case=='heading':
                queries['pose_after']['values']['accuracyHeading']['value'] = 51
            elif case=='clock':
                sample['elapsed_ms'] += 80
            else:
                first_shifted = 'pose_after' if case=='long' else 'wheel_right_speed'
                pause = 500 if case=='long' else 100
                begin = sample['queries'].index(queries[first_shifted])
                for query in sample['queries'][begin:]:
                    for key in ('started_at','observed_at'):
                        query[key] = (timestamp(query[key])+timedelta(milliseconds=pause)).isoformat()
                sample['finished_at'] = record['finished_at'] = sample['queries'][-1]['observed_at']
                sample['elapsed_ms'] += pause
            self.native.accept(snapshot(),self.site,self.registration,record)
        self.assertEqual(self.view()['windows'],[])

    def test_windows_require_current_frame_and_preserve_same_origin_history(self):
        self.native.accept(snapshot(),self.site,self.registration,motion_capture())
        self.site = {**self.site,'source_sha256':'b'*64}
        self.assertEqual(self.view()['status'],'needs_registration')
        self.cache.accept(snapshot(),self.site,locations(),now=NOW)
        self.registration = self.cache.read(MID)
        self.assertEqual(len(self.view()['windows']),2)
        self.registration = deepcopy(self.registration)
        self.registration['native']['origin']['latitude'] = 45.0000001
        self.assertEqual(self.view()['status'],'needs_heading_calibration')
        self.assertEqual(self.view()['windows'],[])
