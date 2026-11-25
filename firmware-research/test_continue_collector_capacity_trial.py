"""Check the isolated continuation's preflight and post-boot boundaries."""
import unittest
from unittest.mock import AsyncMock, patch

import continue_collector_capacity_trial as continuation


class CapacityContinuation(unittest.IsolatedAsyncioTestCase):
    async def check(self, *, local=1, trust=0, pin=0, login=0, state=2, restarted=False):
        record = dict(stopped_state=state, active_error=0, driver_owner=0, power_mode=1,
                      pin_required=pin, live_queries=[{}, {}, {'value': 73}],
                      stage_acknowledged=restarted, restart_frame_transmitted=restarted)
        runner = continuation.adapter()
        kernel = runner.make_kernel(record)
        with patch.object(runner.old.accepted, 'fresh_status', new=AsyncMock()), \
             patch.object(runner.access, 'current', new=AsyncMock()), \
             patch.object(kernel.startup, 'admit'), \
             patch.object(runner.access, 'getter', new=AsyncMock(side_effect=[bytes([local]), bytes([trust])])):
            session = type('Session', (), {'service': AsyncMock(return_value=bytes([login]))})()
            await kernel.fresh_status(session, record)
        return record

    async def test_reviewed_local_flag_preserves_service_gate_and_post_boot(self):
        continuation.reviewed()
        staged = (await self.check(login=2))['no_keypad_state_checks'][-1]
        self.assertEqual((staged['local_operator'], staged['trusted_safety_pin'], staged['login_level']), (1, 0, 2))
        post = (await self.check(state=5, restarted=True))['post_boot_auth']
        self.assertEqual(post, dict(local_operator=1, trusted_safety_pin=0, session=0))

    async def test_preflight_requires_stop_and_rejects_trust_or_operator_link(self):
        for changes in ({'state': 5}, {'trust': 1}, {'pin': 1}, {'login': 1}, {'local': 2}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                await self.check(**changes)


if __name__ == '__main__':
    unittest.main(verbosity=2)
