import unittest
from unittest.mock import AsyncMock

import logging_collector_restart as h


def snapshot(battery, *, role=0):
    return {'queries': [dict(name='Battery.GetBatteryLevel', result=0,
                            values={'batteryLevel': {'value': battery}})],
            'unchanged_role_fixture': role}


class StartupWait(unittest.IsolatedAsyncioTestCase):
    async def test_only_zero_waits_and_every_real_snapshot_is_retained(self):
        initial, ready = snapshot(0), snapshot(35)
        get = AsyncMock(side_effect=[initial, ready])
        sleep = AsyncMock()
        record = {}
        result = await h.wait_startup_snapshot(None, record, lambda: None, snapshot=get, sleep=sleep, clock=lambda: 0)
        self.assertIs(result, ready)
        self.assertEqual(record['startup_readiness_samples'], [initial, ready])
        sleep.assert_awaited_once_with(2)

    async def test_below_floor_and_other_state_fields_are_returned_unchanged_to_original_gate(self):
        for battery in (1, 24, 25, 100):
            raw = snapshot(battery, role=2)
            sleep = AsyncMock(side_effect=AssertionError('Must not wait'))
            result = await h.wait_startup_snapshot(None, {}, lambda: None, snapshot=AsyncMock(return_value=raw), sleep=sleep)
            self.assertIs(result, raw)
            self.assertEqual(result['unchanged_role_fixture'], 2)
        self.assertIn('admit_after', h.control.observe_once.__code__.co_names)

    async def test_zero_cannot_wait_forever_or_admit_an_action(self):
        get = AsyncMock(return_value=snapshot(0))
        with self.assertRaisesRegex(RuntimeError, 'remained zero'):
            await h.wait_startup_snapshot(None, {}, lambda: None, snapshot=get, sleep=AsyncMock(), clock=lambda: 0)
        self.assertEqual(get.await_count, 12)

    async def test_refused_or_invalid_battery_is_not_treated_as_initialization(self):
        for value in (-1, 101, True):
            with self.assertRaises(RuntimeError):
                await h.wait_startup_snapshot(None, {}, lambda: None, snapshot=AsyncMock(return_value=snapshot(value)))
