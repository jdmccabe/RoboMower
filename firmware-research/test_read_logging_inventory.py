import struct
import unittest
from unittest.mock import patch

import read_logging_inventory as h
from ble_status import frame


class Inventory(unittest.TestCase):
    def test_only_fixed_read_arguments_reach_transport(self):
        s=h.InventorySession(object(),{})
        for op,raw in [((5090,4),b'\3'),((4804,2),next(iter(h.policy.settings.READ_ARGUMENTS)))]:
            s.prepare_request(frame(1,b'\0\xaf'+struct.pack('<HHH',*op,len(raw))+raw))
        for op,raw in [((5090,4),b'\xff'),((5412,7),bytes(4)),((4804,2),bytes(12)),((5090,3),bytes(103))]:
            with self.assertRaises(RuntimeError):s.prepare_request(frame(1,b'\0\xaf'+struct.pack('<HHH',*op,len(raw))+raw))

    def test_default_never_opens_a_radio(self):
        with patch.object(h.login.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]),0)


if __name__=='__main__':unittest.main(verbosity=2)
