"""Rebind the fake native peer to the exact corrected image; no mower traffic."""
from pathlib import Path
import types
import unittest

import native_autofota_connection as host

path = Path(__file__).with_name('test_paused_wifi_connection.py')
source = path.read_text()
assert source.count('from paused_wifi_service_connection import protocol') == 2
source = source.replace('from paused_wifi_service_connection import protocol', 'from native_autofota_connection import protocol')
fixture = types.ModuleType('_native_autofota_link_checks')
fixture.__file__ = str(path)
exec(compile(source, str(path)+'[native-getter-image]', 'exec'), fixture.__dict__)
SessionScopeTests, TransactionTests = fixture.SessionScopeTests, fixture.TransactionTests
PausedIdentityTests, BudgetTests = fixture.PausedIdentityTests, fixture.BudgetTests


class Binding(unittest.TestCase):
    def test_exact_image_and_existing_policy_are_bound_with_no_default_hardware(self):
        self.assertEqual(host.protocol.IMAGE_SHA, host.install.DIAG_SHA)
        self.assertIs(host.protocol.patch, host.patch)
        self.assertIs(host.host.ScopedFirewall, host.ExistingPythonAllowance)
        self.assertIs(host.host.verify, host.protocol.verify)
        self.assertNotEqual(host.host.PRIVATE, host.install.PRIVATE)
        self.assertEqual(host.main([]), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
