import unittest
from unittest.mock import patch

import logging_tls_connection as h


class Binding(unittest.TestCase):
    def test_default_never_contacts_hardware_and_before_is_the_fixed_current_image(self):
        with patch.object(h.scope, 'execute', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)
        image = h.scope.workers.patch.build(h.scope.workers.before.read_bytes())
        self.assertEqual(h.sha256(image).hexdigest(), '96456a9008ca0c3cd5671cec80e01f01df8e160c3ea88eb766f1e391f0b52a0c')
        self.assertNotEqual(h.scope.PRIVATE, h.scope.connection.PRIVATE)
        self.assertEqual(h.scope.ORIGINAL, h.scope.provision.profile.build_config())

    def test_witness_cannot_admit_the_old_candidate_or_a_failed_receipt(self):
        with patch.object(h.installed, 'preparation', side_effect=RuntimeError('Unqualified')):
            with self.assertRaisesRegex(RuntimeError, 'Unqualified'):
                h.witness()
        self.assertIn('SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED', h.witness.__code__.co_consts)
        self.assertIn('last_closed_login_level', h.witness.__code__.co_consts)
        # Reuse the untouched TLS program/CAS/cleanup implementation; the only
        # changed live input is the independently verified corrected image.
        self.assertEqual(h.scope.PROGRAMS, {m: h.scope.profile.build_config(m) for m in h.scope.profile.MODES})


if __name__ == '__main__':
    unittest.main()
