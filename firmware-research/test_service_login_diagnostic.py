"""Fixed login protocol/scopes with fake transport; no physical mower."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import service_login_diagnostic as h


def packet(op, data=b''):
    return h.frame(1, b'\0\xaf'+struct.pack('<HHH', *op, len(data))+data)


class Scope(unittest.TestCase):
    def test_signature_is_exact_reviewed_bytes_once_after_own_challenge(self):
        s = h.LoginSession(object(), {})
        signature = b's'*256
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet((4664, 11), signature))
        s.prepare_request(packet((4664, 10), b'\2'))
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet((4664, 11), signature))
        s.expected_signature = signature
        s.prepare_request(packet((4664, 11), signature))
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet((4664, 11), signature))
        s.prepare_request(packet((4664, 15)))
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet((4664, 15)))

    def test_pin_settings_motion_firmware_reset_and_advanced_are_forbidden(self):
        for op, data in (((4664, 4), b'\0\0'), ((4736, 0), b'\0'), ((4664, 24), b''),
                         ((4664, 10), b'\3'), ((4562, 0), b''), ((4842, 1), b'x'),
                         ((4586, 5), b''), ((5296, 4), b'x'), ((4550, 0), b'\1')):
            with self.subTest(op=op):
                with self.assertRaises(RuntimeError):
                    h.LoginSession(object(), {}).prepare_request(packet(op, data))

    def test_declared_auth_deadlines_only_apply_to_auth_operations(self):
        s = h.LoginSession(object(), {})
        self.assertEqual(s.reply_window(packet((4664, 10), b'\2')), 30)
        self.assertEqual(s.reply_window(packet((4664, 11), b's'*256)), 30)
        self.assertEqual(s.reply_window(packet((4664, 0))), 10)

    def test_wrong_key_cannot_reach_a_transport(self):
        key = SimpleNamespace(public_key=lambda: SimpleNamespace(public_numbers=lambda: SimpleNamespace(e=65537, n=1)))
        with self.assertRaises(RuntimeError):
            h.matching_key(bytes(0x200000), key)

    def test_diagnostic_has_finite_rpc_budget_and_offline_default(self):
        s = h.LoginSession(object(), {})
        s.rpc_count = 224
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet((96, 0)))
        with patch.object(h.read, 'BleakClient', side_effect=AssertionError('Native connection')):
            self.assertEqual(h.main([]), 0)

    def test_source_drift_and_used_claim_block_native_admission(self):
        image = bytearray(0x200000)
        struct.pack_into('<HHIHH', image, 0x203F8, 4664, 11, 0x0817F109, 256, 0)
        model = dict(body=dict(methods=[dict(family='Authentication', command='ChallengeResponseV2',
                     maxResponseTime='30000', inParams=[dict(name='challengeResponse', type='byteArray', length='256')])]))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root/'source.py'; source.write_text('original')
            plan, claim = root/'plan.json', root/'claim.json'
            plan.write_text(json.dumps(dict(sources={'source.py':sha256(source.read_bytes()).hexdigest()}, proofs={})))
            with patch.object(h.trace, 'audit', return_value=bytes(image)), patch.object(h.read, 'ROOT', root), \
                 patch.object(h.read.archive, 'MODEL', SimpleNamespace(read_text=lambda: json.dumps(model))), \
                 patch.object(h, 'PLAN', plan), patch.object(h, 'CLAIM', claim), patch.object(h, 'SOURCES', ('source.py',)):
                self.assertEqual(h.preparation(), bytes(image))
                source.write_text('changed')
                with self.assertRaises(RuntimeError): h.preparation()
                source.write_text('original'); claim.write_text('{}')
                with self.assertRaises(RuntimeError): h.preparation()


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    def snapshot(self):
        rows = []
        for spec in h.trace.preflight_definitions()['methods']:
            gate = spec['gate']
            value = gate.get('equals', gate.get('minimum'))
            if gate['id'] == 'pin':
                value = True
            rows.append(dict(name=spec['name'], operation=spec['operation'], result=0,
                             values={gate['field']: dict(value=value)}))
        return dict(queries=rows)

    async def run_fixture(self, reject_signature=False):
        image = bytearray(0x200000)
        image[0x1746B0:0x1747B0] = b'\x11'*256
        image = bytes(image)
        class Key:
            def public_key(self):
                return SimpleNamespace(public_numbers=lambda: SimpleNamespace(e=65537, n=int.from_bytes(b'\x11'*256, 'big')))
            def sign(self, nonce, pad, algorithm):
                assert nonce == b'x'*32 and algorithm.name == 'sha256'
                return b's'*256
        class Client:
            async def __aenter__(self): return self
            async def __aexit__(self, *_args): pass
            start_notify = AsyncMock()
            stop_notify = AsyncMock()
        class Session(h.LoginSession):
            role, battery_reads = 0, 0
            async def read_status(self, *_args, **_kwargs):
                self.report['queries'] = [dict(result=0, text=h.read.VERSION),
                    dict(result=0, value=h.read.SERIAL, payload_hex=h.read.SERIAL.to_bytes(4, 'little').hex())]
            async def battery_ready(self):
                self.battery_reads += 1
                return self.battery_reads >= 3
            async def auth_block_getter(self, minor): return False if minor == 1 else 0
            async def service(self, major, minor, data=b''):
                self.prepare_request(packet((major, minor), data))
                if minor == 0: return bytes([self.role])
                if minor == 22: return struct.pack('<4I', 5, 5, 5, 4)
                if minor == 10: return b'\2\0\0\0'+b'x'*32
                if minor == 11:
                    if reject_signature: return b'\0'
                    self.role = 2
                    return b'\1'
                if minor == 15:
                    self.role = 0
                    return b''
                raise AssertionError('Unexpected operation')
            async def close_link(self): self.report['close_link_response'] = 'fixture'
        record = dict(blocks=[])
        async def fingerprint(_session, offset): return sha256(image[offset:offset+0x4000]).digest()
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)/'run'; run.mkdir()
            with patch.object(h, 'CLAIM', Path(directory)/'claim.json'), \
                 patch.object(h, 'PLAN', Path(h.trace.PRIVATE/'plan-v4.json')), \
                 patch.object(h.read, 'BleakClient', return_value=Client()), patch.object(h, 'LoginSession', Session), \
                 patch.object(h.read, 'keep_awake', return_value=None), \
                 patch.object(h.read, 'status_snapshot', side_effect=lambda _: self.snapshot()), \
                 patch.object(h.read, 'identity_again', return_value={'fixture': True}), \
                 patch.object(h.read.verifier, 'read_fingerprint', side_effect=fingerprint), \
                 patch.object(h.asyncio, 'sleep', return_value=None):
                if reject_signature:
                    with self.assertRaises(RuntimeError):
                        await h.capture(run, record, image, Key())
                else:
                    await h.capture(run, record, image, Key())
                self.assertTrue(h.CLAIM.exists())
        return record

    async def test_complete_login_logout_preserves_pin_and_counters_without_secret_trace(self):
        r = await self.run_fixture()
        self.assertEqual(r['status'], 'FIXED_SERVICE_LOGIN_AND_PUBLIC_LOGOUT_VERIFIED_NO_PIN_OR_FIRMWARE')
        self.assertTrue(r['service_role_verified'] and r['public_logout_verified'] and r['pin_and_counters_unchanged'])
        self.assertEqual(r['battery_ready_samples'], [False, False, True])
        self.assertEqual(len(r['blocks']), 128)
        self.assertNotIn('x'*32, json.dumps(r))
        self.assertNotIn('s'*256, json.dumps(r))
        self.assertNotIn((b's'*256).hex(), json.dumps(r))

    async def test_signature_rejection_is_not_retried_and_never_claims_service_success(self):
        r = await self.run_fixture(reject_signature=True)
        self.assertTrue(r['signature_transmission_prepared'])
        self.assertNotIn('service_role_verified', r)
        self.assertTrue(r['public_logout_verified'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
