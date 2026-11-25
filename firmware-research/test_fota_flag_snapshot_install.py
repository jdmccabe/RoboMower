"""Apply inherited fixed-pair gates to these exact bytes; no hardware."""
import importlib.util
from pathlib import Path
import unittest

import fota_flag_snapshot_install as host

spec = importlib.util.spec_from_file_location('_fota_flag_host_fixture', Path(__file__).with_name('test_paused_wifi_service_install.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
fixture.host = host
fixture.fixture.host = host
AdapterTests, PinFreeTests, AdmissionTests = fixture.AdapterTests, fixture.PinFreeTests, fixture.AdmissionTests


class StartupTests(unittest.TestCase):
    def test_known_startup_classifier_is_bound_without_old_claims(self):
        kernel = host.adapter().make_kernel({})
        self.assertIs(kernel.config_cycle.classify, host.startup_review.classify)
        self.assertFalse(kernel.config_cycle.accepted({'kind':'UNEXPLAINED_STARTUP_SEQUENCE'}))
        self.assertTrue(kernel.config_cycle.accepted({'kind':host.startup_review.KIND}))
        self.assertEqual(kernel.claim('diagnostic').parent, host.PRIVATE)
        self.assertNotEqual(host.PRIVATE, host.frozen.PRIVATE)


if __name__ == '__main__':
    unittest.main(verbosity=2)
