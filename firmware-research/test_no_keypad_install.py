"""Admission, isolation and one-shot checks for the no-PIN fixed-pair adapter."""
from datetime import datetime, timezone
import tempfile
from pathlib import Path
import struct
import unittest
from unittest.mock import AsyncMock, patch

from ble_status import frame
import no_keypad_install as host
import test_verified_wireless_worker as original_tests


class Admission(unittest.TestCase):
    def test_default_and_missing_readiness_never_access_hardware(self):
        with patch.object(host, 'existing_qualification'), patch.object(host.accepted, 'no_debugger', side_effect=AssertionError('hardware')):
            self.assertEqual(host.main([]), 0)
            for flags in ([], ['--owner-ready'], ['--owner-ready', '--assembled-safe-space']):
                with self.assertRaises(RuntimeError):
                    host.main(['--execute'] + flags)

    def test_new_claims_do_not_reuse_or_change_original_claims(self):
        before = host.accepted.claim('diagnostic', 'detached').read_bytes()
        self.assertNotEqual(host.claim('diagnostic'), host.accepted.claim('diagnostic', 'detached'))
        with tempfile.TemporaryDirectory(dir=host.package.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)):
            host.claim('diagnostic').write_text('new-trial')
            self.assertFalse(host.claim('restore').exists())
            with self.assertRaises(FileExistsError):
                host.claim('diagnostic').open('x')
        self.assertEqual(host.accepted.claim('diagnostic', 'detached').read_bytes(), before)

    def test_adapter_keeps_original_module_globals_and_signed_bytes(self):
        scanner, startup, session = host.accepted.BleakScanner, host.accepted.startup, host.accepted.PassiveSession
        kernel = host.make_kernel({})
        self.assertIs(host.accepted.BleakScanner, scanner)
        self.assertIs(host.accepted.startup, startup)
        self.assertIs(host.accepted.PassiveSession, session)
        self.assertIsNot(kernel.startup, startup)
        self.assertIs(kernel.package, host.package)
        self.assertEqual(kernel.package.bundle('diagnostic', signed=True)['after_sha'], host.package.DIAG_SHA)

    def test_rpc_audit_rejects_pin_motion_settings_and_file_writes(self):
        record = {}
        for op in ((4664, 4), (5296, 4), (5296, 8), (4826, 5), (4736, 0), (4586, 0)):
            with self.assertRaises(RuntimeError):
                host.audit_request(frame(7, b'\0\xaf' + struct.pack('<HHH', *op, 0)), record)
        for op in ((4664, 0), (4664, 10), (4842, 1), (4562, 0), (5826, 1)):
            host.audit_request(frame(7, b'\0\xaf' + struct.pack('<HHH', *op, 0)), record)
        self.assertEqual(sum(record['outgoing_rpc_counts'].values()), 5)


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_inherited_secret_operator_paths_are_disabled(self):
        kernel = host.make_kernel({})
        for cls in (kernel.PassiveSession, kernel.startup.StartupSession):
            for method in ('request', 'check'):
                with self.assertRaises(RuntimeError):
                    await getattr(cls, method)(object(), 4664, 4)

    async def test_known_address_connection_and_typed_fresh_pin_gates(self):
        record = {}
        kernel = host.make_kernel(record)
        device = await kernel.BleakScanner.find_device_by_address(host.accepted.ADDRESS)
        self.assertEqual(device.address, host.accepted.ADDRESS)
        with self.assertRaises(RuntimeError):
            await kernel.BleakScanner.find_device_by_address('00:00:00:00:00:00')
        session = type('Session', (), {'service': AsyncMock(return_value=b'\2')})()
        async def current(_session, r):
            r.update(stopped_state=2, active_error=0, driver_owner=0, pin_required=0, power_mode=1,
                     live_queries=original_tests.queries(), power_measurement_utc=datetime.now(timezone.utc).isoformat())
        with patch.object(kernel.startup, 'keep_awake', new=AsyncMock()), \
             patch.object(host.access, 'current', new=current), \
             patch.object(host.access, 'getter', new=AsyncMock(return_value=b'\0')):
            # The original fresh-status reader is exercised with exact framed replies.
            index = 0
            async def exchange(request, predicate):
                nonlocal index
                item = original_tests.queries()[index]
                index += 1
                major, minor = struct.unpack_from('<HH', request, 12)
                body = item['text'].encode() + b'\0' if 'text' in item else struct.pack('<I', item['value'])
                return frame(7, b'\1\xaf' + struct.pack('<HHBH', major, minor, 0, len(body)) + body)
            session.channel, session.exchange = 7, exchange
            await kernel.fresh_status(session, record)
            self.assertEqual(record['no_keypad_state_checks'][-1]['login_level'], 2)
            index = 0
            with patch.object(host.access, 'getter', new=AsyncMock(return_value=b'\1')):
                with self.assertRaises(RuntimeError):
                    await kernel.fresh_status(session, record)

    async def test_lost_stage_ack_preserves_new_claim_and_never_restarts(self):
        record = {}
        kernel = host.make_kernel(record)
        spec = host.package.bundle('diagnostic', signed=True)
        ready = original_tests.prepared(spec)
        ready.update(probe_mode='detached', recovery_pico_present=False, usb_pico_absent=True,
                     pico_signal_leads_detached=True, owner_safe_space_confirmed=True,
                     operator_pin_requests_sent=0, no_keypad_state_checks=[{'login_level': 2}])
        session = type('Session', (), {'spec': spec, 'rpc': AsyncMock(side_effect=TimeoutError('stage ack lost'))})()
        with tempfile.TemporaryDirectory(dir=host.package.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)), \
             patch.object(kernel, 'send_restart_once', new=AsyncMock()) as restart:
            with self.assertRaises(TimeoutError):
                await kernel.activate_once(session, Path(directory), ready, lambda: None)
            self.assertTrue(host.claim('diagnostic').exists())
            self.assertTrue(ready['stage_may_have_been_sent'])
            restart.assert_not_awaited()

    async def test_acknowledged_exact_stage_restarts_once_and_cannot_replay(self):
        kernel = host.make_kernel({})
        spec = host.package.bundle('diagnostic', signed=True)
        ready = original_tests.prepared(spec)
        ready.update(probe_mode='detached', recovery_pico_present=False, usb_pico_absent=True,
                     pico_signal_leads_detached=True, owner_safe_space_confirmed=True,
                     operator_pin_requests_sent=0, no_keypad_state_checks=[{'login_level': 2}])
        session = type('Session', (), {'spec': spec, 'rpc': AsyncMock(return_value=(0, b''))})()
        with tempfile.TemporaryDirectory(dir=host.package.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)), \
             patch.object(kernel, 'send_restart_once', new=AsyncMock()) as restart:
            await kernel.activate_once(session, Path(directory), ready, lambda: None)
            session.rpc.assert_awaited_once_with(4842, 1, spec['name'].encode().ljust(196, b'\0'))
            restart.assert_awaited_once()
            with self.assertRaises(RuntimeError):
                await kernel.activate_once(session, Path(directory), ready, lambda: None)
            self.assertEqual(restart.await_count, 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
