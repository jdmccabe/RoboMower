import struct
import unittest
from unittest.mock import patch

import close_owned_wifi_probe as h
from ble_status import frame
import test_service_login_diagnostic as fixture


class Scope(unittest.TestCase):
    def test_stop_is_unarmed_by_default_and_cannot_repeat(self):
        s=h.CleanupSession(object(),{})
        request=frame(1,b'\0\xaf'+struct.pack('<HHH',5296,19,0))
        with self.assertRaises(RuntimeError):s.prepare_request(request)
        s.stop_armed=True;s.prepare_request(request)
        with self.assertRaises(RuntimeError):s.prepare_request(request)

    def test_connected_idle_cleanup_keeps_all_other_gates(self):
        state=fixture.Lifecycle().snapshot()
        for q in state['queries']:
            if q['name']=='Fota.GetConnectionStatus':next(iter(q['values'].values()))['value']=2
            if q['name']=='TheftProtection.GetStopProtectionEnabled':next(iter(q['values'].values()))['value']=False
        self.assertIs(h.cleanup_admit(state),False)
        for q in state['queries']:
            if q['name']=='Fota.GetState':next(iter(q['values'].values()))['value']=4
        with self.assertRaises(RuntimeError):h.cleanup_admit(state)

    def test_default_is_offline(self):
        with patch.object(h.login.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]),0)


if __name__=='__main__':unittest.main()
