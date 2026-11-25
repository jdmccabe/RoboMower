"""Fixed ordinary control fences and observer reuse; no hardware access."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import ordinary_restart_control as h


def packet(op, data=b''):
    return h.frame(1, b'\0\xaf'+struct.pack('<HHH', *op, len(data))+data)


def snapshot(role=0, pin=True, state=2):
    rows = []
    for spec in h.trace.preflight_definitions()['methods']:
        gate = spec['gate']
        value = gate.get('equals', gate.get('minimum'))
        if gate['id'] == 'pin': value = pin
        if gate['id'] == 'login': value = role
        if gate['id'] == 'state': value = state
        rows.append(dict(name=spec['name'], operation=spec['operation'], result=0,
                         values={gate['field']: dict(value=value)}))
    return dict(queries=rows)


class Scope(unittest.TestCase):
    def test_one_restart_requires_explicit_arm(self):
        s = h.ControlSession(object(), {})
        with self.assertRaises(RuntimeError): s.prepare_request(packet((4562, 0)))
        s.restart_armed = True
        s.prepare_request(packet((4562, 0)))
        with self.assertRaises(RuntimeError): s.prepare_request(packet((4562, 0)))

    def test_no_firmware_file_pin_setting_motor_or_other_reset_commands(self):
        for op, data in (((4826, 2), b'x'), ((4842, 1), b'x'), ((5296, 10), b''),
                         ((4562, 1), b''), ((4736, 0), b'\0'), ((4664, 4), b'\0\0'),
                         ((4586, 5), b''), ((5296, 4), b'x'), ((4550, 0), b'\1')):
            with self.subTest(op=op):
                with self.assertRaises(RuntimeError):
                    h.ControlSession(object(), {}).prepare_request(packet(op, data))

    def test_auth_guards_and_declared_deadlines_are_inherited(self):
        s = h.ControlSession(object(), {})
        with self.assertRaises(RuntimeError): s.prepare_request(packet((4664, 11), b's'*256))
        s.prepare_request(packet((4664, 10), b'\2'))
        with self.assertRaises(RuntimeError): s.prepare_request(packet((4664, 10), b'\2'))
        self.assertEqual(s.reply_window(packet((4664, 11), b's'*256)), 30)

    def test_service_gate_is_explicit_public_gate_unchanged(self):
        self.assertTrue(h.trace.admit_quiescent(snapshot(2), 2))
        with self.assertRaises(RuntimeError): h.trace.admit_challenge(snapshot(2))
        for value in (True, 1, 3):
            with self.assertRaises(RuntimeError): h.trace.admit_quiescent(snapshot(), value)

    def test_post_reset_requires_public_role_and_unchanged_pin(self):
        for pin in (False, True):
            record = dict(pin_before=pin)
            h.admit_after(snapshot(pin=pin), record)
            self.assertTrue(record['public_state_and_pin_unchanged'])
            with self.assertRaises(RuntimeError): h.admit_after(snapshot(pin=not pin), record)
            with self.assertRaises(RuntimeError): h.admit_after(snapshot(role=2, pin=pin), record)

    def test_direct_to_multiplexer_handoff_preserves_partial_bytes(self):
        client = object(); session = h.ControlSession(client, {})
        hub = h.observer.early.MainLinks(client); hub.register(session)
        session.buffer.extend(b'\x02\xfd'); receiver = [session]
        h.handoff_to_hub(hub, session, receiver)
        self.assertIs(receiver[0], hub)
        self.assertEqual(hub.decoder.buffer, b'\x02\xfd')
        self.assertEqual(session.buffer, b'')
        with self.assertRaises(RuntimeError): h.handoff_to_hub(hub, session, receiver)

    def test_default_is_offline_and_legacy_claims_are_not_used(self):
        with patch.object(h.read, 'BleakClient', side_effect=AssertionError('Native connection')):
            self.assertEqual(h.main([]), 0)
        self.assertNotEqual(h.AUTH_CLAIM, h.login.CLAIM)
        self.assertNotEqual(h.AUTH_CLAIM, h.observer.AUTH_CLAIM)
        self.assertNotEqual(h.RESTART_CLAIM, h.observer.CLAIM)

    def test_changed_sources_or_any_used_control_claim_stop_before_native_access(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)/'firmware-research'; root.mkdir()
            source = root/'source.py'; source.write_text('fixed')
            proof = root.parent/'proof.json'
            proof.write_text(json.dumps(dict(owned_invalidation_acknowledged=True,
                                             current_image_sha256=h.read.archive.BASE_SHA)))
            plan, auth, restart = (root/name for name in ('plan.json', 'auth.json', 'restart.json'))
            plan.write_text(json.dumps(dict(sources={'source.py':sha256(source.read_bytes()).hexdigest()},
                                            proofs={'proof.json':sha256(proof.read_bytes()).hexdigest()})))
            with patch.object(h.read, 'ROOT', root), patch.object(h, 'PLAN', plan), \
                 patch.object(h, 'SOURCES', ('source.py',)), \
                 patch.object(h, 'PROOFS', ('proof.json', 'proof.json', 'proof.json')), \
                 patch.object(h, 'AUTH_CLAIM', auth), patch.object(h, 'RESTART_CLAIM', restart), \
                 patch.object(h.login, 'audit_authentication', return_value=b'baseline'), \
                 patch.object(h.login, 'service_key', return_value=object()), \
                 patch.object(h.login, 'matching_key', return_value=None):
                self.assertEqual(h.preparation(), b'baseline')
                for claim in (auth, restart):
                    claim.write_text('{}')
                    with self.assertRaises(RuntimeError): h.preparation()
                    claim.unlink()
                source.write_text('changed')
                with self.assertRaises(RuntimeError): h.preparation()


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_uncertain_reset_is_recorded_before_first_write_and_never_replayed(self):
        class Client:
            async def write_gatt_char(self, *_args, **_kwargs):
                self.recorded = bool(persisted[-1].get('restart_transmission_begun'))
                raise OSError('Lost transport')
        class Session(h.ControlSession):
            async def service(self, *_args): return b'\2'
        client = Client(); session = Session(client, {})
        session.restart_armed = True; record = {}; persisted = []
        with self.assertRaises(OSError):
            await h.send_restart_once(session, record, lambda: persisted.append(dict(record)))
        self.assertTrue(client.recorded)
        with self.assertRaises(RuntimeError): await h.send_restart_once(session, record, lambda: None)

    async def test_readiness_rejects_malformed_boolean_and_not_arbitrary_getters(self):
        s = h.ControlSession(object(), {})
        with self.assertRaises(RuntimeError): await s.readiness_byte((5296, 8))
        body = b'\1\xaf'+struct.pack('<HH', 5296, 27)+b'\0\1\0\2'
        with patch.object(s, 'exchange', return_value=h.frame(1, body)):
            with self.assertRaises(RuntimeError): await s.readiness_byte((5296, 27))

    async def test_automatic_configuration_does_not_mean_operating_state(self):
        s = h.ControlSession(object(), {})
        reply = h.frame(1, b'\1\xaf'+struct.pack('<HH', 4586, 1)+b'\0\1\0\0')
        with patch.object(s, 'exchange', return_value=reply):
            self.assertEqual(await s.readiness_byte((4586, 1)), 0)
        self.assertTrue(h.trace.admit_quiescent(snapshot(state=2)))
        with self.assertRaises(RuntimeError): h.trace.admit_quiescent(snapshot(state=1))

    async def test_observer_calls_explicit_post_gate_and_keeps_saved_classifier(self):
        class Hub:
            client = object()
            close = AsyncMock()
        async def version(_): pass
        async def fingerprints(_, rows, __, ___): rows.extend([{}]*128)
        async def control(_, value): pass
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(h.observer, 'identified', return_value=None), \
             patch.object(h.observer.early.TimedStream, 'control', control), \
             patch.object(h.observer.early.TimedStream, 'logging_getter', return_value=0), \
             patch.object(h.observer, 'version_only', version), \
             patch.object(h.observer.read, 'keep_awake', return_value=None), \
             patch.object(h.observer, 'fingerprints', fingerprints), \
             patch.object(h.observer.read, 'identity_again', return_value={}), \
             patch.object(h.observer.read, 'status_snapshot', return_value=snapshot()), \
             patch.object(h.observer, 'saved_logs', return_value=None), \
             patch.object(h.observer.classifier, 'classify', return_value=dict(status='UNEXPLAINED_MAIN_STARTS')), \
             patch.object(h.observer.classifier, 'accepted', return_value=False), \
             patch.object(h.observer.asyncio, 'sleep', return_value=None):
            record = dict(_restart_ns=0, after_blocks=[], pin_before=True)
            with self.assertRaises(RuntimeError):
                await h.observer.observe(Hub(), Path(directory), record, lambda: None, b'',
                    admit_after=lambda observed: h.admit_after(observed, record))
            self.assertTrue(record['public_state_and_pin_unchanged'])
            self.assertEqual(record['startup_classification']['status'], 'UNEXPLAINED_MAIN_STARTS')
            self.assertNotIn('status', record)


if __name__ == '__main__':
    unittest.main(verbosity=2)
