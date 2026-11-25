"""Read-only telemetry charts retain source and timing boundaries."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from .collector_history import save_log
from .main import create_app
from .map_locations import LocationError, VERSION, decode_capture
from .onboard_protocol import COUNTERS_UNCERTAIN, encode_batch, encode_record
from .onboard_store import DeviceProfile, OnboardStore
from .service import CompanionService
from .store import Store
from .telemetry_history import read_telemetry_history
from .test_epos_status import quality_capture, set_quality
from .test_map_location_service import Client
from .test_native_telemetry import capture
from .test_onboard_protocol import DEVICE, KEY, SESSION


PATH = '/api/telemetry-history'
TARGET = {'expected_mower_id':'location-fixture', 'expected_source':'cloud'}


class TelemetryHistoryTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'private/test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'data.sqlite3')
        self.service = CompanionService(self.store, Client)
        self.addCleanup(self.service.close)
        self.service.connect('fixture','fixture')
        self.snapshot = self.service.snapshot
        self.serial = self.snapshot['mower']['serial_number']
        self.service.client.mower = self.unexpected_read

    def unexpected_read(self, *_):
        self.fail('A saved chart contacted the cloud')

    def read(self, client, view, **params):
        response = client.get(PATH, params={**TARGET,'view':view,**params})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def test_battery_gaps_stale_reports_and_zero_are_preserved(self):
        start = datetime(2026,11,10,tzinfo=timezone.utc)
        def append(seconds, battery, report_seconds, connected=True):
            receipt = start + timedelta(seconds=seconds)
            vendor = start + timedelta(seconds=report_seconds)
            self.store.append({**self.snapshot,'observed_at':receipt.isoformat(),
                'source_timestamp':int(vendor.timestamp()*1000),'connected':connected,'battery_percent':battery})

        append(1,0,0)
        append(61,25,60)
        append(121,25,60)
        append(301,45,300)
        append(501,52,500)
        append(561,None,560)
        append(621,60,620,False)
        with TestClient(create_app(self.service)) as client:
            doc = self.read(client,'battery')
            self.assertEqual(doc['clock'],'pc_receipt')
            points = doc['series'][0]['points']
            self.assertEqual([p['value'] for p in points],[0,25,25,45,52,None,60])
            self.assertEqual([p['quality'] for p in points],['recorded','recorded','limited','recorded','recorded','missing','limited'])
            self.assertEqual([p['break_before'] for p in points],[True,False,True,True,True,True,True])
            self.assertNotIn('positions',str(doc))
            self.assertEqual(client.get(PATH,params={**TARGET,'view':'battery','expected_mower_id':'other'}).status_code,400)
            client.post('/api/demo')
            self.assertEqual(client.get(PATH,params={**TARGET,'view':'battery'}).status_code,400)

    def test_collector_resets_and_counter_gaps_keep_distinct_points(self):
        def sample(tick, seq, roll):
            return {'ms_raw':tick,'sc_raw':seq,'roll_deg':roll,'pitch_deg':1,'slope_deg':2}
        log = {'source':'verified_wifi_file_copy','main_version':VERSION,'raw_ms_span':None,
            'native_sequence_counter_present':True,'counter_or_clock_breaks':[{'record':2,'kind':'sequence_gap_or_reset'},
                {'record':3,'kind':'millisecond_clock_reset_or_wrap'}],
            'samples':[sample(100,0,0),sample(110,1,1),sample(140,4,None),sample(20,5,-1),sample(30,6,2)]}
        save_log(self.store,self.serial,'a'*64,log)
        save_log(self.store,int(self.serial)+1,'b'*64,log)
        unnumbered = {**log,'raw_ms_span':5000,'native_sequence_counter_present':False,'counter_or_clock_breaks':[],
                      'samples':[sample(20,None,1),sample(5020,None,2)]}
        save_log(self.store,self.serial,'c'*64,unnumbered)
        with TestClient(create_app(self.service)) as client:
            doc = self.read(client,'collector',file_sha256='a'*64)
            self.assertEqual(doc['clock'],'record_order')
            self.assertEqual([f['sha256'] for f in doc['files']],['c'*64,'a'*64])
            roll = next(s for s in doc['series'] if s['key']=='roll')
            self.assertEqual([p['x'] for p in roll['points']],[1,2,3,4,5])
            self.assertEqual([p['raw_time_ms'] for p in roll['points']],[100,110,140,20,30])
            self.assertEqual([p['break_before'] for p in roll['points']],[True,False,True,True,False])
            self.assertIsNone(roll['points'][2]['value'])
            latest = self.read(client,'collector')
            self.assertEqual(latest['clock'],'native_elapsed')
            self.assertEqual([p['x'] for p in latest['series'][0]['points']],[0,5000])
            self.assertTrue(all(p['break_before'] for p in latest['series'][0]['points']))
            self.assertEqual(client.get(PATH,params={**TARGET,'view':'collector','file_sha256':'b'*64}).status_code,400)

    def test_nearby_values_use_their_getter_receipts_and_separate_captures(self):
        first = capture(sample_count=2)
        for sample in first['samples']:
            ready = next(row for row in sample['queries'] if row['key']=='imu_ready')
            ready['values']['isReady']['value'] = True
        missing = next(row for row in first['samples'][1]['queries'] if row['key']=='orientation')
        missing.update(result=1,values=None)
        second = capture(start_at='2026-11-10T12:00:00Z')
        second['capture_id'] = 'c3525a1d-c1aa-4c44-9eec-7f8c12000002'
        decoded = self.service.native_telemetry.accept(self.snapshot,None,None,first)
        self.service.native_telemetry.accept(self.snapshot,None,None,second)
        with TestClient(create_app(self.service)) as client:
            doc = self.read(client,'nearby')
            series = {s['key']:s['points'] for s in doc['series']}
            self.assertEqual(doc['clock'],'getter_receipt')
            roll, blade = series['roll'], series['blade_rpm']
            exact = decoded['samples'][0]['read_windows']['orientation']['observed_at']
            self.assertEqual(roll[0]['x'],int(datetime.fromisoformat(exact).timestamp()*1000))
            self.assertEqual(roll[0]['value'],-12.3)
            self.assertIsNone(roll[1]['value'])
            self.assertEqual(roll[2]['quality'],'limited')
            self.assertEqual([p['value'] for p in blade],[0,0,0])
            self.assertEqual([p['break_before'] for p in blade],[True,False,True])
            self.assertNotEqual(roll[0]['x'],blade[0]['x'])
            self.assertEqual(series['position_accuracy'][0]['value'],31)
            self.assertIn('left_wheel',series)
            self.assertNotIn('satellite_count',series)

    def test_epos_archive_preserves_per_getter_times_gaps_and_mower_identity(self):
        start=datetime(2026,11,10,tzinfo=timezone.utc)
        after=start+timedelta(seconds=30)
        archive=self.store.path.parent/'locations'
        archive.mkdir()
        self.service.vault.forget()

        def save(at, record):
            record['finished_at']=(at+timedelta(seconds=5)).isoformat()
            path=archive/at.strftime('locations-%Y%m%dT%H%M%S%fZ.json')
            path.write_text(json.dumps(record),encoding='utf-8')

        def receipt(record,name,at):
            row=next(row for row in record['quality_queries'] if row['name']==name)
            row['observed_at']=at.isoformat()

        earlier=start-timedelta(seconds=30)
        legacy=quality_capture(earlier.isoformat())
        legacy['identity']['serial_number']=self.serial
        new_getters={'Epos.GetAvailable','Epos.GetEnabled','Gnss.GetPvtData'}
        legacy['quality_queries']=[row for row in legacy['quality_queries'] if row['name'] not in new_getters]
        set_quality(legacy,'Gnss.GetNumSatUsed','numSatUsed',7)
        set_quality(legacy,'ReferenceStation.GetSignalQuality','signalQuality',1)
        set_quality(legacy,'GnssRtk.GetRtkSolution','solution',0)
        with self.assertRaises(LocationError):
            decode_capture(legacy,self.serial)
        save(earlier,legacy)

        first=quality_capture(start.isoformat())
        first['identity']['serial_number']=self.serial
        receipt(first,'Gnss.GetNumSatUsed',start+timedelta(seconds=1))
        receipt(first,'ReferenceStation.GetSignalQuality',start+timedelta(seconds=2))
        set_quality(first,'Gnss.GetNumSatUsed','numSatUsed',0)
        set_quality(first,'EposService.GetSignalQuality','signalQuality',None)
        save(start,first)

        second=quality_capture(after.isoformat())
        second['identity']['serial_number']=self.serial
        set_quality(second,'Gnss.GetNumSatUsed','numSatUsed',None)
        set_quality(second,'GnssRtk.GetRtkSolution','solution',2)
        set_quality(second,'ReferenceStation.GetSignalQuality','signalQuality',255)
        set_quality(second,'EposService.GetConnectionStatus','connectionStatus',3)
        receipt(second,'EposService.GetConnectionStatus',after+timedelta(seconds=60))
        save(after,second)

        other=after+timedelta(seconds=20)
        record=quality_capture(other.isoformat())
        record['identity']['serial_number']=self.serial+1
        save(other,record)
        unsupported=other+timedelta(seconds=20)
        record=quality_capture(unsupported.isoformat())
        record['identity'].update(serial_number=self.serial,version='unverified')
        save(unsupported,record)
        damaged=unsupported+timedelta(seconds=20)
        (archive/damaged.strftime('locations-%Y%m%dT%H%M%S%fZ.json')).write_text('{',encoding='utf-8')
        partial=quality_capture(damaged.isoformat())
        partial['identity']['serial_number']=self.serial
        partial['quality_queries'].pop()
        save(damaged+timedelta(seconds=10),partial)

        original_client=self.service.client
        def read_after_reconnect(*args,**kwargs):
            original_client.close()
            self.service.client=Client()
            return read_telemetry_history(*args,**kwargs)

        with TestClient(create_app(self.service)) as client, patch(
            'app.server.service.read_telemetry_history',side_effect=read_after_reconnect
        ):
            doc=self.read(client,'epos')
            self.assertEqual(doc['clock'],'getter_receipt')
            channels={entry['key']:entry for entry in doc['series']}
            gps=channels['gps_satellites']['points']
            signal=channels['reference_signal']['points']
            self.assertEqual([sample['value'] for sample in gps],[7,0,None])
            self.assertEqual(gps[1]['x'],int(start.timestamp()*1000)+1000)
            self.assertEqual(signal[1]['x'],int(start.timestamp()*1000)+2000)
            self.assertEqual([sample['value'] for sample in signal],[1,75,None])
            self.assertEqual(channels['cloud_signal']['points'][1]['quality'],'missing')
            self.assertTrue(all(point['break_before'] for entry in channels.values() for point in entry['points']))
            rtk=channels['rtk_solution']
            self.assertEqual([rtk['states'][str(sample['value'])] for sample in rtk['points']],['no_fix','float','fix'])
            accuracy=channels['gps_accuracy']['points']
            self.assertIsNone(accuracy[0]['value'])
            self.assertIsNone(accuracy[0]['receiver_fix_time_ms'])
            position=accuracy[1]
            self.assertEqual(position['value'],2500)
            self.assertEqual(position['receiver_fix_time_ms'],int(start.timestamp()*1000))
            connection=channels['cloud_connection']['points'][2]
            self.assertEqual((connection['value'],connection['quality'],connection['x']),
                             (3,'limited',int(after.timestamp()*1000)+5000))
            self.assertNotIn('latitude',str(doc))
            self.assertNotIn('serial_number',str(doc))
            with patch('app.server.telemetry_history.EPOS_CAPTURE_LIMIT',1):
                recent=self.read(client,'epos')
                self.assertTrue(recent['truncated'])
                self.assertEqual(len(recent['series'][0]['points']),1)
            self.assertEqual(client.get(PATH,params={**TARGET,'view':'epos','file_sha256':'a'*64}).status_code,400)
            self.assertEqual(client.get(PATH,params={**TARGET,'view':'epos','expected_mower_id':'other'}).status_code,400)
            client.post('/api/demo')
            self.assertEqual(client.get(PATH,params={'view':'epos','expected_source':'demo','expected_mower_id':'example-mower'}).status_code,400)

    def test_onboard_chart_separates_boots_missing_sequences_and_pc_receipts(self):
        receiver = OnboardStore(self.service.onboard_telemetry.path)
        other_device, other_boot = b'x'*16, b'b'*16
        profiles = {DEVICE:DeviceProfile(TARGET['expected_mower_id'],KEY),other_device:DeviceProfile('other',KEY)}
        base = 2**53+401
        rows = [encode_record(sequence=seq,monotonic_ms=base+tick,roll_tenths=roll,wheel_left_mm_s=wheel)
                for seq,tick,roll,wheel in ((0,0,0,0),(1,1000,15,-200),(4,4000,-20,400),(5,4000,25,420))]
        receiver.accept(encode_batch(DEVICE,SESSION,rows[:2],8,1,KEY,flags=COUNTERS_UNCERTAIN),profiles)
        receiver.accept(encode_batch(DEVICE,SESSION,rows[2:],8,1,KEY),profiles)
        receiver.accept(encode_batch(DEVICE,other_boot,[encode_record(sequence=0,monotonic_ms=10)],1,0,KEY),profiles)
        receiver.accept(encode_batch(other_device,SESSION,[encode_record(sequence=0,monotonic_ms=10)],1,0,KEY),profiles)
        first_receipt = next(row['first_received_at'] for row in receiver.iterate(TARGET['expected_mower_id'])
                             if row['session_id']==SESSION.hex())
        boot = (DEVICE+SESSION).hex()
        with TestClient(create_app(self.service)) as client:
            doc = self.read(client,'onboard',boot_session=boot)
            self.assertEqual(doc['clock'],'boot_elapsed')
            self.assertEqual(doc['boot_session'],boot)
            self.assertEqual({s['id'] for s in doc['boot_sessions']},{boot,(DEVICE+other_boot).hex()})
            points = {s['key']:s['points'] for s in doc['series']}
            roll = points['roll']
            self.assertEqual([p['x'] for p in roll],[0,1000,4000,4000])
            self.assertEqual([p['value'] for p in roll],[0,1.5,-2,2.5])
            self.assertEqual([p['break_before'] for p in roll],[True,False,True,True])
            self.assertEqual([p['sequence'] for p in roll],['0','1','4','5'])
            self.assertEqual(roll[2]['missing_sequences_before'],'2')
            self.assertEqual(roll[0]['boot_tick_ms'],str(base))
            self.assertEqual(roll[0]['first_received_at'],first_receipt)
            self.assertEqual([p['value'] for p in points['left_wheel']],[0,-200,400,420])
            self.assertEqual(doc['boot_info'],{'source_next_lower_bound':'8','source_lost_lower_bound':'1',
                'unreceived_tail':'2','counter_uncertainty_seen':True})
            self.assertEqual(roll[0]['first_received_at'],roll[1]['first_received_at'])
            self.assertEqual(doc['boot_sampling'],{'adjacent_pairs':3,'cadence_pairs':1,
                'median_interval_ms':1000,'slowest_interval_ms':1000,'longest_run_ms':1000,
                'sequence_gaps':1,'unreceived_sequences':'2','clock_breaks':1,
                'pause_count':0,'longest_pause_ms':None,'pause_threshold_ms':180_000})
            self.assertNotIn('raw_record_hex',str(doc))
            self.assertNotIn('x_mm',str(doc))
            self.assertEqual(client.get(PATH,params={**TARGET,'view':'onboard','boot_session':(other_device+SESSION).hex()}).status_code,400)
            self.assertEqual(client.get(PATH,params={**TARGET,'view':'battery','boot_session':boot}).status_code,400)
            restarted = self.read(client,'onboard',boot_session=(DEVICE+other_boot).hex())['boot_sampling']
            self.assertEqual(restarted['adjacent_pairs'],0)
            self.assertIsNone(restarted['median_interval_ms'])
            self.assertEqual(restarted['clock_breaks'],0)
            delayed = [encode_record(sequence=seq,monotonic_ms=base+seq*1000) for seq in (2,3)]
            receiver.accept(encode_batch(DEVICE,SESSION,delayed,8,1,KEY),profiles)
            refreshed = self.read(client,'onboard',boot_session=boot)
            refreshed_roll = next(s['points'] for s in refreshed['series'] if s['key']=='roll')
            self.assertEqual([p['sequence'] for p in refreshed_roll],['0','1','2','3','4','5'])
            self.assertTrue(all('missing_sequences_before' not in p for p in refreshed_roll))
            self.assertEqual(refreshed['boot_info']['source_lost_lower_bound'],'1')
            self.assertEqual(refreshed['boot_sampling']['unreceived_sequences'],'0')
            self.assertEqual(refreshed['boot_sampling']['cadence_pairs'],4)
            self.assertEqual(refreshed['boot_sampling']['longest_run_ms'],4000)
            client.post('/api/demo')
            self.assertEqual(client.get(PATH,params={**TARGET,'view':'onboard'}).status_code,400)

    def test_onboard_sampling_excludes_pauses_and_keeps_fractional_median(self):
        receiver = OnboardStore(self.service.onboard_telemetry.path)
        profiles = {DEVICE:DeviceProfile(TARGET['expected_mower_id'],KEY)}
        ticks = (1000,1500,2001,182001,362002,363002)
        rows = [encode_record(sequence=seq,monotonic_ms=tick) for seq,tick in enumerate(ticks)]
        receiver.accept(encode_batch(DEVICE,SESSION,rows,len(rows),0,KEY),profiles)
        with TestClient(create_app(self.service)) as client:
            doc = self.read(client,'onboard')
        self.assertEqual(doc['boot_sampling'],{'adjacent_pairs':5,'cadence_pairs':4,
            'median_interval_ms':750.5,'slowest_interval_ms':180_000,'longest_run_ms':181_001,
            'sequence_gaps':0,'unreceived_sequences':'0','clock_breaks':0,
            'pause_count':1,'longest_pause_ms':'180001','pause_threshold_ms':180_000})
        self.assertEqual([p['break_before'] for p in doc['series'][0]['points']],
                         [True,False,False,False,True,False])

    def test_onboard_chart_bounds_recent_rows_and_handles_unrepresentable_clock_range(self):
        receiver = OnboardStore(self.service.onboard_telemetry.path)
        profiles = {DEVICE:DeviceProfile(TARGET['expected_mower_id'],KEY)}
        for seq,tick in ((0,10),(4,20),(5,2**53+21)):
            record = encode_record(sequence=seq,monotonic_ms=tick,wheel_right_mm_s=seq)
            receiver.accept(encode_batch(DEVICE,SESSION,[record],seq+1,0,KEY),profiles)
        with patch('app.server.telemetry_history.ONBOARD_RECORD_LIMIT',2), TestClient(create_app(self.service)) as client:
            doc = self.read(client,'onboard')
            self.assertTrue(doc['truncated'])
            self.assertEqual(doc['clock'],'boot_record_order')
            points = next(s['points'] for s in doc['series'] if s['key']=='right_wheel')
            self.assertEqual([p['x'] for p in points],[1,2])
            self.assertEqual([p['sequence'] for p in points],['4','5'])
            self.assertEqual(points[0]['missing_sequences_before'],'3')
            self.assertEqual(points[1]['boot_tick_ms'],str(2**53+21))
            self.assertTrue(points[1]['break_before'])
            self.assertEqual(doc['boot_sampling'],{'adjacent_pairs':1,'cadence_pairs':0,
                'median_interval_ms':None,'slowest_interval_ms':None,'longest_run_ms':None,
                'sequence_gaps':0,'unreceived_sequences':'0','clock_breaks':0,
                'pause_count':1,'longest_pause_ms':str(2**53+1),'pause_threshold_ms':180_000})

    def test_onboard_chart_reading_empty_archive_does_not_create_receiver_storage(self):
        path = self.service.onboard_telemetry.path
        with TestClient(create_app(self.service)) as client:
            doc = self.read(client,'onboard')
            self.assertEqual(doc['boot_sessions'],[])
            self.assertEqual(doc['series'],[])
            self.assertIsNone(doc['boot_session'])
            self.assertIsNone(doc['boot_sampling'])
            self.assertFalse(path.exists())
