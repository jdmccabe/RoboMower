"""Fixed failed-witness recovery admission; no physical device or transport."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import fota_flag_baseline_recovery as host
from ble_status import frame


class Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = host.reviewed_failure()

    def receipt(self):
        blocks = [{'offset': offset, 'sha256': hashlib.sha256(self.spec['before'][offset:offset+0x4000]).hexdigest()}
                  for offset in range(0, 0x200000, 0x4000)]
        return dict(status='OWNED_FAILED_INSTALLER_INVALIDATED_CURRENT_IMAGE_UNCHANGED',
                    original_diagnostic_accepted=False, failed_result_sha256=host.FAILED_SHA,
                    recovery_plan_sha256=host.sha(host.PLAN.read_bytes()),
                    invalidation_acknowledged=True, invalidation_rpc_result=0,
                    invalidation_reply_bytes=0, final_login_level='00',
                    outgoing_rpc_counts={'4842/2': 1}, restart_transmission_begun=False,
                    before_blocks=blocks, after_clear_blocks=deepcopy(blocks))

    def with_plan(self):
        temp = tempfile.TemporaryDirectory(dir=host.install.PRIVATE)
        self.addCleanup(temp.cleanup)
        plan = Path(temp.name)/'plan.json'
        plan.write_text('{}')
        mocked = patch.object(host, 'PLAN', plan)
        mocked.start()
        self.addCleanup(mocked.stop)

    def test_exact_failed_witness_stays_unaccepted_and_only_baseline_is_target(self):
        self.assertEqual(self.spec['before_sha'], host.install.DIAG_SHA)
        self.assertEqual(self.spec['after_sha'], host.install.BASE_SHA)
        record = json.loads((host.FAILED/'result.json').read_text())
        self.assertEqual(record['status'], 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY')
        self.assertFalse(host.filtered.standby.accepted(host.filtered.standby.classify(host.FAILED, record)))
        self.assertNotIn('stage_retirement_acknowledged', record)

    def test_changed_failed_witness_is_refused(self):
        with patch.object(host, 'FAILED_SHA', '0'*64):
            with self.assertRaisesRegex(RuntimeError, 'Preserve the exact failed activation'):
                host.reviewed_failure()

    def test_wire_boundary_forbids_stage_and_restart_during_invalidation(self):
        class Parent:
            def prepare_request(self, packet):
                raise AssertionError('Unsafe request reached the inherited transport')
        session = host.invalidation_session(Parent, {}, lambda: None)()
        for operation in ((4842, 1), (4562, 0)):
            packet = frame(1, b'\0\xaf'+struct.pack('<HHH', *operation, 0))
            with self.assertRaisesRegex(RuntimeError, 'No stage or restart'):
                session.prepare_request(packet)

    def test_invalidation_needs_arming_and_cannot_be_replayed(self):
        class Parent:
            def prepare_request(self, packet):
                return packet
        record = {}
        persisted = []
        session = host.invalidation_session(Parent, record, lambda: persisted.append(deepcopy(record)))()
        packet = frame(1, b'\0\xaf'+struct.pack('<HHH', 4842, 2, 0))
        with self.assertRaisesRegex(RuntimeError, 'unarmed'):
            session.prepare_request(packet)
        record['invalidation_armed'] = True
        self.assertEqual(session.prepare_request(packet), packet)
        self.assertTrue(persisted[-1]['invalidation_frame_prepared'])
        with self.assertRaisesRegex(RuntimeError, 'already have been sent'):
            session.prepare_request(packet)

    def test_uncertain_invalidation_logout_or_another_mutation_cannot_admit_restore(self):
        self.with_plan()
        good = self.receipt()
        self.assertEqual(host.after_clear_admitted(good)['after_sha'], host.install.BASE_SHA)
        for changes in (
            {'invalidation_acknowledged': False}, {'invalidation_rpc_result': 5},
            {'invalidation_reply_bytes': 1}, {'final_login_level': '02'},
            {'original_diagnostic_accepted': True}, {'restart_transmission_begun': True},
            {'outgoing_rpc_counts': {'4842/2': 2}},
            {'outgoing_rpc_counts': {'4842/2': 1, '4842/1': 1}},
            {'outgoing_rpc_counts': {'4842/2': 1, '4562/0': 1}},
            {'logout_error': 'unconfirmed'},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(RuntimeError, 'Complete one-shot invalidation'):
                host.after_clear_admitted(good | changes)

    def test_missing_or_different_before_and_after_images_cannot_admit_restore(self):
        self.with_plan()
        for field in ('before_blocks', 'after_clear_blocks'):
            record = self.receipt()
            record[field][0]['sha256'] = '0'*64
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                host.after_clear_admitted(record)

    def test_original_power_floor_and_exact_recovery_direction_remain(self):
        kernel = host.kernel_for({})
        current = dict(phase='invalidate', owner_safe_space_confirmed=True, new_geometry_confirmed=True,
                       live_queries=[{}, {}, {'value': 24}], battery_percent=24,
                       power_measurement_utc=host.datetime.now(host.timezone.utc).isoformat(),
                       operator_pin_requests_sent=0)
        with patch.object(host, 'prepared'):
            with self.assertRaisesRegex(RuntimeError, 'owner25% minimum'):
                kernel.preimage(current, self.spec)
            with self.assertRaisesRegex(RuntimeError, 'another image'):
                kernel.preimage(current, self.spec | {'after_sha': host.install.DIAG_SHA})

    def test_default_does_not_acquire_hardware_or_execute_recovery(self):
        with patch.object(host.install, 'NativeOperationGate', side_effect=AssertionError('No hardware')):
            self.assertEqual(host.main([]), 0)

    def test_existing_claim_is_preserved(self):
        with tempfile.TemporaryDirectory(dir=host.install.PRIVATE) as temp:
            path = Path(temp)/'attempt.json'
            host.durable(path, {'first': True})
            with self.assertRaises(FileExistsError):
                host.durable(path, {'retry': True})
            self.assertEqual(json.loads(path.read_text()), {'first': True})

    def test_preparation_requires_explicit_owner_screen_report(self):
        with self.assertRaisesRegex(RuntimeError, 'owner must report'):
            host.main(['--prepare'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
