"""Signed archive ownership, exact delete scope and uncertain-outcome guards."""
import asyncio
from contextlib import redirect_stdout
import io
import struct
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import owner_logging_storage_cleanup as h
from ble_status import frame, valid_frame


def packet(op, data=b''):
    return frame(7, b'\0\xaf' + struct.pack('<HHH', *op, len(data)) + data)


def state():
    return dict(battery=30, state=2, error=0, driver=0, power=1, fota=1, connection=0,
                auto_fota=0, apply=0, pin_required=0, ready=1, level=0)


class Peer:
    def __init__(self, fail=False, entries=None):
        self.services = SimpleNamespace(get_characteristic=lambda _: SimpleNamespace(properties=['write']))
        self.fail, self.buffer, self.calls = fail, bytearray(), []
        self.files = dict(entries or {})

    async def write_gatt_char(self, uuid, raw, response=False):
        if self.fail:
            raise TimeoutError('Modeled ambiguous request write')
        self.buffer.extend(raw)
        if len(self.buffer) < 4 or len(self.buffer) < int.from_bytes(self.buffer[2:4], 'little') + 4:
            return
        request = bytes(self.buffer); self.buffer.clear()
        assert valid_frame(request)
        op, data = tuple(struct.unpack_from('<HH', request, 12)), request[18:-2]
        self.calls.append((op, data))
        if op == (4826, 9):
            name = data[1:-1].decode()
            code, body = 0, b'\0' + struct.pack('<III', self.files[name]['bytes'], 1, 2) + name.encode() + b'\0'
        elif op == (5826, 1):
            name = data[3:-1].decode()
            code, body = 0, struct.pack('<I', 32) + bytes.fromhex(self.files[name]['sha256'])
        elif op == (4826, 7):
            del self.files[data[1:-1].decode()]
            code, body = 0, b''
        elif op == (4826, 11):
            code, body = 0, b'HAND'
        elif op == (4826, 13):
            code, body = 1, b''
        elif op == (4826, 12):
            code, body = 0, b''
        else:
            raise AssertionError('Unexpected fake filesystem operation')
        reply = frame(7, b'\1' + request[11:12] + struct.pack('<HHBH', *op, code, len(body)) + body)
        self.session.receive(None, reply)


def session(peer=None):
    peer = peer or Peer()
    result = h.CleanupSession(peer, h.backups())
    peer.session = result
    result.channel = 7; result.identity_verified = result.image_verified = True
    return result


class Guards(unittest.TestCase):
    def test_existing_owner_signed_archives_and_current_sources_are_disjoint(self):
        entries = h.backups()
        self.assertEqual(set(entries), h.NAMES)
        self.assertEqual(len(entries), 16)
        self.assertEqual(sum(r['bytes'] for r in entries.values()), 2157312)
        self.assertFalse(h.NAMES.intersection(h.PROTECTED))
        with patch.object(h.host.install, 'BleakClient', side_effect=AssertionError('Hardware')), redirect_stdout(io.StringIO()):
            self.assertEqual(h.main([]), 0)

    def test_authentication_map_settings_recovery_format_and_gc_are_blocked(self):
        requests = [((4664, 4), b'\0\0'), ((4664, 10), b'\2'), (h.host.owner.CYCLE, b'\3'),
                    ((4842, 1), bytes(196)), ((4736, 2), b'\0'), ((4956, 1), b'\0'),
                    ((4956, 2), b'\0\1'), ((4826, 14), b'\0'),
                    ((4826, 7), b'\0Configs/map.jbor\0'), ((4826, 11), b'\0\0')]
        requests += [((4826, 7), b'\0' + n.encode() + b'\0') for n in h.PROTECTED]
        for op, data in requests:
            with self.subTest(op=op, data=data), self.assertRaises(RuntimeError):
                session().prepare_request(packet(op, data))

    def test_all_remote_archives_and_fresh_qualified_state_are_required(self):
        s = session(); name = sorted(h.NAMES)[0]
        for verified in (set(), set(h.NAMES) - {name}):
            s.verified = verified
            with self.assertRaises(RuntimeError):
                s.arm_remove(name, state())
        s.verified = set(h.NAMES)
        for field, value in (('battery', 24), ('driver', 1), ('error', 1), ('level', 1), ('state', 6), ('pin_required', 2)):
            bad = dict(state(), **{field: value})
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                s.arm_remove(name, bad)
        s.arm_remove(name, state()); s.remove_until = time.monotonic() - 1
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet((4826, 7), b'\0' + name.encode() + b'\0'))

    def test_file_cleanup_accepts_pin_protection_on_but_installer_still_rejects_it(self):
        s = session(); name = sorted(h.NAMES)[0]; s.verified = set(h.NAMES)
        protected = dict(state(), pin_required=1)
        s.arm_remove(name, protected)
        self.assertTrue(valid_frame(s.prepare_request(packet((4826, 7), b'\0' + name.encode() + b'\0'))))
        self.assertEqual(protected['pin_required'], 1)
        with self.assertRaises(RuntimeError):
            h.host.install.admit(protected, 0)

    def test_removal_claim_is_consumed_before_ack_and_cannot_be_rearmed(self):
        s = session(); name = sorted(h.NAMES)[0]; s.verified = set(h.NAMES)
        request = packet((4826, 7), b'\0' + name.encode() + b'\0')
        with self.assertRaises(RuntimeError):
            s.prepare_request(request)
        s.arm_remove(name, state()); self.assertTrue(valid_frame(s.prepare_request(request)))
        self.assertIn(name, s.removed)
        with self.assertRaises(RuntimeError):
            s.prepare_request(request)
        with self.assertRaises(RuntimeError):
            s.arm_remove(name, state())

    def test_image_and_exact_stat_hash_scope_are_enforced(self):
        s = session(); image_hash = next(x for x in s.allowed if x[0] == (5826, 1))
        s.image_verified = False
        self.assertTrue(valid_frame(s.prepare_request(packet(*image_hash))))
        self.assertIn(image_hash, s.allowed)
        for op, data in (((4826, 9), b'\0' + sorted(h.NAMES)[0].encode() + b'\0'),
                         ((5826, 1), b'\1\0\0Settings/anything\0')):
            with self.assertRaises(RuntimeError):
                s.prepare_request(packet(op, data))


class Replies(unittest.IsolatedAsyncioTestCase):
    loop_factory = asyncio.SelectorEventLoop

    async def test_all_archives_are_verified_over_framed_rpc_before_exact_delete(self):
        peer = Peer(entries=h.backups()); s = session(peer)
        for name in sorted(h.NAMES):
            row = await s.verify_file(name)
            self.assertEqual(row['sha256'], s.entries[name]['sha256'])
        self.assertEqual(s.verified, h.NAMES)
        self.assertTrue(all(op != (4826, 7) for op, _ in peer.calls))
        name = sorted(h.NAMES)[0]; s.arm_remove(name, dict(state(), pin_required=1))
        self.assertEqual(await s.raw((4826, 7), b'\0' + name.encode() + b'\0'), (0, b''))
        await s.absent(name)
        self.assertNotIn(name, peer.files)
        self.assertEqual(len(peer.files), 15)
        self.assertEqual(sum(op == (4826, 7) for op, _ in peer.calls), 1)

    async def test_wrong_remote_hash_prevents_any_verified_removal(self):
        s = session(); name = sorted(h.NAMES)[0]
        raw_stat = b'\0' + struct.pack('<III', s.entries[name]['bytes'], 1, 2) + name.encode() + b'\0'
        calls = []
        async def rpc(op, data):
            calls.append((op, data))
            return raw_stat if op == (4826, 9) else struct.pack('<I', 32) + bytes(32)
        s.rpc = rpc
        with self.assertRaises(RuntimeError):
            await s.verify_file(name)
        self.assertFalse(s.verified or s.removed)
        self.assertEqual([op for op, _ in calls], [(4826, 9), (5826, 1)])

    async def test_uncertain_request_cannot_repeat_delete(self):
        peer = Peer(fail=True); s = session(peer); name = sorted(h.NAMES)[0]
        s.verified = set(h.NAMES); s.arm_remove(name, state())
        with self.assertRaises(TimeoutError):
            await s.raw((4826, 7), b'\0' + name.encode() + b'\0')
        self.assertIn(name, s.removed)
        with self.assertRaises(RuntimeError):
            await s.raw((4826, 7), b'\0' + name.encode() + b'\0')

    async def test_absence_check_uses_only_known_handle_and_closes_once(self):
        peer = Peer(); s = session(peer); name = sorted(h.NAMES)[0]; s.removed.add(name)
        await s.absent(name)
        self.assertEqual(peer.calls, [((4826, 11), b'\0' + name.encode() + b'\0'),
                                      ((4826, 13), b'HAND'), ((4826, 12), b'HAND')])
        self.assertIsNone(s.listing)
        with self.assertRaises(RuntimeError):
            s.prepare_request(packet((4826, 12), b'HAND'))


if __name__ == '__main__':
    unittest.main()
