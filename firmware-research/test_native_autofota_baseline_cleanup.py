"""Only fixed baseline evidence and one owned invalidation can pass."""
from datetime import datetime, timezone, timedelta
import struct
import unittest
from unittest.mock import patch

from ble_status import frame
import native_autofota_baseline_cleanup as host


class Cleanup(unittest.TestCase):
    def test_default_is_offline_and_keeps_startup_unaccepted(self):
        with patch.object(host.install, 'NativeOperationGate', side_effect=AssertionError('Native I/O')):
            self.assertEqual(host.main([]), 0)
        self.assertEqual(host.reviewed()['after_sha'], host.install.BASE_SHA)

    def test_changed_owned_result_or_baseline_read_is_refused(self):
        for name in ('FAILED_SHA', 'READ_SHA'):
            with self.subTest(name=name), patch.object(host, name, '0'*64):
                with self.assertRaisesRegex(RuntimeError, 'Preserved restore'):
                    host.reviewed()

    def test_stage_restart_files_settings_and_endpoint_writes_are_blocked(self):
        class Parent:
            def prepare_request(self, packet):
                raise AssertionError('Unsafe operation reached transport')

        session = host.cleanup_session(Parent, {}, lambda: None)()
        for op in ((4842, 1), (4562, 0), (4826, 2), (4826, 4), (4826, 5), (5296, 4), (4804, 3)):
            packet = frame(1, b'\0\xaf'+struct.pack('<HHH', *op, 0))
            with self.subTest(op=op), self.assertRaisesRegex(RuntimeError, 'cleanup scope'):
                session.prepare_request(packet)

    def test_clear_requires_arming_and_cannot_be_replayed(self):
        class Parent:
            def prepare_request(self, packet):
                return packet

        record = {}
        session = host.cleanup_session(Parent, record, lambda: None)()
        packet = frame(1, b'\0\xaf'+struct.pack('<HHH', 4842, 2, 0))
        with self.assertRaisesRegex(RuntimeError, 'unarmed'):
            session.prepare_request(packet)
        record['invalidation_armed'] = True
        self.assertEqual(session.prepare_request(packet), packet)
        with self.assertRaisesRegex(RuntimeError, 'already have been sent'):
            session.prepare_request(packet)

    def test_low_or_stale_battery_is_refused(self):
        good = dict(live_queries=[{}, {}, {'value': 35}], battery_percent=35,
                    power_measurement_utc=datetime.now(timezone.utc).isoformat())
        host.admit_power(good)
        for changes in ({'battery_percent': 24}, {'live_queries': [{}, {}, {'value': 24}]},
                        {'power_measurement_utc': (datetime.now(timezone.utc)-timedelta(seconds=31)).isoformat()}):
            with self.subTest(changes=changes), self.assertRaisesRegex(RuntimeError, 'Fresh battery'):
                host.admit_power(good | changes)

    def test_live_entry_requires_the_physical_screen_report(self):
        with patch.object(host.install, 'NativeOperationGate', side_effect=AssertionError('Native I/O')):
            with self.assertRaisesRegex(RuntimeError, 'Fresh responsive-screen'):
                host.main(['--execute'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
