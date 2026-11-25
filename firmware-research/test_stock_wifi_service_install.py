"""Fixed host-adapter admission and archived loader; no live keys or devices."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import stock_wifi_service_install as host
from ble_status import frame
from test_native_staged_loader import NativeBoot, RAM_ENTRY, RAM_STACK


class AdapterTests(unittest.TestCase):
    def test_only_exact_pair_and_new_claim_directory_are_admitted(self):
        runner = host.adapter()
        for mode, (name, expected, before, after) in host.SPECS.items():
            bundle = runner.bundle(mode)
            self.assertEqual(bundle['name'], name)
            self.assertEqual(host.sha(bundle['payload']), expected)
            self.assertEqual((bundle['before_sha'], bundle['after_sha']), (before, after))
            self.assertEqual(len(bundle['payload']), 266240)
            self.assertEqual(bundle['payload'][0x1000:], bundle['target'][0x20000:0x40000]+bundle['target'][0x1e0000:])
            self.assertEqual(runner.claim(mode).parent, host.PRIVATE)
            self.assertNotEqual(runner.claim(mode), host.legacy.prior.claim(mode))
        with self.assertRaises(RuntimeError):
            runner.bundle('another-image')

    def test_kernel_isolation_preserves_historical_module_globals(self):
        original = host.legacy.prior.old.accepted.package
        runner = host.adapter()
        kernel = runner.make_kernel({})
        self.assertIs(host.legacy.prior.old.accepted.package, original)
        self.assertIsNot(kernel.package, original)
        self.assertEqual(kernel.package.DIAG_SHA, host.DIAG_SHA)
        self.assertEqual(kernel.package.SPECS, host.SPECS)
        self.assertEqual(kernel.claim('diagnostic').parent, host.PRIVATE)

    def test_archived_loader_enters_both_exact_adapted_workers(self):
        runner = host.adapter()
        for mode in host.SPECS:
            with self.subTest(mode=mode):
                bundle = runner.bundle(mode)
                native = NativeBoot(bundle['header']+bundle['payload'])
                native.run()
                self.assertEqual(native.entered, {'entry': RAM_ENTRY, 'msp': RAM_STACK})
                self.assertEqual(bytes(native.cpu.mem_read(0x20000000, len(bundle['payload']))), bundle['payload'])

    def test_offline_default_and_missing_readiness_never_enter_live_work(self):
        with patch.object(host, 'live', side_effect=AssertionError('Unexpected live action')):
            self.assertEqual(host.main([]), 0)
            for args in (['--upload'], ['--execute', 'diagnostic'], ['--execute', 'restore', '--owner-ready', '--pico-detached']):
                with self.assertRaisesRegex(RuntimeError, 'readiness'):
                    host.main(args)

    def test_signing_checks_plan_before_reaching_a_key_or_signature_writer(self):
        with patch.object(host, 'preparation', side_effect=RuntimeError('Unqualified plan')), \
             patch.object(host, 'adapter', side_effect=AssertionError('Unexpected signing path')):
            with self.assertRaisesRegex(RuntimeError, 'Unqualified plan'):
                host.main(['--sign'])

    def test_restore_requires_a_retired_current_diagnostic(self):
        kernel = host.adapter().make_kernel({})
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as temporary:
            folder = Path(temporary)
            claim = folder/'diagnostic-attempt.json'
            with patch.object(kernel, 'claim', return_value=claim):
                with self.assertRaises(FileNotFoundError):
                    kernel.require_diagnostic('detached')
                claim.write_text(json.dumps({'run': str(folder)}))
                accepted = {'status': 'SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',
                            'stage_retirement_acknowledged': True, 'final_login_level': '00'}
                for changes, image in (({'status': 'PENDING'}, host.DIAG_SHA),
                                       ({'stage_retirement_acknowledged': False}, host.DIAG_SHA),
                                       ({'final_login_level': '02'}, host.DIAG_SHA),
                                       ({}, host.BASE_SHA)):
                    (folder/'result.json').write_text(json.dumps(accepted | changes))
                    with patch.object(kernel, 'owned', return_value={'after_sha': image}):
                        with self.assertRaisesRegex(RuntimeError, 'current diagnostic'):
                            kernel.require_diagnostic('detached')
                (folder/'result.json').write_text(json.dumps(accepted))
                with patch.object(kernel, 'owned', side_effect=RuntimeError('Image proof incomplete')):
                    with self.assertRaisesRegex(RuntimeError, 'Image proof incomplete'):
                        kernel.require_diagnostic('detached')
                with patch.object(kernel, 'owned', return_value={'after_sha': host.DIAG_SHA}) as owned:
                    kernel.require_diagnostic('detached')
                    owned.assert_called_once_with(folder, accepted)

    def test_seal_is_exclusive_and_digest_detects_a_changed_plan(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as temporary:
            folder = Path(temporary)
            with patch.object(host, 'PLAN', folder/'plan.json'), patch.object(host, 'PLAN_DIGEST', folder/'plan.sha256'), \
                 patch.object(host, 'seal_data', return_value={'status': 'fixture', 'packages': host.SPECS}):
                self.assertEqual(host.main(['--seal']), 0)
                host.preparation()
                with self.assertRaises(FileExistsError):
                    host.main(['--seal'])
                host.PLAN.write_text('{}')
                with self.assertRaisesRegex(RuntimeError, 'digest differs'):
                    host.preparation()

    def test_shared_lease_blocks_before_any_new_driver_claim(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as temporary:
            gate = Mock()
            gate.__enter__ = Mock(side_effect=RuntimeError('Native resource busy'))
            gate.__exit__ = Mock(return_value=False)
            with patch.object(host, 'PRIVATE', Path(temporary)), patch.object(host, 'PYTHON', Path(sys.executable)), \
                 patch.object(host, 'NativeOperationGate', return_value=gate), \
                 patch.object(host, 'adapter', side_effect=AssertionError('Unexpected live adapter')):
                with self.assertRaisesRegex(RuntimeError, 'resource busy'):
                    host.live('execute', 'diagnostic')
                self.assertFalse(list(Path(temporary).iterdir()))

    def test_each_driver_action_has_an_exclusive_nonreplayable_claim(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as temporary:
            folder, runner = Path(temporary), Mock(main=Mock(return_value=0))
            plan = folder/'plan.json'
            plan.write_text(json.dumps({'fixture': True}))
            gate = Mock()
            gate.__enter__ = Mock(return_value=gate)
            gate.__exit__ = Mock(return_value=False)
            with patch.object(host, 'PRIVATE', folder), patch.object(host, 'PLAN', plan), \
                 patch.object(host, 'PYTHON', Path(sys.executable)), patch.object(host, 'NativeOperationGate', return_value=gate), \
                 patch.object(host, 'preparation'), patch.object(host, 'adapter', return_value=runner):
                self.assertEqual(host.live('execute', 'diagnostic'), 0)
                self.assertTrue((folder/'execute-diagnostic-driver-attempt.json').exists())
                with self.assertRaises(FileExistsError):
                    host.live('execute', 'diagnostic')
                runner.main.assert_called_once_with(['--execute', '--mode', 'diagnostic', '--owner-ready', '--assembled-safe-space', '--pico-detached'])


class PinFreeTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_and_startup_pin_helpers_cannot_write_to_transport(self):
        kernel = host.adapter().make_kernel({})
        for kind, extra in ((kernel.PassiveSession, (kernel.package.bundle('diagnostic'),)),
                            (kernel.startup.StartupSession, ())):
            client = Mock(write_gatt_char=AsyncMock())
            session = kind(client, *extra)
            for method, arguments in ((session.request, (4664, 4, b'fixture')),
                                      (session.check, ('fixture',))):
                with self.assertRaisesRegex(RuntimeError, 'Operator/PIN helper disabled'):
                    await method(*arguments)
            client.write_gatt_char.assert_not_awaited()

    async def test_framed_pin_motion_and_connection_probe_are_blocked_before_transport(self):
        kernel = host.adapter().make_kernel({})
        for kind, extra in ((kernel.PassiveSession, (kernel.package.bundle('diagnostic'),)),
                            (kernel.startup.StartupSession, ())):
            client = Mock(write_gatt_char=AsyncMock())
            session = kind(client, *extra)
            for major, minor in ((4664, 4), (5000, 0), (5296, 8)):
                packet = frame(session.channel, b'\0\xaf'+struct.pack('<HHH', major, minor, 0))
                with self.assertRaisesRegex(RuntimeError, 'Outside PIN-free'):
                    await session.exchange(packet, lambda _: True)
            client.write_gatt_char.assert_not_awaited()


if __name__ == '__main__':
    unittest.main(verbosity=2)
