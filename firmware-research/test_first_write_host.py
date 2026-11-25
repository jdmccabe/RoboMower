"""Host gates: no unintended USB execution; independently reject false success."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import first_write_host as host


class HostTests(unittest.TestCase):
    def test_default_never_opens_usb_or_programmer(self):
        with patch.object(host, "validate_preparation", return_value=({}, {})), \
             patch.object(host, "probe_inventory") as usb, patch.object(host.subprocess, "Popen") as native, \
             redirect_stdout(io.StringIO()):
            self.assertEqual(host.main([]), 0)
            usb.assert_not_called(); native.assert_not_called()

    def test_execution_requires_fresh_readiness(self):
        with patch.object(host, "validate_preparation", return_value=({}, {})), \
             patch.object(host, "probe_inventory") as usb, patch.object(host.subprocess, "Popen") as native:
            with self.assertRaisesRegex(ValueError, "fresh owner"):
                host.main(["--execute"])
            usb.assert_not_called(); native.assert_not_called()

    def test_failed_preparation_stops_before_usb(self):
        with patch.object(host, "validate_preparation", side_effect=ValueError("corruption")), \
             patch.object(host, "probe_inventory") as usb, patch.object(host.subprocess, "Popen") as native:
            with self.assertRaises(ValueError): host.main(["--execute", "--owner-ready"])
            usb.assert_not_called(); native.assert_not_called()

    def test_plan_rejects_changed_source_or_tool(self):
        prepared = {"mode": "fixed-random-diagnostic-cycle",
                    "files": {name: "0" * 64 for name in host.PINNED_FILES},
                    "artifact_manifest_sha256": "0" * 64}
        root = host.ROOT / "unit-temp"; root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as temporary:
            self.assertEqual(Path(temporary).resolve().parent, root.resolve())
            plan = Path(temporary) / "plan.json"; plan.write_text(json.dumps(prepared))
            with self.assertRaisesRegex(ValueError, "source/tool changed"):
                host.validate_preparation(plan)

    def test_tcl_paths_cannot_add_commands(self):
        command = host.command(host.ROOT / "space $literal; [literal]", "cycle")
        self.assertIn("{", command[-1]); self.assertIn("$literal; [literal]}", command[-1])
        for name in ["bad}path", "bad{path", "bad\npath"]:
            with self.assertRaises(ValueError): host.tcl_path(host.ROOT / name)
        with self.assertRaises(ValueError): host.command(host.ROOT, "mass-erase")

    def test_only_recorded_probe_and_its_winusb_interface_accepted(self):
        root = {"id": r"USB\VID_2E8A&PID_000C\E664B012CF6C1E37", "status": "OK", "service": "usbccgp", "parent": ""}
        child = {"id": r"USB\VID_2E8A&PID_000C&MI_00\child", "status": "OK", "service": "WinUSB", "parent": root["id"]}
        host.validate_inventory([root, child])
        for changed in [dict(child, parent="another probe"), dict(child, service="usbser"),
                        dict(child, id=child["id"].replace("MI_00", "MI_02")), dict(child, status="Error")]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                host.validate_inventory([root, changed])
        with self.assertRaises(ValueError): host.validate_inventory([child])

    def test_success_requires_all_full_images_markers_and_sequence(self):
        run = host.ROOT / "offline-02/normal"
        log = (host.ROOT / "offline-02/test-log.txt").read_text()
        normal = log[:log.index("OFFLINE_WRITE_TEST_PASS normal")]
        checks = host.verify_result(run, "cycle", normal)
        self.assertEqual(len(checks), 10)
        self.assertEqual(checks["original-after-boot.bin"], host.ORIGINAL_SHA)
        for bad in [normal.replace("FIRST_WRITE_TEST_COMPLETE", ""),
                    normal + "\nFIRST_WRITE_TEST_COMPLETE\n", normal + "\nRESTORE_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED\n",
                    normal.replace("candidate ERASE_AND_WRITE_SECTOR 6", "candidate ERASE_AND_WRITE_SECTOR 5"),
                    normal.replace("CONTROLLED_RESET 1 init", "CONTROLLED_RESET 1 halt")]:
            with self.subTest(bad=bad[-80:]), self.assertRaises(ValueError):
                host.verify_result(run, "cycle", bad)

    def test_native_success_text_cannot_hide_corrupt_readback(self):
        run = host.ROOT / "offline-02/normal"
        log = (host.ROOT / "offline-02/test-log.txt").read_text().split("OFFLINE_WRITE_TEST_PASS normal")[0]
        real_sha = host.sha
        def corrupted(path):
            return "0" * 64 if Path(path).name == "original-after-boot.bin" else real_sha(path)
        with patch.object(host, "sha", side_effect=corrupted):
            with self.assertRaisesRegex(ValueError, "Full readback mismatch"):
                host.verify_result(run, "cycle", log)


if __name__ == "__main__": unittest.main()
