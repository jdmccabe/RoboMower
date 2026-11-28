import unittest
from decode_logging_socket_inventory import decode

def line(values):return 'raw-time/12/I/RoboMowerSlots.c/1/'+''.join('^'+str(v) for v in values)

class DecodeChecks(unittest.TestCase):
    def test_roles_requested_reported_tls_and_ownership_are_separate(self):
        row=decode(line((12,262,0x01010100,0x01010101,0x01010101,4,2)))
        self.assertEqual((row['socket'],row['backend'],row['phase']),(6,3,'after_retry'))
        self.assertEqual((row['tls_reported'],row['tls_requested']),(1,0))
        self.assertEqual((row['state_reported'],row['state_raw']),(0,2))
        self.assertIsNone(row['independently_usable_for_logging'])
        self.assertFalse(row['atomic_snapshot'])

    def test_unknown_raw_flags_are_preserved_without_claiming_usability(self):
        row=decode(line((120,0,0xffffffff,0xffffffff,0,255<<16,0xffffffff)))
        self.assertEqual(row['tls_reported'],255)
        self.assertEqual(row['state_raw'],0xffffffff)
        self.assertIsNone(row['independently_usable_for_logging'])

    def test_invalid_schema_bounds_and_nonmarkers(self):
        self.assertIsNone(decode('unrelated'))
        for values in ((0,0,0,0,0,0,0),(36,0,0,0,0,0,0),(12,8,0,0,0,0,0),
                       (12,512,0,0,0,0,0),(12,0,0,0,4,0,0),(12,0,0,0,0,0x1000000,0)):
            with self.assertRaises(ValueError):decode(line(values))

if __name__=='__main__':unittest.main(verbosity=2)
