import gzip
import struct
import tempfile
import unittest
from pathlib import Path

import cbor2

from .collector_protocol import encode_file, verify_ack, decode_file
from .collector_store import CollectorProfile, CollectorStore
from .collector_runs import history
from .collector_terrain import _clear_track, _supplement, _steady, _survey, view, direction_summary
from .map_locations import VERSION
from .onboard_frame import frame_id
from .test_collector_delivery import native_file, DEVICE, SERIAL, KEY, MID


def entry(*pairs):
    return {'stable': [dict(heading=h, slope=s) for h, s in pairs]}


class TerrainSurveyTests(unittest.TestCase):
    def test_display_only_estimates_preserve_uncertainty(self):
        work = [[(0,0),(5000,0),(5000,2000),(0,2000)]]
        thin = [[(900,0),(905,0),(905,2000),(900,2000)]]
        self.assertFalse(_clear_track((500,500),(2200,750),work,thin))
        self.assertTrue(_clear_track((500,500),(2200,750),work,[]))
        counts = {(0,0):entry((0,3),(0,3),(0,4),(0,10)), (1,0):entry((0,2),(0,10)),
                  (2,0):dict(stable=[],directions=[dict(slope=6)])}
        grid = _survey(counts,{(i,0) for i in range(4)},work,[])
        extra = _supplement(counts,{(3,0):[dict(slope=5)]},grid)
        self.assertEqual([(p['quality'],p['slope_deg']) for p in extra],
                         [('provisional',6),('consensus',3),('track',5)])
        self.assertEqual(grid['measured'],0)
        self.assertEqual(grid['conflicting'],2)

    def test_direction_wraps_north_and_rejects_conflicting_samples(self):
        value=direction_summary([dict(downhill=359),dict(downhill=1)])
        self.assertEqual(value['bearing_deg'],0);self.assertTrue(value['estimated'])
        self.assertIsNone(direction_summary([dict(downhill=0),dict(downhill=90)]))
        self.assertIsNone(direction_summary([dict(downhill=None)]))
    def test_hour_at_double_rate_with_five_minute_receiver_outage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'survey.db'
            store = CollectorStore(path)
            profiles = {DEVICE: CollectorProfile(MID, SERIAL, KEY)}
            pending = []
            for number in range(120):
                start = number * 12
                doc = cbor2.loads(gzip.decompress(native_file(range(start, start + 12))))
                for i, record in enumerate(doc['recordings'], start):
                    record.update(ms=1000+i*2500, st=100000+i*5//2)
                pending.append(encode_file(DEVICE, SERIAL, number, gzip.compress(cbor2.dumps(doc)), KEY))
                if 50 <= number < 60:
                    continue
                if number == 60:
                    self.assertEqual(len(pending), 11)
                    store = CollectorStore(path)
                for packet in pending:
                    ack, receipt = store.accept(packet, profiles)
                    verify_ack(ack, decode_file(packet, lambda device: KEY), KEY)
                    self.assertEqual(receipt['new_samples'], 12)
                pending.clear()
            result = history(CollectorStore(path, readonly=True), MID, SERIAL, None)
            self.assertEqual(result['delivery']['files_in_window'], 120)
            self.assertEqual(result['boot_sampling']['cadence_pairs'], 1439)
            self.assertEqual(result['boot_sampling']['sequence_gaps'], 0)
            self.assertEqual(result['run_quality']['longest_quality_run_ms'], 1439 * 2500)
            self.assertFalse(result['truncated'])

    def test_turn_speed_slip_clock_and_segment(self):
        a = dict(boot=[1, 1], segment=(1, 0), cycle=1, ms=0, speed=200, x=0, y=0,
                 heading=1790, uncertainty=8, accuracy=35)
        b = dict(a, cycle=2, ms=2500, x=500, heading=-1790)
        self.assertTrue(_steady(a, b))
        self.assertTrue(_steady(a, dict(b, ms=5000, x=1000)))
        for change in [dict(heading=200), dict(speed=290), dict(x=50), dict(ms=0),
                       dict(cycle=4), dict(boot=[2, 1]), dict(segment=(1, 1)), dict(uncertainty=90)]:
            self.assertFalse(_steady(a, dict(b, **change)), change)

    def test_estimates_require_opposite_support_and_respect_exclusions(self):
        work = [[(0, 0), (5000, 0), (5000, 1000), (0, 1000)]]
        tiles = {(i, 0) for i in range(5)}
        observations = {(0, 0): entry((0, 3), (900, 4)), (2, 0): entry((0, 4)),
                        (3, 0): entry((0, 1), (10, 8)), (4, 0): entry()}
        res = _survey(observations, tiles, work, [])
        self.assertEqual([c['quality'] for c in res['cells']], ['cross_heading', 'estimated', 'single'])
        self.assertEqual(res['conflicts'], [[3000, 0]])
        self.assertEqual(res['unscreened'], [[4000, 0]])
        thin = [[(900, 0), (950, 0), (950, 1000), (900, 1000)]]
        self.assertEqual(_survey(observations, tiles, work, thin)['estimated'], 0)
        observations[2, 0] = entry((0, 10))
        self.assertEqual(_survey(observations, tiles, work, [])['estimated'], 0)

    def test_two_and_half_second_delivery_and_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CollectorStore(Path(tmp) / 'survey.db')
            profile = CollectorProfile(MID, SERIAL, KEY)
            for number in (1, 0):  # Delayed earlier batch after a disconnect
                doc = cbor2.loads(gzip.decompress(native_file(range(number*12, number*12+12))))
                for i, row in enumerate(doc['recordings'], number*12):
                    row.update(ms=1000+i*2500, st=100000+i*5//2)
                    values = row['rsp'][0]['a']['s']
                    values[5000<<16|26] = struct.pack('<h', 200)
                    values[5242<<16|5] = struct.pack('<iiihiih', 250+500*i, 500, 0, 900, 15, 25, 8)
                packet = encode_file(DEVICE, SERIAL, number, gzip.compress(cbor2.dumps(doc)), KEY)
                ack, result = store.accept(packet, {DEVICE: profile})
                verify_ack(ack, decode_file(packet, lambda device: KEY), KEY)
                self.assertEqual(result['new_samples'], 12)
                self.assertEqual(store.accept(packet, {DEVICE: profile})[1]['new_samples'], 0)
            site = dict(features=[dict(kind='work_area', shape='polygon', label='Yard',
                                       points=[[0, 0], [12000, 0], [12000, 1000], [0, 1000]])])
            site.update(mower_id=MID, source_sha256='test')
            snapshot = dict(source='cloud', mower=dict(id=MID, serial_number=SERIAL))
            registration = dict(mower_id=MID, serial_number=SERIAL, map_sha256='test',
                calibration=dict(frame='native_east_north_mm_matches_export', geographic_verified=True),
                native=dict(serial_number=SERIAL, version=VERSION, origin=dict(latitude=45, longitude=-100)))
            result = view(snapshot, site, registration, store)
            self.assertEqual(result['samples_used'], 24)
            self.assertEqual(result['survey']['measured'], 12)
            self.assertEqual(result['survey']['areas'][0]['missing'], 0)
            self.assertFalse(result['cutting_credit'])
            calibration=dict(reference_deg=10,zero_deg=[0,0],scale=1,
                direction=dict(frame_id=frame_id(450000000,-1000000000).hex(),heading_sign=-1,
                    heading_reference_deg=90,reference_bearing_deg=0,tilt_sign=1,tilt_reference_deg=0))
            # Use a separate copy with a known north-downhill body vector.
            class DirectionRows:
                def terrain_samples(self,*args):
                    rows=store.terrain_samples(*args)
                    for sample,at in rows:
                        sample['readings']['orientation'].update(roll_tenths=0,pitch_tenths=80)
                        sample['readings']['slope']['tenths']=80
                    return rows
            directed=view(snapshot,site,registration,DirectionRows(),calibration)
            self.assertTrue(directed['downhill_direction_available'])
            self.assertTrue(all(c.get('downhill',{}).get('bearing_deg')==0 for c in directed['survey']['cells']))
