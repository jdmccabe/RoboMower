"""Fake framed peer; real predicates, fingerprint checks, auth flow and cleanup.

No BLE client, listener, signing key or owner database is opened.
"""
import asyncio
from copy import deepcopy
from hashlib import sha256
import json
import struct
import unittest
from unittest.mock import Mock, patch

import stock_wifi_service_connection as protocol
from ble_status import frame


TARGET = protocol.target_endpoint('192.168.20.2', 50000)
IMAGE = protocol.patch.build(protocol.patch.original.BASELINE.read_bytes())


class Peer(protocol.ConnectionSession):
    def __init__(self):
        super().__init__(object(), TARGET)
        self.level, self.endpoint = 0, protocol.ORIGINAL
        self.sent, self.bad_image, self.fail_check, self.fail_redirect = [], False, False, False
        self.values = {tuple(row['operation']): row['gate'].get('equals', 75)
                       for row in protocol.definitions()['methods']}
        self.values[(4664, 12)] = True

    async def exchange(self, packet, predicate):
        packet = self.prepare_request(packet)
        self.report['sent_packets'].append(packet.hex())
        operation = struct.unpack_from('<HH', packet, 12)
        data = packet[18:-2]
        self.sent.append((operation, data))
        if operation == (96, 0):
            content = protocol.VERSION.encode()+b'\0'
        elif operation == (4698, 10):
            content = struct.pack('<I', protocol.SERIAL)
        elif operation == (4664, 0):
            content = bytes([self.level])
        elif operation == (4664, 22):
            content = struct.pack('<4I', 3, 3, 3, 3)
        elif operation == (4664, 10):
            content = struct.pack('<I', 2)+bytes(32)
        elif operation == (4664, 11):
            self.level, content = 2, b'\1'
        elif operation == (4664, 15):
            self.level, content = 0, b''
        elif operation == (5296, 5):
            content = self.endpoint
        elif operation == (5296, 4):
            self.endpoint, content = data, b''
            if data == TARGET and self.fail_redirect:
                raise TimeoutError('Lost redirect acknowledgement')
        elif operation == protocol.CHECK:
            if self.fail_check:
                raise TimeoutError('Lost check acknowledgement')
            content = b''
        elif operation == (5826, 1):
            offset = int(data[-7:-1], 16)
            digest = sha256(IMAGE[offset:offset+0x4000]).digest()
            if self.bad_image:
                digest = bytes(32)
            content = struct.pack('<I', 32)+digest
        elif operation == (4674, 2):
            content = b''
        else:
            row, = (row for row in protocol.definitions()['methods'] if tuple(row['operation']) == operation)
            content = int(self.values[operation]).to_bytes(row['outputs'][0][2], 'little')
        reply = frame(self.channel, b'\1'+packet[11:12]+struct.pack('<HHBH', *operation, 0, len(content))+content)
        assert self.response_matches(packet, reply, predicate)
        return reply


class Observer:
    def __init__(self):
        self.started = self.closed = False
        self.target = TARGET
        self.error = None
        self.reply = {'status': 'WIFI_VERSION_READ_VERIFIED', 'version': protocol.VERSION}

    async def start(self):
        self.started = True

    async def result(self):
        if self.error:
            raise self.error
        return self.reply

    async def close(self):
        self.closed = True


class SessionScopeTests(unittest.TestCase):
    def test_no_pin_helper_and_only_one_armed_check(self):
        session = Peer()
        self.assertFalse(hasattr(session, 'request'))
        self.assertFalse(hasattr(session, 'check'))
        request = lambda op, data=b'': frame(session.channel, b'\0\xaf'+struct.pack('<HHH', *op, len(data))+data)
        for op, data in (((4664, 4), b'\0\0'), ((4842, 1), b''), ((4562, 0), b''),
                         ((4826, 5), b'x'), (protocol.CHECK, b''), ((5296, 4), bytes(102))):
            with self.assertRaises(RuntimeError):
                session.prepare_request(request(op, data))
        session.check_permitted = True
        session.prepare_request(request(protocol.CHECK))
        with self.assertRaises(RuntimeError):
            session.prepare_request(request(protocol.CHECK))

    def test_private_endpoint_is_canonical_and_cannot_use_a_pin_or_low_port(self):
        for host, port in (('127.0.0.1', 50000), ('192.168.01.2', 50000), ('192.168.1.2', 443),
                           ('192.168.1.2', True)):
            with self.assertRaises((ValueError, RuntimeError)):
                protocol.target_endpoint(host, port)


class TransactionTests(unittest.IsolatedAsyncioTestCase):
    def key(self):
        return Mock(sign=Mock(return_value=b'\x55'*256))

    async def test_mismatched_listener_stops_before_any_mower_request(self):
        session, observer = Peer(), Observer()
        observer.target = protocol.target_endpoint('192.168.20.3', 50000)
        with self.assertRaisesRegex(RuntimeError, 'listener differs'):
            await protocol.check_connection(session, self.key(), observer, {}, lambda: None)
        self.assertFalse(session.sent)
        self.assertFalse(observer.started)

    async def test_full_before_after_verification_service_check_and_exact_cleanup(self):
        session, observer, record, saved = Peer(), Observer(), {}, []
        result = await protocol.check_connection(session, self.key(), observer, record,
                                                  lambda: saved.append(deepcopy(record)))
        self.assertEqual(result['status'], 'SERVICE_WIFI_CONNECTION_VERIFIED_CLEAN')
        self.assertEqual(len(result['before_blocks']), 128)
        self.assertEqual(len(result['after_blocks']), 128)
        self.assertTrue(observer.started and observer.closed)
        self.assertEqual(session.endpoint, protocol.ORIGINAL)
        self.assertEqual(session.level, 0)
        self.assertEqual(sum(op == protocol.CHECK for op, _ in session.sent), 1)
        self.assertNotIn((4664, 4), [op for op, _ in session.sent])
        self.assertNotIn((b'\x55'*256).hex(), json.dumps(session.report))
        self.assertTrue(any(row['redirect_claimed'] and not row['check_claimed'] for row in saved))

    async def test_lost_redirect_or_check_is_not_replayed_and_primary_error_survives(self):
        for failure, expected_checks in (('fail_redirect', 0), ('fail_check', 1)):
            session, observer, record = Peer(), Observer(), {}
            setattr(session, failure, True)
            with self.assertRaisesRegex(TimeoutError, 'Lost'):
                await protocol.check_connection(session, self.key(), observer, record, lambda: None)
            self.assertEqual(session.endpoint, protocol.ORIGINAL)
            self.assertEqual(session.level, 0)
            self.assertTrue(observer.closed)
            self.assertEqual(record['status'], 'SERVICE_WIFI_CONNECTION_FAILED_CLEAN')
            self.assertEqual(sum(op == protocol.CHECK for op, _ in session.sent), expected_checks)
            self.assertEqual(sum(op == (5296, 4) and data == TARGET for op, data in session.sent), 1)

    async def test_wrong_image_or_unsafe_state_stops_before_auth_or_observer(self):
        for bad in ('image', 'paused', 'battery', 'pin', 'noncanonical_bool'):
            session, observer, record = Peer(), Observer(), {}
            if bad == 'image':
                session.bad_image = True
            else:
                op, value = {'paused': ((4586, 2), 5), 'battery': ((4106, 20), 24),
                             'pin': ((4736, 1), True), 'noncanonical_bool': ((4664, 12), 2)}[bad]
                session.values[op] = value
            with self.assertRaises(RuntimeError):
                await protocol.check_connection(session, self.key(), observer, record, lambda: None)
            self.assertFalse(observer.started)
            self.assertFalse(session.auth_started)
            self.assertFalse(record['logout_verified'])
            self.assertFalse(any(op in ((4664, 10), (5296, 4), protocol.CHECK) for op, _ in session.sent))

    async def test_unobserved_lan_or_changed_endpoint_cannot_pass(self):
        for bad in ('wrong_version', 'endpoint_changed'):
            session, observer, record = Peer(), Observer(), {}
            if bad == 'wrong_version':
                observer.reply['version'] = 'another-image'
            else:
                async def changed():
                    session.endpoint = protocol.target_endpoint('192.168.20.99', 50001)
                    raise TimeoutError('LAN unavailable')
                observer.result = changed
            with self.assertRaises((RuntimeError, TimeoutError)):
                await protocol.check_connection(session, self.key(), observer, record, lambda: None)
            self.assertTrue(observer.closed)
            if bad == 'endpoint_changed':
                self.assertEqual(record['status'], 'SERVICE_WIFI_CONNECTION_UNCERTAIN')
                self.assertFalse(record['endpoint_restored'])
                self.assertFalse(any(op == (5296, 4) and data == protocol.ORIGINAL for op, data in session.sent))
            else:
                self.assertEqual(record['status'], 'SERVICE_WIFI_CONNECTION_FAILED_CLEAN')

    async def test_missing_lan_response_times_out_and_still_restores(self):
        session, observer, record = Peer(), Observer(), {}
        async def never_finishes():
            await asyncio.Event().wait()
        observer.result = never_finishes
        with patch.object(protocol, 'OBSERVER_RESULT_SECONDS', .01):
            with self.assertRaises(TimeoutError):
                await protocol.check_connection(session, self.key(), observer, record, lambda: None)
        self.assertEqual(record['status'], 'SERVICE_WIFI_CONNECTION_FAILED_CLEAN')
        self.assertEqual(session.endpoint, protocol.ORIGINAL)
        self.assertEqual(session.level, 0)
        self.assertTrue(observer.closed)
        self.assertEqual(sum(op == protocol.CHECK for op, _ in session.sent), 1)

    async def test_cancellation_is_not_reported_as_a_verified_connection(self):
        session, observer, record = Peer(), Observer(), {}
        async def cancelled():
            raise asyncio.CancelledError()
        observer.result = cancelled
        with self.assertRaises(asyncio.CancelledError):
            await protocol.check_connection(session, self.key(), observer, record, lambda: None)
        self.assertEqual(record['status'], 'SERVICE_WIFI_CONNECTION_CANCELLED_CLEAN')
        self.assertNotIn('lan_result', record)
        self.assertNotIn('after_blocks', record)
        self.assertEqual(session.endpoint, protocol.ORIGINAL)
        self.assertEqual(session.level, 0)
        self.assertTrue(observer.closed)


if __name__ == '__main__':
    unittest.main(verbosity=2)
