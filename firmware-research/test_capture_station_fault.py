"""Offline checks for the fixed public station diagnostic."""
import asyncio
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


if __name__ == '__main__':
    unittest.main()
