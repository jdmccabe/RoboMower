from datetime import timedelta
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from .activity import ActivityLog
from .map_locations import LocationCache, timestamp
from .native_telemetry import NativeTelemetry
from .satellite_search_map import satellite_search_map
from .store import Store
from .test_activity import sample
from .test_map_locations import MID, STAMP, capture as location_capture, site, snapshot
from .test_native_telemetry import capture, change


def at(seconds):
    return timestamp(STAMP) + timedelta(seconds=seconds)


def search_report(start, elapsed, lag=5):
    reported = at(start + elapsed)
    observation = sample(inactive_reason='SEARCHING_FOR_SATELLITES')
    return {**observation, 'mower': snapshot()['mower'], 'source_timestamp': int(reported.timestamp()*1000),
            'observed_at': (reported+timedelta(seconds=lag)).isoformat()}


class SatelliteSearchMapTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name)
        store = Store(path/'test.sqlite3')
        self.activity = ActivityLog(store)
        self.native = NativeTelemetry(store)
        self.locations = LocationCache(path/'locations')
        self.site = site()
        self.locations.accept(snapshot(), self.site, location_capture())
        self.registration = self.locations.read(MID)
        self.sequence = 0

    def saved_position(self, seconds, x=9100, y=6500, accuracy=40, reliable=True):
        record = capture(start_at=at(seconds).isoformat())
        self.sequence += 1
        record['capture_id'] = str(UUID(int=self.sequence))
        for query in ('pose_before', 'pose_after'):
            change(record, query, 'x', x)
            change(record, query, 'y', y)
        change(record, 'pose_after', 'accuracyXY', accuracy)
        change(record, 'reliable_after', 'isReliable', reliable)
        self.native.accept(snapshot(), self.site, self.registration, record)

    def saved_move(self, seconds, before, after, speed=600, reliable=True):
        record = capture(start_at=at(seconds).isoformat())
        self.sequence += 1
        record['capture_id'] = str(UUID(int=self.sequence))
        for query,(x,y) in (('pose_before',before),('pose_after',after)):
            change(record, query, 'x', x)
            change(record, query, 'y', y)
        for query in ('driver_speed','wheel_left_speed','wheel_right_speed'):
            change(record, query, 'speed', speed)
        change(record, 'reliable_after', 'isReliable', reliable)
        self.native.accept(snapshot(), self.site, self.registration, record)

    def episode(self, start, lag=5, source='cloud', mower=MID):
        for elapsed in range(0, 661, 60):
            report = search_report(start, elapsed, lag)
            self.activity.observe({**report, 'source': source, 'mower': {**report['mower'], 'id': mower}})
        ended = search_report(start, 700, lag)
        ended['status']['inactive_reason'] = 'NONE'
        self.activity.observe({**ended, 'source': source, 'mower': {**ended['mower'], 'id': mower}})

    def view(self, **filters):
        return satellite_search_map(snapshot(), self.site, self.registration, self.activity, self.native, **filters)

    def test_uses_latest_qualified_prior_read_and_one_cell_per_episode(self):
        self.saved_position(42, x=8500)
        self.saved_position(45, accuracy=50)
        self.saved_position(50, accuracy=501)
        self.saved_position(55, reliable=False)
        self.saved_position(61, x=11000)  # After the first vendor report but before the PC sees it.
        self.episode(60)
        episodes = self.view()['episodes']
        self.assertEqual(len(episodes), 1)
        self.assertEqual(episodes[0]['duration_seconds'], 660)
        fix = episodes[0]['prior_position']
        self.assertEqual(fix['point'], [9100,6500])
        self.assertEqual(fix['accuracy_mm'], 50)
        self.assertEqual(fix['cell_origin'], [8000,6000])
        self.assertEqual(fix['age_seconds'], (at(60)-timestamp(fix['read_at'])).total_seconds())

    def test_keeps_ambiguous_cell_unbinned_and_rejects_stale_or_skewed_matches(self):
        self.saved_position(50, x=-2001)
        self.episode(60)
        self.episode(840)
        self.saved_position(1590)
        self.episode(1600, lag=181)
        clock, stale, edge = self.view()['episodes']
        self.assertEqual(clock['location_status'], 'unmatched_report_time')
        self.assertEqual(stale['location_status'], 'no_recent_position')
        self.assertIsNone(clock['prior_position'])
        self.assertIsNone(stale['prior_position'])
        self.assertEqual(edge['prior_position']['point'], [-2001,6500])
        self.assertIsNone(edge['prior_position']['cell_origin'])

    def test_requires_registration_and_preserves_same_origin_history_after_an_edit(self):
        self.saved_move(45,(8900,6500),(9100,6500))
        self.episode(60)
        self.site = {**self.site, 'source_sha256': 'b'*64}
        needs_registration = self.view()
        self.assertEqual(needs_registration['status'], 'needs_registration')
        self.assertIsNone(needs_registration['episodes'][0]['prior_position'])
        self.assertEqual(needs_registration['travel']['cells'],[])
        self.locations.accept(snapshot(), self.site, location_capture())
        self.registration = self.locations.read(MID)
        self.assertEqual(self.view()['episodes'][0]['prior_position']['point'], [9100,6500])
        self.assertEqual(self.view()['travel']['cells'][0]['distance_mm'],138)
        self.registration['native']['origin']['longitude'] = 12.0000001
        self.assertIsNone(self.view()['episodes'][0]['prior_position'])
        self.assertEqual(self.view()['travel']['cells'],[])

    def test_uses_matching_workspace_and_ignores_undated_cloud_coordinates(self):
        self.episode(50, source='demo')
        self.episode(100, mower='different-mower')
        self.episode(200)
        episodes = self.view()['episodes']
        self.assertEqual(len(episodes), 1)
        self.assertIsNone(episodes[0]['prior_position'])

    def test_newest_nearby_position_read_can_supply_the_prior_reference(self):
        self.episode(10)
        prior = self.view()['episodes'][0]['prior_position']
        self.assertEqual(prior['point'], [9000,6000])
        self.assertEqual(prior['read_at'], STAMP)
        self.assertEqual(prior['source'], 'nearby_position')

    def test_counts_one_lower_bound_pair_and_marks_only_the_supported_episode(self):
        self.saved_move(45,(8500,6500),(8700,6500))
        self.saved_move(45,(8500,6500),(8700,6500))
        self.episode(60)
        self.saved_position(825)
        self.episode(840)
        view = self.view()
        self.assertEqual(view['travel']['cells'],[{'origin':[8000,6000],'distance_mm':138,'pair_count':1,'entry_count':0}])
        self.assertTrue(view['episodes'][1]['prior_position']['travel_supported'])
        self.assertFalse(view['episodes'][0]['prior_position']['travel_supported'])

    def test_credits_only_the_confirmed_end_cells_and_bounds_a_possible_detour(self):
        self.saved_move(10,(-2160,6500),(-1840,6500))
        self.saved_move(20,(8100,6500),(8100,6800),speed=-600)
        cells = self.view()['travel']['cells']
        self.assertEqual(cells,[{'origin':[-4000,6000],'distance_mm':129,'pair_count':1,'entry_count':0},
                                {'origin':[-2000,6000],'distance_mm':129,'pair_count':1,'entry_count':1},
                                {'origin':[8000,6000],'distance_mm':138,'pair_count':1,'entry_count':0}])

    def test_stopped_ambiguous_unreliable_and_implausible_pairs_do_not_fill_travel_gaps(self):
        self.saved_position(5, x=-7000)
        self.saved_position(15, x=13000)
        self.saved_move(20,(8500,6500),(8700,6500),speed=0)
        self.saved_move(30,(7999,6500),(8200,6500))
        self.saved_move(40,(8500,6500),(8700,6500),reliable=False)
        self.saved_move(50,(8500,6500),(11000,6500))
        self.assertEqual(self.view()['travel']['cells'],[])

    def test_travel_utc_date_window_keeps_only_qualified_pairs_for_that_day(self):
        day = at(0).date()
        self.saved_move(10,(8500,6500),(8700,6500))
        self.saved_move(86410,(10500,6500),(10700,6500))
        travel = self.view(from_day=day,through_day=day)['travel']
        self.assertEqual(travel['from_day'],day.isoformat())
        self.assertEqual(travel['through_day'],day.isoformat())
        self.assertEqual([cell['origin'] for cell in travel['cells']],[[8000,6000]])


if __name__ == '__main__':
    unittest.main()
