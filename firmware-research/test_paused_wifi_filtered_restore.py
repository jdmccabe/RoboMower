"""Restore adapter preserves firmware writes and all fresh admission gates."""
import unittest
from unittest.mock import AsyncMock,patch

import paused_wifi_filtered_restore as host
from ble_status import frame
import struct


class Restore(unittest.IsolatedAsyncioTestCase):
    def test_exact_restore_is_admitted_by_the_existing_sender(self):
        runner=host.adapter();record={};kernel=runner.make_kernel(record)
        spec=runner.bundle('restore',signed=True);session=kernel.PassiveSession(None,spec)
        packet=frame(1,b'\0\xaf'+struct.pack('<HHH',4842,1,196)+spec['name'].encode().ljust(196,b'\0'))
        session.prepare_request(packet)
        self.assertEqual(record['outgoing_rpc_counts']['4842/1'],1)
        self.assertEqual((spec['before_sha'],spec['after_sha']),(host.install.DIAG_SHA,host.install.BASE_SHA))
        self.assertIs(kernel.startup.StartupSession.list_files,host.FastLogSession.list_files)
        self.assertIs(kernel.config_cycle,host.standby)

    async def test_pin_helpers_remain_disabled(self):
        kernel=host.adapter().make_kernel({});session=kernel.PassiveSession(None,{})
        with self.assertRaisesRegex(RuntimeError,'disabled'):await session.request()
        with self.assertRaisesRegex(RuntimeError,'disabled'):await session.check()

    async def test_fresh_paused_admission_still_rejects_operating_and_driver(self):
        runner=host.adapter();record={};kernel=runner.make_kernel(record)
        async def fresh(session,current):
            current.update(live_queries=[{'result':0,'text':'40.16_Main-App-P21NA_112.3'},
                          {'result':0,'value':123456789}]+[{'result':0,'value':v} for v in (70,1,0,0,0)],
                          stopped_state=6,active_error=0,driver_owner=1,pin_required=0,power_mode=1)
        with patch.object(runner.old.accepted,'fresh_status',side_effect=fresh),patch.object(runner.access,'current',new=AsyncMock()):
            with self.assertRaisesRegex(RuntimeError,'released driver'):await kernel.fresh_status(None,record)


if __name__ == '__main__':unittest.main(verbosity=2)
