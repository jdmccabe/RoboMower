"""Map one observed incident only when a qualified stationary pair overlaps its span."""
from datetime import timedelta
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from .activity import ActivityLog
from .fault_episode_map import fault_episode_map
from .map_locations import LocationCache
from .native_telemetry import NativeTelemetry
from .store import Store
from .test_activity import sample
from .test_map_locations import MID, capture as location_capture, site, snapshot
from .test_native_telemetry import capture, change
from .test_satellite_search_map import at


class FaultEpisodeMapTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        store = Store(path/'test.sqlite3')
        self.activity = ActivityLog(store)
        self.native = NativeTelemetry(store)
        self.site = site()
        self.locations = LocationCache(path/'locations')
        self.locations.accept(snapshot(),self.site,location_capture())
        self.registration = self.locations.read(MID)
        self.sequence = 0

    def report(self,seconds,code):
        reported = at(seconds)
        report = {**sample(error_code=code),'mower':snapshot()['mower'],
                  'source_timestamp':int(reported.timestamp()*1000),
                  'observed_at':(reported+timedelta(seconds=2)).isoformat(),
                  'positions':[{'latitude':45.1,'longitude':-90.2}]}
        self.activity.observe(report)

    def pair(self,seconds,x,speed=0,end_x=None,reliable=True):
        record = capture(start_at=at(seconds).isoformat())
        self.sequence += 1
        record['capture_id'] = str(UUID(int=self.sequence))
        for key,point_x in (('pose_before',x),('pose_after',x if end_x is None else end_x)):
            change(record,key,'x',point_x)
            change(record,key,'y',6500)
        for key in ('driver_speed','wheel_left_speed','wheel_right_speed'):
            change(record,key,'speed',speed)
        change(record,'reliable_after','isReliable',reliable)
        self.native.accept(snapshot(),self.site,self.registration,record)

    def view(self,**dates):
        return fault_episode_map(snapshot(),self.site,self.registration,self.activity,self.native,**dates)

    def test_heat_cell_requires_stationary_pose_inside_the_reported_span(self):
        self.report(60,9)
        self.report(120,9)
        self.report(180,0)
        self.report(240,148)
        self.report(300,148)
        self.pair(55,11100)  # Before the trapped report.
        self.pair(80,9100)
        self.pair(100,11100,speed=250)
        self.pair(280,8001)  # Accuracy overlaps the cell edge.
        collision,trapped = self.view()['episodes']
        self.assertEqual(trapped['position']['cell_origin'],[8000,6000])
        self.assertEqual(trapped['location_status'],'stationary_during_report_span')
        self.assertEqual(collision['location_status'],'no_qualified_cell')
        self.assertIsNone(collision['position'])

    def test_conflicting_cells_and_unverified_map_leave_the_episode_visible(self):
        self.report(60,9)
        self.report(120,9)
        self.pair(80,9100)
        self.pair(90,11100)
        view = self.view()
        episode = view['episodes'][0]
        self.assertEqual(episode['location_status'],'conflicting_positions')
        self.assertIsNone(episode['position'])
        self.assertEqual(view['travel']['cells'],[])
        self.site = {**self.site,'source_sha256':'b'*64}
        view = self.view()
        episode = view['episodes'][0]
        self.assertEqual(episode['location_status'],'needs_registration')
        self.assertIsNone(episode['position'])
        self.assertEqual(view['travel']['cells'],[])

    def test_compares_travel_in_placed_fault_cells_for_the_selected_utc_dates(self):
        self.report(60,9)
        self.report(120,9)
        self.report(180,0)
        self.pair(80,9100)
        self.pair(20,7900,speed=600,end_x=8100)
        self.pair(30,8900,speed=600,end_x=9100)
        self.pair(30,8900,speed=600,end_x=9100)  # Overlapping recording.
        self.pair(40,8900,speed=600,end_x=9100,reliable=False)
        self.pair(50,12900,speed=600,end_x=13100)  # Cell has no placed episode.
        self.pair(86_420,8900,speed=600,end_x=9100)

        day = at(60).date()
        view = self.view(from_day=day,through_day=day)
        self.assertEqual(view['episodes'][0]['position']['cell_origin'],[8000,6000])
        self.assertEqual(view['travel'],{'from_day':day.isoformat(),'through_day':day.isoformat(),
            'cells':[{'origin':[8000,6000],'distance_mm':207,'pair_count':2,'entry_count':1}],
            'limit_reached':False})
        self.assertEqual(self.view()['travel']['cells'][0]['distance_mm'],345)

    def test_same_origin_map_edit_keeps_sampled_travel_and_shifted_origin_excludes_it(self):
        self.report(60,9)
        self.report(120,9)
        self.pair(80,9100)
        self.pair(40,8900,speed=600,end_x=9100)
        self.site = {**self.site,'source_sha256':'b'*64}
        self.assertEqual(self.view()['travel']['cells'],[])

        self.locations.accept(snapshot(),self.site,location_capture())
        self.registration = self.locations.read(MID)
        self.assertEqual(self.view()['travel']['cells'][0]['distance_mm'],138)
        self.registration['native']['origin']['longitude'] += .0000001
        self.assertEqual(self.view()['travel']['cells'],[])
