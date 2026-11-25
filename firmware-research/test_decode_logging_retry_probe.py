import unittest
from decode_logging_retry_probe import decode

class DecodeChecks(unittest.TestCase):
    def test_marker_retains_raw_time_and_decodes_blockers_without_inferring_delivery(self):
        x=decode('2026-11-24T12:18:42.000/42/D/RoboMowerNet.c/1/^12^1^16777217^16842753^257^515^1')
        self.assertEqual(x['blocked_by'],['foreign_lease','logger_lease','tls_on_or_unknown'])
        self.assertEqual(x['ownership']['logger'],1);self.assertEqual(x['ownership']['foreign'],1)
        self.assertEqual(x['flags']['tls'],1);self.assertTrue(x['external_available']);self.assertFalse(x['atomic_snapshot'])

    def test_unrelated_line_and_unknown_external_are_not_false_success(self):
        self.assertIsNone(decode('2026-11-24T00:00:00/1/D/Other.c/1/^1'))
        x=decode('clock-untrusted/42/D/RoboMowerNet.c/1/^24^0^16777217^4278255617^50331648^512^4294967295')
        self.assertIsNone(x['external_available']);self.assertEqual(x['flags']['tls'],255)

    def test_malformed_truncated_and_out_of_scope_rows_are_rejected(self):
        for args in ('^12^0','^13^0^0^0^0^0^0','^12^2^0^0^0^0^0','^12^0^0^0^0^1024^0','^12^0^0^0^0^0^2'):
            with self.assertRaises(ValueError):decode('native/1/D/RoboMowerNet.c/1/'+args)

if __name__=='__main__':unittest.main()
