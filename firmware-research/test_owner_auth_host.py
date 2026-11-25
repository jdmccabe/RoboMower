"""Verify transport host decisions against the native mock run's real files."""
from pathlib import Path
import os
import unittest
from unittest.mock import patch

import owner_auth_host as host


class HostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capture_root = Path(os.environ["OWNER_AUTH_CONTROLLER_TEST_RUN"])
        cls.log = (cls.capture_root / "openocd.log").read_text()

    def phase_log(self, case):
        end = self.log.index("OFFLINE_OWNER_AUTH_CONTROLLER_PASS " + case)
        prior = self.log.rfind("OFFLINE_OWNER_AUTH_CONTROLLER_PASS ", 0, end)
        start = self.log.index("\n", prior) + 1 if prior >= 0 else 0
        return self.log[start:end]

    def test_offline_default_never_touches_usb(self):
        with patch.object(host, "validate_preparation", return_value={}), patch.object(host.proven, "probe_inventory", side_effect=AssertionError("USB access")):
            self.assertEqual(host.main([]), 0)

    def test_execute_requires_owner_ready(self):
        with patch.object(host, "validate_preparation", return_value={}), patch.object(host.proven, "probe_inventory", side_effect=AssertionError("USB access")):
            with self.assertRaises(ValueError):
                host.main(["--execute"])

    def test_install_and_restore_readbacks_are_accepted(self):
        for case, mode in (("install_success", "install"), ("restore_footer_erased", "restore"), ("restore_partial", "restore")):
            with self.subTest(case=case):
                self.assertTrue(host.verify_result(self.capture_root / case, mode, self.phase_log(case)))

    def test_extra_sector_write_is_rejected(self):
        log = self.phase_log("install_success") + "\ncandidate ERASE_AND_WRITE_SECTOR 0\n"
        with self.assertRaises(ValueError):
            host.verify_result(self.capture_root / "install_success", "install", log)

    def test_missing_boot_or_debug_evidence_is_rejected(self):
        for marker in ("candidate APPLICATION_STARTED", "OWNER_AUTH_DEBUG_SETTINGS_RESTORED"):
            log = self.phase_log("install_success").replace(marker, "")
            with self.assertRaises(ValueError):
                host.verify_result(self.capture_root / "install_success", "install", log)

    def test_corrupt_readback_is_rejected(self):
        # This native fault-injection case contains a deliberately wrong dump.
        log = self.phase_log("install_success")
        with self.assertRaises((ValueError, FileNotFoundError)):
            host.verify_result(self.capture_root / "postboot_mismatch", "install", log)

    def test_restore_required_marker_is_rejected(self):
        log = self.phase_log("install_success") + "\nRESTORE_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED\n"
        with self.assertRaises(ValueError):
            host.verify_result(self.capture_root / "install_success", "install", log)

    def test_unknown_operation_is_rejected(self):
        with self.assertRaises(ValueError):
            host.command(self.capture_root, "arbitrary")


if __name__ == "__main__":
    unittest.main(verbosity=2)
