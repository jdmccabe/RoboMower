"""Inherited fixed-pair guards plus exact reader/filter/startup bindings."""
import importlib.util
from pathlib import Path
import unittest

import native_autofota_install as host

spec = importlib.util.spec_from_file_location('_native_autofota_host_fixture', Path(__file__).with_name('test_paused_wifi_service_install.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
fixture.host = host
fixture.fixture.host = host
AdapterTests, PinFreeTests, AdmissionTests = fixture.AdapterTests, fixture.PinFreeTests, fixture.AdmissionTests


class Binding(unittest.TestCase):
    def test_delivery_has_the_qualified_budget_and_actual_ack_observer(self):
        runner = host.adapter()
        self.assertIs(runner.delivery.template, host.observed_delivery)
        self.assertIn(600, runner.file_job.__code__.co_consts)
        self.assertNotIn(240, runner.file_job.__code__.co_consts)

    def test_exact_new_names_directions_signatures_and_separate_claims(self):
        runner = host.adapter()
        for mode in ('diagnostic', 'restore'):
            selected = runner.bundle(mode, signed=True)
            self.assertEqual(selected['name'], host.SPECS[mode][0])
            self.assertEqual(selected['before_sha'], host.SPECS[mode][2])
            self.assertEqual(selected['after_sha'], host.SPECS[mode][3])
            self.assertEqual(runner.claim(mode).parent, host.PRIVATE)
            self.assertNotEqual(runner.claim(mode), host.frozen.adapter().claim(mode))

    def test_startup_and_both_log_readers_are_bound_without_accepting_unknown(self):
        kernel = host.adapter().make_kernel({})
        self.assertIs(kernel.config_cycle.classify, host.startup_review.classify)
        self.assertFalse(kernel.config_cycle.accepted({'kind': 'UNEXPLAINED_STARTUP_SEQUENCE'}))
        self.assertIs(kernel.PassiveSession.list_files, host.FastLogSession.list_files)
        self.assertIs(kernel.startup.StartupSession.read_file, host.FastLogSession.read_file)

    def test_execute_binds_the_bounded_reader_without_replacing_stage_pipeline(self):
        kernel = host.adapter().make_kernel({})
        self.assertEqual(kernel.execute.__name__, 'fixed_execute')
        self.assertEqual(kernel.activate_once.__name__, 'activate_once')
        self.assertEqual(kernel.verify_and_retire.__name__, 'verify_and_retire')


if __name__ == '__main__':
    unittest.main(verbosity=2)
