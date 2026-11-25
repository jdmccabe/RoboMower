"""Exercise the observed post-boot gate with fake transport only."""
import unittest
from unittest.mock import AsyncMock, patch

import finish_collector_read_trial as finish


class LocalOperatorState(unittest.IsolatedAsyncioTestCase):
    async def fresh(self, *, local=1, trust=0, pin=0, state=2, login=0):
        record = dict(stopped_state=state, active_error=0, driver_owner=0,
                      power_mode=1, pin_required=pin, live_queries=[{}, {}, {'value': 82}])
        kernel = finish.make_kernel(record)
        with patch.object(finish.trial.old.accepted, 'fresh_status', new=AsyncMock()), \
             patch.object(finish.trial.access, 'current', new=AsyncMock()), \
             patch.object(kernel.startup, 'admit'), \
             patch.object(finish.trial.access, 'getter', new=AsyncMock(side_effect=[bytes([local]), bytes([trust])])):
            session = type('Session', (), {'service': AsyncMock(return_value=bytes([login]))})()
            await kernel.fresh_status(session, record)
        return record['no_keypad_state_checks'][-1]

    async def test_owner_keypad_after_boot_is_recorded_for_completion(self):
        status = await self.fresh()
        self.assertEqual(status['local_operator'], 1)
        self.assertEqual(status['trusted_safety_pin'], 0)
        self.assertEqual(status['login_level'], 0)
        self.assertEqual((await self.fresh(login=2))['login_level'], 2)

    async def test_other_state_and_authentication_gates_still_apply(self):
        for changes in ({'trust': 1}, {'pin': 1}, {'state': 5}, {'login': 1}, {'local': 2}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                await self.fresh(**changes)

    async def test_completion_transport_refuses_stage_and_restart(self):
        kernel = finish.make_kernel({}, finishing=True)
        session = kernel.PassiveSession(None, {})
        for op in ((4842, 1), (4562, 0)):
            with self.subTest(op=op), self.assertRaisesRegex(RuntimeError, 'Completion cannot stage or restart'):
                session.prepare_request(finish.trial.frame(0, b'\0\xaf' + finish.struct.pack('<HHH', *op, 0)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
