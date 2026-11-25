"""Check the durable settings sequence with an isolated transport fixture."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import collector_record_transaction as phase
import collector_record_trial as trial
from test_collector_diagnostics import BASE
from test_collector_record_cas import records, settings


class SimulatedMower:
    def __init__(self, original):
        self.original = original
        self.cached, self.saved = original[:], original[:]
        self.used = False
        self.persist_changes = True
        self.files = []
        self.calls = []
        self.mutation = None
        self.restart = False
        self.battery = 25
        self.startup = SimpleNamespace(listing=AsyncMock(side_effect=self.listing), last_log=lambda files: 7,
                                       observe=self.observe)
        self.runner = SimpleNamespace(bundle=lambda *args, **kwargs: {'target': BASE}, make_kernel=lambda record: self)

    async def listing(self, _):
        return self.files

    async def fingerprint_image(self, _, target, record, field, persist):
        assert target == BASE
        self.calls.append('fingerprint')
        record[field] = list(range(128))

    async def fresh_status(self, _, record):
        record.update(live_queries=[{}, {}, {'value': self.battery}], power_measurement_utc=datetime.now(timezone.utc).isoformat(),
                      no_keypad_state_checks=[dict(login_level=2)])
        self.calls.append('fresh')

    async def authenticate(self):
        self.calls.append('authenticate')

    async def get(self, operation, payload=b''):
        if operation == phase.patch.OP:
            assert payload == self.mutation
            self.mutation = None
            direction = struct.unpack('<II', payload)[1]
            before, after = phase.phase_records(self.original, direction)
            assert before == self.cached
            self.cached = after[:]
            self.calls.append('write')
            return 0, b''
        if operation == phase.snapshot.snapshot.SETTINGS_READ:
            _, offset, width = struct.unpack('<III', payload)
            for index, chunks in enumerate(phase.snapshot.snapshot.RECORD_CHUNKS):
                for part, descriptor in enumerate(chunks):
                    if descriptor == (offset, width):
                        return 0, self.cached[index][40 * part:40 * part + width].ljust(40, b'\0')
            raise AssertionError('Unexpected settings slice')
        assert operation[0] == 5412
        sub = operation[1]
        if sub in (0, 2, 13, 15):
            return 0, b'\1'
        assert payload == struct.pack('<I', 8)
        if sub in (11, 19):
            return 0, b'\0'
        if sub == 12:
            return 0, bytes([int(self.used)])
        assert sub == 7 and self.used
        return 0, struct.pack('<4IH3B64s', *phase.PROFILE.TIMING, 1, 0, *phase.PROFILE.FLAGS, phase.PROFILE.BASE_PATH)

    @asynccontextmanager
    async def link(self, record, persist):
        yield self
        record['final_login_level'] = 0

    async def save_delay(self, seconds):
        assert seconds == 15
        self.calls.append('save-delay')
        if self.persist_changes:
            self.saved = self.cached[:]

    async def reboot(self, session, record, persist):
        assert session is self and self.restart and not self.mutation
        self.calls.append('reboot')
        self.restart = False
        self.cached = self.saved[:]
        self.used = self.saved[8][0] == 1
        record.update(restart_transmission_begun=True, restart_frame_transmitted=True)

    async def observe(self, run, baseline, record, persist):
        assert baseline == 7
        record.update(main_startup_markers=[{}], stable_version_checks=12)

    async def current(self, session, record):
        record.update(stopped_state=2, active_error=0, driver_owner=0, power_mode=1)

    async def execute(self, direction, *, recovery=False):
        record = {}
        with patch.object(phase, 'link', self.link), patch.object(phase, 'send_restart_once', self.reboot), \
             patch.object(phase.asyncio, 'sleep', self.save_delay), patch.object(phase.snapshot, 'save'), \
             patch.object(phase.prior.access, 'current', self.current):
            await phase.execute(Path('isolated'), record, self.runner, self.original, direction, recovery=recovery)
        return record


class RecordTransactionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.original = records(bytes(settings.SettingsFixture(BASE).settings))

    def test_only_claimed_mutation_and_restart_frames_can_run_once(self):
        session = phase.RecordSession(None)

        def request(op, payload=b''):
            return session.prepare_request(phase.prior.frame(0, b'\0\xaf' + struct.pack('<HHH', *op, len(payload)) + payload))

        apply = phase.patch.arguments(phase.patch.cas.APPLY)
        with self.assertRaises(RuntimeError):
            request(phase.patch.OP, apply)
        session.mutation = apply
        with self.assertRaises(RuntimeError):
            request(phase.patch.OP, phase.patch.arguments(phase.patch.cas.RESTORE))
        request(phase.patch.OP, apply)
        with self.assertRaises(RuntimeError):
            request(phase.patch.OP, apply)
        with self.assertRaises(RuntimeError):
            request(phase.RESTART)
        session.restart = True
        request(phase.RESTART)
        with self.assertRaises(RuntimeError):
            request(phase.RESTART)
        for op in ((4842, 1), (5612, 1), (4826, 7), (4826, 5), (4664, 4)):
            with self.subTest(op=op), self.assertRaises(RuntimeError):
                request(op)

    async def test_roundtrip_uses_ordinary_restart_and_compares_all_records(self):
        mower = SimulatedMower(self.original)
        for direction in (phase.patch.cas.APPLY, phase.patch.cas.RESTORE):
            r = await mower.execute(direction)
            self.assertEqual(r['status'], trial.SUCCESS)
            self.assertTrue(r['mutation_acknowledged'] and r['restart_frame_transmitted'])
            self.assertEqual(len(r['durable_after_records']), 12)
            self.assertTrue(all(item['matches'] for item in r['durable_after_records']))
            self.assertEqual(r['runtime_after']['used'], direction == phase.patch.cas.APPLY)
        self.assertEqual(mower.cached, self.original)
        self.assertEqual(mower.calls, ['fingerprint', 'authenticate', 'fresh', 'write', 'save-delay', 'fresh', 'reboot',
                                      'fingerprint', 'authenticate'] * 2)

    async def test_volatile_cache_success_cannot_claim_durability(self):
        mower = SimulatedMower(self.original)
        mower.persist_changes = False
        with self.assertRaisesRegex(RuntimeError, 'Cached record differs at index 8'):
            await mower.execute(phase.patch.cas.APPLY)
        self.assertEqual(mower.calls.count('write'), 1)
        self.assertEqual(mower.calls.count('reboot'), 1)

    async def test_uncertain_apply_can_restore_either_exact_known_state(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                mower = SimulatedMower(self.original)
                if changed:
                    mower.cached[8] = phase.PROFILE.channel_record()
                receipt = await mower.execute(phase.patch.cas.RESTORE, recovery=True)
                self.assertEqual(receipt['already_original_before_recovery'], not changed)
                self.assertEqual(mower.calls.count('write'), int(changed))
                self.assertEqual(mower.calls.count('reboot'), 1)
                self.assertEqual(mower.cached, self.original)
        mower = SimulatedMower(self.original)
        mower.cached[10] = bytes(len(mower.cached[10]))
        with self.assertRaisesRegex(RuntimeError, 'neither approved state'):
            await mower.execute(phase.patch.cas.RESTORE, recovery=True)
        self.assertNotIn('write', mower.calls)
        self.assertNotIn('reboot', mower.calls)

    async def test_existing_file_or_low_battery_stops_before_mutation(self):
        mower = SimulatedMower(self.original)
        mower.files = [{'path': '/' + phase.PROFILE.COMMAND_PATH.upper()}]
        with self.assertRaisesRegex(RuntimeError, 'must be absent'):
            await mower.execute(phase.patch.cas.APPLY)
        mower.files = []
        mower.battery = 24
        with self.assertRaisesRegex(RuntimeError, 'at or above 25%'):
            await mower.execute(phase.patch.cas.APPLY)
        self.assertNotIn('write', mower.calls)
        self.assertNotIn('reboot', mower.calls)

    def test_firmware_restore_requires_rollback_after_a_possible_write(self):
        with patch.object(trial, 'claim_path', return_value=SimpleNamespace(exists=lambda: True)), \
             patch.object(trial, 'phase_receipt', return_value={'mutation_transmission_begun': True}), \
             patch.object(trial, 'verify_phase', side_effect=RuntimeError('Rollback required')):
            with self.assertRaisesRegex(RuntimeError, 'Rollback required'):
                trial.admit_firmware_restore(self.original)
        with self.assertRaisesRegex(RuntimeError, 'Current owner STOP'):
            trial.main(['--record', 'apply'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
