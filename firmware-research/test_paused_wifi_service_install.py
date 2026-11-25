"""Inherited fixed-pair/PIN guards plus real Paused admission without retagging."""
from contextlib import ExitStack
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import paused_wifi_service_install as host

spec = importlib.util.spec_from_file_location('_paused_installer_host_checks', Path(__file__).with_name('test_stock_wifi_service_install.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
fixture.host = host
AdapterTests, PinFreeTests = fixture.AdapterTests, fixture.PinFreeTests


class AdmissionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.runner = host.adapter()
        self.record = {}
        self.kernel = self.runner.make_kernel(self.record)
        self.current = dict(stopped_state=5, active_error=0, driver_owner=0, pin_required=0, power_mode=1)
        self.queries = [{'name':'node_version','result':0,'text':'40.16_Main-App-P21NA_112.3'},
                        {'name':'serial','result':0,'value':123456789}]+[
                            {'result':0,'value':v} for v in (84,1,0,0,0)]
        self.local, self.trust = b'\1', b'\0'
        self.session = Mock(service=AsyncMock(return_value=b'\2'), report={})
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        async def old_fresh(session, record): record['live_queries'] = self.queries
        async def current(session, record): record.update(self.current)
        async def getter(session, major, minor): return self.local if minor == 12 else self.trust
        self.stack.enter_context(patch.object(self.runner.old.accepted,'fresh_status',side_effect=old_fresh))
        self.stack.enter_context(patch.object(self.runner.access,'current',side_effect=current))
        self.stack.enter_context(patch.object(self.runner.access,'getter',side_effect=getter))

    async def test_actual_paused_and_stopped_values_are_preserved(self):
        for state in (2,5):
            self.current['stopped_state'] = state
            await self.kernel.fresh_status(self.session,self.record)
            self.assertEqual(self.record['stopped_state'],state)
            self.assertEqual(self.record['no_keypad_state_checks'][-1]['native_mower_state'],state)
            self.assertEqual(self.record['no_keypad_state_checks'][-1]['local_operator'],1)

    async def test_driver_error_pin_power_trust_and_role_gates_remain(self):
        original = dict(self.current)
        for key,bad in (('stopped_state',6),('driver_owner',1),('active_error',3),('pin_required',1),('power_mode',0)):
            self.current = original | {key:bad}
            with self.subTest(key=key), self.assertRaisesRegex(RuntimeError,'released driver'):
                await self.kernel.fresh_status(self.session,self.record)
        self.current = original
        for local,trust,login in ((b'\2',b'\0',b'\2'),(b'\1',b'\1',b'\2'),(b'\1',b'\0',b'\1'),(b'\1',b'\0',b'\3')):
            self.local,self.trust = local,trust
            self.session.service.return_value = login
            with self.assertRaisesRegex(RuntimeError,'public/service'):
                await self.kernel.fresh_status(self.session,self.record)

    async def test_post_boot_uses_the_existing_paused_retirement_gate(self):
        self.record.update(stage_acknowledged=True,restart_frame_transmitted=True)
        self.session.service.return_value = b'\0'
        await self.kernel.fresh_status(self.session,self.record)
        self.assertEqual(self.record['stopped_state'],5)
        self.assertEqual(self.record['post_boot_auth'],{'local_operator':1,'trusted_safety_pin':0,'session':0})
        self.assertNotIn('no_keypad_state_checks',self.record)

    async def test_upload_admits_paused_before_image_check_but_rejects_driver_or_operating(self):
        class ReachedImage(Exception): pass
        async def linked(client, record):
            record['live_queries'] = self.queries
            return self.session
        self.session.service.return_value = b'\0'
        client = Mock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        self.stack.enter_context(patch.object(self.runner,'BleakClient',return_value=client))
        self.stack.enter_context(patch.object(self.runner,'bundle',return_value={'files':{}}))
        self.stack.enter_context(patch.object(self.runner.access,'linked',side_effect=linked))
        image = self.stack.enter_context(patch.object(self.runner.access,'image_check',side_effect=ReachedImage))
        self.stack.enter_context(patch.object(self.runner.old.accepted.startup,'close',new=AsyncMock()))
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as temporary:
            for state,driver,allowed in ((2,0,True),(5,0,True),(5,1,False),(6,0,False)):
                image.reset_mock()
                self.current.update(stopped_state=state,driver_owner=driver)
                record = {}
                expected = ReachedImage if allowed else RuntimeError
                with self.subTest(state=state,driver=driver), self.assertRaises(expected):
                    await self.runner.upload(Path(temporary),record)
                self.assertEqual(image.await_count,1 if allowed else 0)
                self.assertEqual(record['stopped_state'],state)
                self.assertNotIn('service_authentication_started',record)


if __name__ == '__main__':
    unittest.main(verbosity=2)
