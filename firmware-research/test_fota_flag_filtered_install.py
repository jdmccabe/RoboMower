"""Exact pair, filtered reads, inherited guards and default stay isolated."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

import fota_flag_filtered_install as host

spec=importlib.util.spec_from_file_location('_fota_flag_filtered_fixture',Path(__file__).with_name('test_paused_wifi_filtered_restore.py'))
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
fixture.host=host
Restore=fixture.Restore


class DefaultAndPrecheck(unittest.TestCase):
    def test_both_log_phases_filtered_without_native_lease_by_default(self):
        kernel=host.adapter().make_kernel({})
        self.assertIs(kernel.PassiveSession.list_files,host.FastLogSession.list_files)
        self.assertIs(kernel.startup.StartupSession.read_file,host.FastLogSession.read_file)
        with patch.object(host.install,'NativeOperationGate',side_effect=AssertionError('No hardware')):
            self.assertEqual(host.main([]),0)


if __name__=='__main__':unittest.main(verbosity=2)
