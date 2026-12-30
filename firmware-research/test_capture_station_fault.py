"""Offline checks for the fixed public station diagnostic."""
import asyncio
from datetime import datetime,timezone
import unittest
from unittest.mock import AsyncMock, Mock, patch

import capture_station_fault as station


def answer(value=161, result=0):
    return dict(result=result, values={'error': {'value': value}} if not result else None)


class StationSnapshot(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(name=name) for name in (
            'MowerApp.GetError', 'ChargingStation.GetCsConnected', 'Epos.GetEnabled')]
        self.record = dict(queries=[], complete=False)
        self.save = Mock()

    def collect(self, getter):
        with patch.object(station.asyncio, 'sleep', new=AsyncMock()):
            asyncio.run(station.collect(getter, self.rows, self.record, self.save))

    def test_bounded_rounds_and_optional_unavailable_getter(self):
        getter = AsyncMock(side_effect=lambda row: answer(result=int(row == self.rows[-1])))
        self.collect(getter)
        self.assertTrue(self.record['complete'])
        self.assertEqual([c.args[0] for c in getter.call_args_list],
                         self.rows + [self.rows[0]] + [self.rows[0], self.rows[1], self.rows[0]] * 3)
        self.assertEqual([q['round'] for q in self.record['queries']],
                         [0] * 4 + [1] * 3 + [2] * 3 + [3] * 3)
        self.assertEqual(self.save.call_count, 13)
        self.assertEqual(self.record['queries'][2]['result'], 1)

    def test_changed_fault_stops_before_sensor_reads(self):
        getter = AsyncMock(return_value=answer(0))
        with self.assertRaisesRegex(RuntimeError, 'Native fault changed'):
            self.collect(getter)
        getter.assert_awaited_once_with(self.rows[0])
        self.assertFalse(self.record['complete'])

    def test_changed_fault_at_end_of_round_preserves_partial_results(self):
        getter = AsyncMock(side_effect=[answer(), answer(), answer(), answer(132)])
        with self.assertRaisesRegex(RuntimeError, 'Native fault changed'):
            self.collect(getter)
        self.assertEqual(self.save.call_count, 4)
        self.assertFalse(self.record['complete'])

    def test_series_failure_is_not_retried(self):
        getter = AsyncMock(side_effect=[answer(), answer(result=1)])
        with self.assertRaisesRegex(RuntimeError, 'Unavailable time series'):
            self.collect(getter)
        self.assertEqual(getter.await_count, 2)
        self.assertFalse(self.record['complete'])

    def test_identity_mismatch_closes_before_diagnostic(self):
        session = AsyncMock()
        session.report = dict(queries=[dict(result=0, text=station.native.VERSION),
                                       dict(result=0, value='other')])
        with patch.object(station, 'target', return_value=('expected', 'test')), \
                patch.object(station.native, 'BLEDevice'), \
                patch.object(station.native, 'BleakClient', return_value=AsyncMock()), \
                patch.object(station.native, 'TelemetrySession', return_value=session), \
                patch.object(station.asyncio, 'sleep', new=AsyncMock()):
            with self.assertRaisesRegex(RuntimeError, 'Wrong mower or firmware'):
                asyncio.run(station.read([], self.record, Mock()))
        session.getter.assert_not_called()
        session.close_link.assert_awaited_once()

    @unittest.skipUnless(station.native.MODEL.is_file(), 'Private model unavailable')
    def test_exact_public_model_and_capture_budget(self):
        self.rows = station.schema()
        self.assertEqual(len(self.rows), 60)
        self.assertEqual(self.rows[0]['name'], 'MowerApp.GetError')
        self.assertEqual(len({r['key'] for r in self.rows}), 60)
        for name in ('LoopSystem.GetSignalQuality', 'LoopSystem.GetLoopSignals'):
            self.assertEqual([r['arguments_hex'] for r in self.rows if r['name'] == name],
                             ['00', '01', '02', '03', '04'])
        self.collect(AsyncMock(return_value=answer()))
        self.assertEqual(self.save.call_count, 103)

    def stationary(self, expected=(2,0), fail=None):
        rows=[dict(key=k,name=k) for k in station.STATIONARY]
        record=dict(queries=[],expected=expected,complete=False)
        def reply(row):
            key=row['key']
            sec=2*int(len(record['queries'])>=25)
            inputs={'MowerApp.GetState':{'mowerState':expected[0]},
                    'MowerApp.GetError':{'errorCode':expected[1]},
                    'Driver.GetSpeed':{'speed':0},'blade_rpm':{'speed':0},
                    station.STOP:{'isActivated':True},
                    'SafetySupervisor.GetWheelGateStatus':{'stopButtonActive':True},
                    station.CORRECTIONS[0]:{'isReceivingData':True},
                    station.CORRECTIONS[1]:{'isDataUsed':False},
                    station.CORRECTIONS[2]:{'isDataStreamStable':False},
                    station.PVT:{'unixTime':1700000000+sec,'iTow':12000+1000*sec,'gpsFix':3,
                                 'numSatUsed':15,'longitude':1,'latitude':2}}
            if key==fail and sec==2:
                return dict(name=key,result=1,values=None)
            return dict(name=key,result=0,values={k:dict(value=v) for k,v in inputs.get(key,{}).items()},
                        observed_at=datetime.fromtimestamp(1700000000.5+sec,timezone.utc).isoformat())
        self.record=record
        with patch.object(station.asyncio,'sleep',new=AsyncMock()):
            asyncio.run(station.stationary_reads(AsyncMock(side_effect=reply),rows,record,self.save))
        return record

    def test_stationary_separate_inputs_never_grant_clearance(self):
        for state in ((2,0),(8,161)):
            record=self.stationary(state)
            self.assertEqual(len(record['queries']),50)
            self.assertNotIn('latitude',str(record))
            summary=record['summary']
            self.assertTrue(summary['recent_advancing_gnss'])
            self.assertIsNone(summary['physical_stop'])
            self.assertIsNone(summary['local_fix_time'])
            self.assertIsNone(summary['correction_age'])
            self.assertFalse(summary['clearance_verified'])
            for r in summary['observations']:
                self.assertTrue(r['software_stop'])
                self.assertEqual(r['wheel_blocks'],['stopButtonActive'])
                self.assertEqual(r['corrections'],dict(isReceivingData=True,isDataUsed=False,isDataStreamStable=False))

    def test_timeouts_stale_epochs_and_partial_replies_fail_closed(self):
        for key in ('Driver.GetSpeed','blade_rpm',station.STOP,station.CORRECTIONS[1]):
            with self.assertRaises(RuntimeError):
                self.stationary(fail=key)
            self.assertFalse(self.record['complete'])
            self.assertNotIn('summary',self.record)
        for field,bad in (('unixTime',1699999900),('unixTime',1700000003),('iTow',12000),
                          ('iTow',21000),('gpsFix',0)):
            rows=self.stationary()['queries']
            second=next(q for q in rows if q['round']==1 and q['name']==station.PVT)
            second['values'][field]['value']=bad
            self.assertFalse(station.summarize_stationary(rows)['recent_advancing_gnss'])
        empty=station.summarize_stationary([])
        self.assertIsNone(empty['gnss_epochs_advancing'])
        self.assertIsNone(empty['observations'][0]['software_stop'])
        self.assertIsNone(empty['observations'][0]['wheel_blocks'])
        self.assertFalse(empty['recent_advancing_gnss'])

    def test_advancing_epochs_do_not_resolve_pc_clock_disagreement(self):
        # Redacted historical pair. A forward-moving receiver can still
        # fail the freshness screen. Neither observation dates a local fix.
        rows=[]
        for index,(at,epoch,tow) in enumerate((
            ('2026-11-03T15:11:41.812322+00:00',1793718703,227521000),
            ('2026-11-03T15:11:49.222793+00:00',1793718710,227528000))):
            rows.append(dict(name=station.PVT,round=index,observed_at=at,result=0,
                values=dict(unixTime=dict(value=epoch),iTow=dict(value=tow),gpsFix=dict(value=3))))
        summary=station.summarize_stationary(rows)
        self.assertEqual([p['pc_minus_gnss_ms'] for p in summary['observations']],[-1188,-777])
        self.assertTrue(summary['gnss_epochs_advancing'])
        self.assertFalse(summary['recent_advancing_gnss'])
        self.assertIsNone(summary['local_fix_time'])
        self.assertFalse(summary['clearance_verified'])

    @unittest.skipUnless(station.native.MODEL.is_file(), 'Private model unavailable')
    def test_stationary_schema_matches_public_metadata(self):
        rows=station.schema(True)
        self.assertEqual([r['key'] for r in rows],list(station.STATIONARY))
        self.assertEqual(len(rows),21)
        self.assertEqual([r['operation'] for r in rows[-4:]],[[6358,11],[6358,17],[6358,25],[4950,16]])
        self.assertTrue(all(not r['arguments_hex'] for r in rows if r['key']!='blade_rpm'))


if __name__ == '__main__':
    unittest.main()
