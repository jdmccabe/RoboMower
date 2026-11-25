"""One-shot public challenge tracing without keys, signing or hardware."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import trace_auth_challenge as h
from ble_status import frame


def request(op, data=b''):
    return frame(1, b'\0\xaf'+struct.pack('<HHH', *op, len(data))+data)


def challenge_reply(transaction=1):
    return frame(1, b'\1'+bytes([transaction])+struct.pack('<HHBH', 4664, 10, 0, 36)+b'\2\0\0\0'+b'x'*32)


class Scope(unittest.TestCase):
    def test_fragmented_notifications_are_counted_without_retaining_payloads(self):
        record = {}
        session = h.ChallengeSession(object(), record)
        secret = b'never-save-this-random-challenge!'
        packet = frame(1, b'\1\1'+struct.pack('<HHBH', 4664, 10, 0, len(secret))+secret)
        session.receive(None, packet[:9])
        self.assertEqual(record['input_counts'], dict(notification_chunks=1, notification_bytes=9,
                                                     valid_frames=0, decoder_buffer_bytes=9))
        session.receive(None, packet[9:])
        self.assertEqual(record['input_counts'], dict(notification_chunks=2, notification_bytes=len(packet),
                                                     valid_frames=1, decoder_buffer_bytes=0))
        self.assertNotIn(secret.decode(), json.dumps(record))
        self.assertNotIn(secret.hex(), json.dumps(record))
        self.assertEqual(session.report['received_chunks'], [])

    def test_only_one_key2_challenge_and_owned_logout_are_allowed(self):
        session = h.ChallengeSession(object(), {})
        with self.assertRaises(RuntimeError):
            session.prepare_request(request((4664, 15)))
        session.prepare_request(request((4664, 10), b'\2'))
        with self.assertRaises(RuntimeError):
            session.prepare_request(request((4664, 10), b'\2'))
        session.prepare_request(request((4664, 15)))
        with self.assertRaises(RuntimeError):
            session.prepare_request(request((4664, 15)))

    def test_signature_pin_advanced_restart_firmware_and_log_control_are_forbidden(self):
        for op, data in (((4664, 11), b'x'*256), ((4664, 4), b'\0\0'), ((4664, 10), b'\3'),
                         ((4562, 0), b''), ((4562, 5), b''), ((4842, 1), b'x'), ((4550, 0), b'\1'),
                         ((4736, 0), b'\0'), ((4664, 24), b'')):
            with self.assertRaises(RuntimeError):
                h.ChallengeSession(object(), {}).prepare_request(request(op, data))

    def test_metadata_does_not_contain_challenge_or_signature_body(self):
        secret = b'never-record-this-payload-32bytes!'
        packet = frame(1, b'\1\1'+struct.pack('<HHBH', 4664, 10, 0, len(secret))+secret)
        record = {}
        session = h.ChallengeSession(object(), record)
        session.queue.put_nowait(packet)
        text = json.dumps(record)
        self.assertNotIn(secret.decode(), text)
        self.assertNotIn(secret.hex(), text)
        self.assertEqual(record['packet_metadata'][0]['operation'], [4664, 10])
        self.assertEqual(record['packet_metadata'][0]['result'], 0)

    def test_default_is_offline(self):
        with patch.object(h.read, 'BleakClient', side_effect=AssertionError('Native I/O')):
            self.assertEqual(h.main([]), 0)

    def test_claim_and_source_change_block_reexecution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            name = 'source.py'
            (root/name).write_text('one')
            plan, claim = root/'plan.json', root/'claim.json'
            plan.write_text(json.dumps(dict(sources={name: sha256((root/name).read_bytes()).hexdigest()}, proofs={})))
            with patch.object(h.read, 'ROOT', root), patch.object(h, 'audit', return_value=b'image'), \
                 patch.object(h, 'SOURCES', (name,)), patch.object(h, 'PLAN', plan), patch.object(h, 'CLAIM', claim):
                self.assertEqual(h.preparation(), b'image')
                claim.write_text('{}')
                with self.assertRaises(RuntimeError):
                    h.preparation()
                claim.unlink()
                (root/name).write_text('two')
                with self.assertRaises(RuntimeError):
                    h.preparation()


class Admission(unittest.TestCase):
    def test_unrelated_pin_failures_do_not_block_unsigned_service_challenge(self):
        h.admit_auth_readiness([5, 5, 5, 4], False, 0)
        h.admit_auth_readiness([0, 1, 0, 0], False, 0)
        for attempts, blocked, seconds in (([5, 0, 5, 4], False, 0), ([5, 5, 5, 4], True, 0),
                                           ([5, 5, 5, 4], False, 10), ([5, 6, 5, 4], False, 0),
                                           ([5, 5, 5, True], False, 0), ([5, 5], False, 0)):
            with self.assertRaises(RuntimeError):
                h.admit_auth_readiness(attempts, blocked, seconds)

    def snapshot(self, protection=True):
        rows = []
        for spec in h.preflight_definitions()['methods']:
            gate = spec['gate']
            value = gate.get('equals', gate.get('minimum'))
            if gate['id'] == 'pin':
                value = protection
            rows.append(dict(name=spec['name'], operation=spec['operation'], result=0,
                             values={gate['field']: dict(value=value)}))
        return dict(queries=rows)

    def set_value(self, snapshot, name, value):
        row = next(r for r in snapshot['queries'] if r['name'] == name)
        next(iter(row['values'].values()))['value'] = value

    def test_both_pin_preferences_are_observed_without_mutating_them(self):
        for protection in (False, True):
            snapshot = self.snapshot(protection)
            before = json.dumps(snapshot, sort_keys=True)
            self.assertIs(h.admit_challenge(snapshot), protection)
            self.assertEqual(json.dumps(snapshot, sort_keys=True), before)
        # The installation/connection policy stays unchanged and still rejects
        # the enabled preference. This exception belongs only to the nonce tool.
        with self.assertRaises(RuntimeError):
            h.read.admit(self.snapshot(True), 0)
        h.read.admit(self.snapshot(False), 0)

    def test_other_native_conditions_still_block_the_challenge(self):
        failures = (('Battery.GetBatteryLevel', 24), ('MowerApp.GetState', 6),
                    ('MowerApp.GetError', 15), ('Driver.GetDriverOwner', 1),
                    ('SystemPower.GetPowerMode', 0), ('Fota.GetState', 2),
                    ('Fota.GetConnectionStatus', 2), ('Fota.GetAutoFotaEnabled', True),
                    ('Fota.GetApplyUpdateWhenSuitable', True),
                    ('Authentication.IsTrustedToEnterSafetyPin', True),
                    ('Authentication.GetLoginLevel', 2))
        for name, value in failures:
            with self.subTest(condition=name):
                snapshot = self.snapshot()
                self.set_value(snapshot, name, value)
                with self.assertRaises(RuntimeError):
                    h.admit_challenge(snapshot)
        snapshot = self.snapshot()
        self.set_value(snapshot, 'MowerApp.GetState', 5)
        self.assertTrue(h.admit_challenge(snapshot))

    def test_malformed_or_mislabeled_pin_read_is_not_admitted(self):
        for bad in (1, 'true', None):
            snapshot = self.snapshot()
            self.set_value(snapshot, 'TheftProtection.GetStopProtectionEnabled', bad)
            with self.assertRaises(RuntimeError):
                h.admit_challenge(snapshot)
        snapshot = self.snapshot()
        next(r for r in snapshot['queries'] if r['name'] == 'TheftProtection.GetStopProtectionEnabled')['operation'] = [4736, 0]
        with self.assertRaises(RuntimeError):
            h.admit_challenge(snapshot)


class ReplyTiming(unittest.IsolatedAsyncioTestCase):
    async def test_image_mismatch_stops_before_challenge_claim(self):
        class Session:
            report = dict(queries=[dict(result=0, text=h.read.VERSION),
                         dict(result=0, value=h.read.SERIAL, payload_hex=h.read.SERIAL.to_bytes(4, 'little').hex())])
            read_status = AsyncMock()
        snapshot = Admission().snapshot(True)
        record = dict(blocks=[])
        with patch.object(h.read, 'keep_awake', return_value=None), \
             patch.object(h.read, 'status_snapshot', return_value=snapshot), \
             patch.object(h.read.verifier, 'read_fingerprint', return_value=b'x'*32):
            with self.assertRaises(RuntimeError):
                await h.baseline(Session(), record, lambda: None, bytes(0x200000))
        self.assertEqual(record['blocks'], [])
        self.assertTrue(record['stop_protection_before'])
        self.assertNotIn('challenge_claimed', record)

    async def test_challenge_has_one_thirty_second_window_and_transaction_matching(self):
        class Client:
            written = bytearray()
            async def write_gatt_char(self, _char, _data, **_kwargs):
                self.written.extend(_data)
                if len(self.written) == int.from_bytes(self.written[2:4], 'little')+4:
                    response = challenge_reply()
                    for offset in range(0, len(response), 20):
                        session.receive(None, response[offset:offset+20])
        record = {}
        session = h.ChallengeSession(Client(), record)
        session.channel = 1
        timeout = asyncio.timeout
        windows = []
        def watch(seconds):
            windows.append(seconds)
            return timeout(seconds)
        with patch.object(h.asyncio, 'timeout', side_effect=watch):
            result = await session.service(4664, 10, b'\2')
        self.assertEqual(len(result), 36)
        self.assertEqual(windows, [10, 30])
        self.assertEqual(len([x for x in record['packet_metadata'] if x['direction'] == 'send']), 1)
        self.assertIn('challenge_reply_elapsed_seconds', record)
        self.assertEqual(record['exchanges'][0]['stage'], 'reply_matched')
        self.assertTrue(record['exchanges'][0]['request_write_complete'])
        self.assertEqual(record['exchanges'][0]['host_write_calls_completed'], 2)
        self.assertEqual(record['exchanges'][0]['notification_chunks'], 3)
        self.assertEqual(record['exchanges'][0]['valid_frames'], 1)

    async def test_transport_timeout_preserves_completed_prefix_and_never_resends(self):
        class Client:
            calls = 0
            async def write_gatt_char(self, *_args, **_kwargs):
                self.calls += 1
                if self.calls == 2:
                    raise TimeoutError('Host write did not complete')
        record, persisted = {}, []
        client = Client()
        session = h.ChallengeSession(client, record, lambda: persisted.append(json.loads(json.dumps(record))))
        session.channel = 1
        with self.assertRaises(TimeoutError):
            await session.service(4664, 10, b'\2')
        row = record['exchanges'][0]
        self.assertEqual(row['failure_stage'], 'host_write')
        self.assertEqual(row['host_write_calls_completed'], 1)
        self.assertFalse(row['request_write_complete'])
        self.assertNotIn('reply_wait_started_at', row)
        self.assertEqual(persisted[-1]['exchanges'][0]['error_type'], 'TimeoutError')
        with self.assertRaises(RuntimeError):
            await session.service(4664, 10, b'\2')
        self.assertEqual(client.calls, 2)

    async def test_stalled_host_write_is_bounded_before_the_reply_window(self):
        class Client:
            async def write_gatt_char(self, *_args, **_kwargs):
                await asyncio.Event().wait()
        record = {}
        session = h.ChallengeSession(Client(), record)
        with patch.object(h, 'WRITE_SECONDS', 0.01):
            with self.assertRaises(TimeoutError):
                await session.service(4664, 10, b'\2')
        row = record['exchanges'][0]
        self.assertEqual(row['failure_stage'], 'host_write')
        self.assertEqual(row['host_write_calls_completed'], 0)
        self.assertLess(row['total_seconds'], 1)

    async def test_reply_timeout_distinguishes_silence_from_buffered_input(self):
        for partial in (False, True):
            with self.subTest(partial_reply=partial):
                class Client:
                    calls = 0
                    async def write_gatt_char(self, *_args, **_kwargs):
                        self.calls += 1
                        if self.calls == 2 and partial:
                            session.receive(None, challenge_reply()[:10])
                record = {}
                session = h.ChallengeSession(Client(), record)
                session.queue.get = AsyncMock(side_effect=TimeoutError('No complete matching reply'))
                with self.assertRaises(TimeoutError):
                    await session.service(4664, 10, b'\2')
                row = record['exchanges'][0]
                self.assertEqual(row['failure_stage'], 'reply_wait')
                self.assertTrue(row['request_write_complete'])
                self.assertEqual(row['valid_frames'], 0)
                self.assertEqual(row['notification_bytes'], 10 if partial else 0)
                self.assertEqual(row['decoder_buffer_bytes'], 10 if partial else 0)

    async def test_wrong_transaction_reply_is_retained_as_headers_then_matching_reply_used(self):
        class Client:
            calls = 0
            async def write_gatt_char(self, *_args, **_kwargs):
                self.calls += 1
                if self.calls == 2:
                    session.receive(None, challenge_reply(2)+challenge_reply(1))
        record = {}
        session = h.ChallengeSession(Client(), record)
        session.channel = 1
        result = await session.service(4664, 10, b'\2')
        self.assertEqual(len(result), 36)
        row = record['exchanges'][0]
        self.assertEqual(row['unmatched_frames'], 1)
        self.assertEqual(row['unmatched_headers'][0]['transaction'], 2)
        self.assertEqual(row['reply_header']['transaction'], 1)
        self.assertNotIn((b'x'*32).hex(), json.dumps(record))

    async def test_cancellation_keeps_uncertain_reply_stage_without_replaying(self):
        class Client:
            write_gatt_char = AsyncMock()
        record = {}
        session = h.ChallengeSession(Client(), record)
        session.queue.get = AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await session.service(4664, 10, b'\2')
        self.assertEqual(record['exchanges'][0]['failure_stage'], 'reply_wait')
        self.assertEqual(record['exchanges'][0]['error_type'], 'CancelledError')
        with self.assertRaises(RuntimeError):
            await session.service(4664, 10, b'\2')


if __name__ == '__main__':
    unittest.main(verbosity=2)
