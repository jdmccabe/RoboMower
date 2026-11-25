import unittest
from unittest.mock import patch

import logging_owner_restore as h


class Restore(unittest.TestCase):
    def test_exact_review_identity_and_cleanup_required(self):
        accepted = dict(current_image_sha256=h.execution.install.DIAG_SHA,
                        stage_retirement_acknowledged=True, final_login_level='00')
        with patch.object(h.reviewed, 'accepted', return_value=accepted):
            h.require_review()
            with self.assertRaises(RuntimeError):
                h.require_review('connected-passive')
        for change in (dict(current_image_sha256='0'*64), dict(stage_retirement_acknowledged=False), dict(final_login_level='02')):
            with patch.object(h.reviewed, 'accepted', return_value={**accepted, **change}):
                with self.assertRaises(RuntimeError):
                    h.require_review()

    def test_default_has_no_hardware_and_adapts_only_the_diagnostic_prerequisite(self):
        with patch.object(h.host, 'main', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)
        runner, kernel = h.adapter(h.host.PRIVATE, dict(mode='restore'))
        self.assertIs(kernel.require_diagnostic, h.require_review)
        spec = runner.bundle('restore', signed=True)
        self.assertEqual(spec['before_sha'], h.execution.install.DIAG_SHA)
        self.assertEqual(spec['after_sha'], h.execution.install.BASE_SHA)
        self.assertIn('last_closed_login_level', kernel.startup.close.__code__.co_consts)


if __name__ == '__main__':
    unittest.main()
