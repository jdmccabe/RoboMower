"""New fixed-pair admission and one-shot protocol tests; fake transport only."""
import json
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import collector_read_trial as host
import test_verified_wireless_worker as fixtures


class Admission(unittest.TestCase):
    def test_default_never_accesses_hardware(self):
        with patch.object(host, 'qualification', side_effect=AssertionError('unexpected gate')), \
             patch.object(host, 'trial', side_effect=AssertionError('hardware')):
            self.assertEqual(host.main([]), 0)

    def test_incomplete_owner_setup_never_enters_a_trial(self):
        with patch.object(host, 'trial', side_effect=AssertionError('hardware')):
            for flags in ([], ['--owner-ready'], ['--owner-ready', '--assembled-safe-space']):
                with self.assertRaises(RuntimeError):
                    host.main(['--execute'] + flags)

    def test_fixed_geometry_payloads_and_new_claims_preserve_old_claims(self):
        self.assertNotEqual(host.claim('diagnostic'), host.old.claim('diagnostic'))
        for mode in host.SPECS:
            spec = host.bundle(mode)
            self.assertEqual(len(spec['payload']), 266240)
            self.assertEqual(spec['payload'][0x1000:], spec['target'][0x20000:0x40000] + spec['target'][0x1E0000:])
        with self.assertRaises(RuntimeError):
            host.bundle('arbitrary')

    def test_isolated_kernel_does_not_change_accepted_globals(self):
        original = host.old.accepted.package
        kernel = host.make_kernel({})
        self.assertIs(host.old.accepted.package, original)
        self.assertIsNot(kernel.package, original)
        self.assertEqual(kernel.package.DIAG_SHA, host.DIAG_SHA)
        self.assertEqual(kernel.package.bundle('diagnostic')['after_sha'], host.DIAG_SHA)

    def test_reviewed_preflight_stop_permits_only_one_fresh_delivery_attempt(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)):
            root = Path(directory)
            (root / 'upload-result.json').write_bytes(b'preserved preflight')
            with self.assertRaises(RuntimeError):
                host.admit_upload_attempt()
            (root / 'preflight-stop-review.json').write_text(json.dumps({
                'status': 'PRESERVED_PREFLIGHT_REJECTION_REVIEWED_NO_FILE_OR_FLASH_ACTION',
                'upload_result_sha256': host.sha(b'preserved preflight')}))
            host.admit_upload_attempt()
            self.assertTrue((root / 'upload-resume-claim.json').exists())
            with self.assertRaises(FileExistsError):
                host.admit_upload_attempt()
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)):
            root = Path(directory)
            (root / 'upload-result.json').write_bytes(b'power24 rejection')
            (root / 'power-preflight-stop-review.json').write_text(json.dumps({
                'status': 'PRESERVED_LOW_POWER_PREFLIGHT_REVIEWED_NO_FILE_OR_FLASH_ACTION',
                'upload_result_sha256': host.sha(b'power24 rejection')}))
            host.admit_upload_attempt()
            self.assertTrue((root / 'upload-after-charge-claim.json').exists())
            with self.assertRaises(FileExistsError):
                host.admit_upload_attempt()

    def test_parked_preflight_review_allows_one_fresh_attempt_without_replaying(self):
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)):
            root = Path(directory)
            archive = root / 'parked-preflight-rejection'
            archive.mkdir()
            source = b'prior qualified source'
            (archive / 'original-trial-source.py').write_bytes(source)
            host.save(archive / 'original-trial-plan.json', {
                'sources': {'collector_read_trial.py': host.sha(source)},
                'minimum_battery_percent': 25, 'baseline_sha256': host.patch.BASE_SHA,
                'diagnostic_sha256': host.DIAG_SHA,
            })
            error = 'RuntimeError: Stopped error-free PIN-off mower required'
            rejected = dict(status='DELIVERY_STOPPED_NOT_STAGED_NO_RETRY', error=error, primary_error=error,
                            preflight_status_read=True, stopped_state=5, active_error=0, driver_owner=0,
                            pin_required=0, power_mode=1, live_queries=fixtures.queries(),
                            final_login_level=0, operator_pin_requests_sent=0)
            for field, value in (('service_authentication_started', True), ('delivery', {'files': ['owned.bin']}),
                                 ('before_blocks', [1]), ('stage_may_have_been_sent', True),
                                 ('final_login_level', 2), ('link_cleanup_error', 'uncertain')):
                with self.subTest(field=field):
                    changed = dict(rejected, **{field: value})
                    host.save(archive / 'upload-result.json', changed)
                    host.save(root / 'upload-result.json', changed)
                    with self.assertRaises(RuntimeError):
                        host.review_parked_stop()
            host.save(archive / 'upload-result.json', rejected)
            with self.assertRaises(RuntimeError):
                host.review_parked_stop()
            host.save(root / 'upload-result.json', rejected)
            host.review_parked_stop()
            host.admit_upload_attempt()
            self.assertTrue((root / 'upload-after-stop-claim.json').exists())
            with self.assertRaises(FileExistsError):
                host.admit_upload_attempt()


class Protocol(unittest.IsolatedAsyncioTestCase):
    def ready(self, spec):
        # Fake signature bytes are only for exercising the sealed controller's
        # two-file readback gate. Real bundle(signed=True) verifies RSA before
        # any device trial; no private key is loaded by these protocol tests.
        spec['files'][Path(spec['name']).with_suffix('.sig').name] = bytes(256)
        record = fixtures.prepared(spec)
        record.update(probe_mode='detached', recovery_pico_present=False, usb_pico_absent=True,
                      pico_signal_leads_detached=True, owner_safe_space_confirmed=True, new_geometry_confirmed=True,
                      operator_pin_requests_sent=0, no_keypad_state_checks=[{'login_level': 2}], battery_percent=80)
        return record

    async def test_lost_stage_ack_keeps_new_claim_without_restart(self):
        kernel = host.make_kernel({})
        spec = host.bundle('diagnostic')
        ready = self.ready(spec)
        session = type('Session', (), {'spec': spec, 'rpc': AsyncMock(side_effect=TimeoutError('ack lost'))})()
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)), \
             patch.object(host, 'preparation'), patch.object(kernel, 'send_restart_once', new=AsyncMock()) as restart:
            with self.assertRaises(TimeoutError):
                await kernel.activate_once(session, Path(directory), ready, lambda: None)
            self.assertTrue(host.claim('diagnostic').exists())
            self.assertTrue(ready['stage_may_have_been_sent'])
            restart.assert_not_awaited()

    async def test_exact_stage_restarts_once_and_cannot_replay(self):
        kernel = host.make_kernel({})
        spec = host.bundle('diagnostic')
        ready = self.ready(spec)
        session = type('Session', (), {'spec': spec, 'rpc': AsyncMock(return_value=(0, b''))})()
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)), \
             patch.object(host, 'preparation'), patch.object(kernel, 'send_restart_once', new=AsyncMock()) as restart:
            await kernel.activate_once(session, Path(directory), ready, lambda: None)
            session.rpc.assert_awaited_once_with(4842, 1, spec['name'].encode().ljust(196, b'\0'))
            restart.assert_awaited_once()
            with self.assertRaises(RuntimeError):
                await kernel.activate_once(session, Path(directory), ready, lambda: None)
            self.assertEqual(restart.await_count, 1)

    async def test_new_geometry_and_power_gate_precede_claim(self):
        kernel = host.make_kernel({})
        spec = host.bundle('diagnostic')
        for field, value in (('new_geometry_confirmed', False), ('battery_percent', 24), ('operator_pin_requests_sent', 1)):
            ready = self.ready(spec)
            ready[field] = value
            session = type('Session', (), {'spec': spec, 'rpc': AsyncMock()})()
            with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory, patch.object(host, 'PRIVATE', Path(directory)), \
                 patch.object(host, 'preparation'):
                with self.assertRaises(RuntimeError):
                    await kernel.activate_once(session, Path(directory), ready, lambda: None)
                self.assertFalse(host.claim('diagnostic').exists())
                session.rpc.assert_not_awaited()

    async def test_owner25_percent_limit_is_inclusive_and_uses_latest_read(self):
        kernel = host.make_kernel({})
        spec = host.bundle('diagnostic')
        ready = self.ready(spec)
        ready['battery_percent'] = ready['live_queries'][2]['value'] = 25
        with patch.object(host, 'preparation'):
            kernel.preimage(ready, spec)
            ready['live_queries'][2]['value'] = 24
            with self.assertRaises(RuntimeError):
                kernel.preimage(ready, spec)

    async def test_preflight_rejection_is_not_masked_by_unauthenticated_logout(self):
        class FakeClient:
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
        async def current(session, record):
            record.update(stopped_state=5, active_error=0, driver_owner=0, power_mode=1,
                          pin_required=0, live_queries=fixtures.queries())
        async def service(major, minor):
            if minor == 15:
                raise RuntimeError('Unauthenticated logout refused')
            return b'\0'
        session = SimpleNamespace(service=AsyncMock(side_effect=service), authenticate_service=AsyncMock(), report={})
        record = {}
        with tempfile.TemporaryDirectory(dir=host.PRIVATE) as directory, \
             patch.object(host, 'BleakClient', return_value=FakeClient()), \
             patch.object(host, 'bundle', return_value={'files': {}}), \
             patch.object(host.access, 'linked', new=AsyncMock(return_value=session)), \
             patch.object(host.access, 'current', new=current), \
             patch.object(host.old.accepted.startup, 'close', new=AsyncMock()):
            with self.assertRaisesRegex(RuntimeError, 'Stopped error-free PIN-off mower required'):
                await host.upload(Path(directory), record)
        session.authenticate_service.assert_not_awaited()
        self.assertFalse(any(call.args == (4664, 15) for call in session.service.await_args_list))


if __name__ == '__main__':
    unittest.main(verbosity=2)
