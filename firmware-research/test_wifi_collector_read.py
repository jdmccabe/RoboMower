from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

import wifi_collector_read as h
from ble_status import frame
import test_service_login_diagnostic as fixture


class Scope(unittest.TestCase):
    def test_owned_connecting_cleanup_keeps_original_snapshot_and_other_gates(self):
        state=fixture.Lifecycle().snapshot()
        for q in state['queries']:
            if q['name']=='Fota.GetConnectionStatus':q['values']['status']['value']=1
            if q['name']=='TheftProtection.GetStopProtectionEnabled':q['values']['StopProtectionEnabled']['value']=False
        self.assertIs(h.cleanup_snapshot_admit(state),False)
        self.assertEqual(next(q for q in state['queries'] if q['name']=='Fota.GetConnectionStatus')['values']['status']['value'],1)
        for q in state['queries']:
            if q['name']=='Fota.GetState':q['values']['state']['value']=4
        with self.assertRaises(RuntimeError):h.cleanup_snapshot_admit(state)

    def test_owned_cleanup_rejects_unknown_or_wrong_role(self):
        state=fixture.Lifecycle().snapshot()
        for q in state['queries']:
            if q['name']=='TheftProtection.GetStopProtectionEnabled':q['values']['StopProtectionEnabled']['value']=False
        with self.assertRaises(RuntimeError):h.cleanup_snapshot_admit(state,2)
        for q in state['queries']:
            if q['name']=='Fota.GetConnectionStatus':q['values']['status']['value']=3
        with self.assertRaises(RuntimeError):h.cleanup_snapshot_admit(state)

    def test_exact_current_reference_has_five_verified_samples(self):
        self.assertEqual(h.reference(),{'path':h.NAME,'bytes':325,'sha256':h.DIGEST,'samples':5})

    def test_unarmed_or_repeated_stop_is_rejected(self):
        s=h.ClosingConnection(object(),b'192.168.50.10'.ljust(100,b'\0')+struct.pack('<H',59747))
        request=frame(1,b'\0\xaf'+struct.pack('<HHH',5296,19,0))
        with self.assertRaises(RuntimeError):s.prepare_request(request)
        s.stop_armed=True;s.prepare_request(request)
        with self.assertRaises(RuntimeError):s.prepare_request(request)


class Cleanup(unittest.IsolatedAsyncioTestCase):
    async def test_busy_state_refuses_stop_but_still_logs_out_once(self):
        with tempfile.TemporaryDirectory() as d:
            s=h.ClosingConnection(object(),b'192.168.50.10'.ljust(100,b'\0')+struct.pack('<H',59747))
            s.counts[((5296,8),b'')]=1;s.owned_cleanup=(Path(d),{},lambda:None)
            with patch.object(h,'status_snapshot',return_value={}),patch.object(h,'admit',side_effect=RuntimeError('Busy')), \
                 patch.object(h.parent,'service',new_callable=AsyncMock,return_value=b'') as logout, \
                 patch.object(h.StopMethod,'stop_once',new_callable=AsyncMock) as stop:
                with self.assertRaisesRegex(RuntimeError,'Busy'):await s.service(4664,15)
            stop.assert_not_awaited();logout.assert_awaited_once_with(4664,15,b'')


if __name__=='__main__':unittest.main()
