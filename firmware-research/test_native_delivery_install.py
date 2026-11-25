"""Complete owner installer against a fake BLE peer; never contacts hardware."""
import asyncio
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import native_delivery_install as install
from ble_status import frame, valid_frame
from test_owner_package_transfer import MemoryFiles, files


def ready(role=0):
    return dict(battery=63, state=2, error=0, driver=0, power=1, fota=1,
                connection=0, auto_fota=0, apply=0, pin_required=0, ready=1, level=role)


def item():
    before = install.owner.IMAGE.read_bytes()
    after = before[:0x1f0800] + b'test' + before[0x1f0804:]
    prepared = files()
    return dict(name=next(iter(prepared)), payload=next(iter(prepared.values())), files=prepared, before=before, after=after,
                before_sha256=sha256(before).hexdigest(), after_sha256=sha256(after).hexdigest())


class Radio:
    """Model only the external radio/filesystem; production framing executes."""
    def __init__(self, target, *, fault=None, state=None):
        self.target, self.image = target, target['before']
        self.state = ready() if state is None else state
        self.fault, self.buffer, self.operations = fault, bytearray(), Counter()
        self.native_files = MemoryFiles(fault=fault)
        self.session = None

    async def write_gatt_char(self, characteristic, raw, response=False):
        self.buffer.extend(raw)
        if len(self.buffer) < 4 or len(self.buffer) < int.from_bytes(self.buffer[2:4], 'little') + 4:
            return
        request, self.buffer = bytes(self.buffer), bytearray()
        assert valid_frame(request)
        channel = int.from_bytes(request[4:8], 'little')
        if request[8] == 0:
            command = request[10]
            if command == 0x14:
                payload = b'\x15' + request[11:15]
            elif command == 8:
                payload = b'\x09\x01\x01'
            else:
                assert command == 2
                payload = b'\3'
            reply = frame(channel, payload, linked=0)
        else:
            op, data = tuple(struct.unpack_from('<HH', request, 12)), request[18:-2]
            self.operations[op] += 1
            code, body = await self.rpc(op, data)
            reply = frame(channel, b'\1' + request[11:12] + struct.pack('<HHBH', *op, code, len(body)) + body)
        # Exercise real receive parsing and transaction correlation in fragments.
        for start in range(0, len(reply), 17):
            self.session.receive(None, reply[start:start+17])

    async def rpc(self, op, data):
        if op == (96, 0): return 0, install.owner.VERSION.encode() + b'\0'
        if op == (4698, 10): return 0, struct.pack('<I', install.owner.SERIAL)
        if op == (4674, 2): return 0, b''
        if op in install.owner.OPS.values():
            name = next(name for name, value in install.owner.OPS.items() if value == op)
            from decode_collector_capture import scalar
            metadata = install.model()
            row, = install.method_index(metadata)[op]
            types = {t['name']: t for t in metadata['types']}
            _, (_, width), _, _ = scalar(row['outParams'][0]['type'], types)
            return 0, self.state[name].to_bytes(width, 'little')
        if op == (5826, 1):
            offset = int(data[-7:-1], 16)
            digest = sha256(self.image[offset:offset+0x4000]).digest()
            return 0, struct.pack('<I', 32) + (bytes(32) if self.fault == 'wrong_image' else digest)
        if op == (4664, 22): return 0, struct.pack('<4I', 5, 5, 5, 5)
        if op == (4664, 4):
            assert data == struct.pack('<H', 1234)
            self.state['level'] = 1
            return 0, b''
        if op in install.FS:
            result = await self.native_files.rpc(op, data)
            if self.fault == 'battery_fell' and self.operations[(4826, 5)] > 0:
                self.state['battery'] = 24
            return result
        if op == install.STAGE:
            assert data == self.target['name'].encode().ljust(196, b'\0')
            assert {name: bytes(raw) for name, raw in self.native_files.data.items()} == self.target['files']
            assert not self.native_files.handles or self.fault == 'lost_stage'
            if self.fault == 'lost_stage': raise TimeoutError('modeled uncertain stage reply')
            return 0, b''
        if op == install.owner.CYCLE:
            assert data == b'\3'
            self.image = self.target['after']
            if self.fault == 'lost_cycle': raise TimeoutError('modeled uncertain restart reply')
            return 0, b''
        raise AssertionError(op)


class InstallerTests(unittest.IsolatedAsyncioTestCase):
    async def run_program(self, target, *, fault=None, state=None, pin='1234', verify_only=False):
        radio = Radio(target, fault=fault, state=state)
        session = install.InstallSession(radio, target, verify_only=verify_only)
        radio.session = session
        if verify_only:
            radio.native_files.data = {name: bytearray(raw) for name, raw in target['files'].items()}
        record = {}
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            try:
                await install.program(session, target, run, record, pin, lambda: None)
            except Exception as error:
                record['failure'] = error
            record['claims'] = [path.name for path in run.glob('*-claim.json')]
        return session, radio, record

    async def test_public_preflight_checks_every_block_without_pin_or_files(self):
        s, radio, record = await self.run_program(item(), pin=None)
        self.assertEqual(record['status'], 'OWNER_LOGGING_PUBLIC_PREFLIGHT_VERIFIED_NOT_SENT')
        self.assertEqual(len(record['before_blocks']), 128)
        self.assertTrue(s.image_verified)
        self.assertFalse(s.login_attempted or s.stage_sent or s.cycle_sent)
        self.assertFalse(record['claims'])
        self.assertFalse(set(radio.operations) & install.FS)

    async def test_complete_transfer_stages_then_restarts_once_after_fresh_full_read(self):
        s, radio, record = await self.run_program(item())
        self.assertIsNone(record.get('failure'))
        self.assertEqual(len(record['pre_stage_blocks']), 128)
        self.assertEqual(radio.operations[install.STAGE], 1)
        self.assertEqual(radio.operations[install.owner.CYCLE], 1)
        self.assertTrue(s.stage_acknowledged and s.cycle_sent)
        self.assertEqual(len(record['claims']), 4)
        self.assertTrue(all(row['verified'] and row['closed'] for row in record['transfer']['files']))
        saved = json.dumps(dict(record=record, transport=s.report))
        self.assertNotIn('1234', saved)
        self.assertNotIn(struct.pack('<H', 1234).hex(), saved)
        self.assertFalse(s.report['received_chunks'])
        self.assertTrue(all(row['payload'] in ('NOT_RETAINED', 'REDACTED') for row in s.report['sent_packets']))

    async def test_restore_verifies_retained_pair_without_writing_it_again(self):
        s, radio, record = await self.run_program(item(), verify_only=True)
        self.assertIsNone(record.get('failure'))
        self.assertEqual(radio.operations[(4826, 5)], 0)
        self.assertTrue(s.stage_acknowledged and s.cycle_sent)

    async def test_wrong_image_or_unsafe_state_prevents_owner_login_and_all_files(self):
        for key, value in (('battery',24), ('driver',1), ('state',6), ('pin_required',1), ('error',1)):
            current = ready(); current[key] = value
            s, radio, record = await self.run_program(item(), state=current)
            self.assertIsInstance(record['failure'], RuntimeError, key)
            self.assertFalse(s.login_attempted or s.stage_sent or s.cycle_sent)
            self.assertFalse(set(radio.operations) & install.FS)
        s, radio, record = await self.run_program(item(), fault='wrong_image')
        self.assertIsInstance(record['failure'], RuntimeError)
        self.assertFalse(s.login_attempted or s.stage_sent or s.cycle_sent)

    async def test_failed_copy_or_falling_battery_never_stages_or_restarts(self):
        for fault in ('bad_read', 'write_reply_lost', 'open_reply_lost', 'close_reply_lost', 'battery_fell'):
            s, radio, record = await self.run_program(item(), fault=fault)
            self.assertIn('failure', record, fault)
            self.assertFalse(s.stage_sent or s.cycle_sent, fault)
            self.assertEqual(radio.operations[install.STAGE], 0, fault)

    async def test_uncertain_stage_or_cycle_is_never_replayed(self):
        for fault in ('lost_stage', 'lost_cycle'):
            s, radio, record = await self.run_program(item(), fault=fault)
            self.assertIsInstance(record['failure'], TimeoutError)
            self.assertTrue(s.stage_sent)
            self.assertEqual(radio.operations[install.STAGE], 1)
            self.assertEqual(radio.operations[install.owner.CYCLE], int(fault == 'lost_cycle'))
            with self.assertRaises(RuntimeError):
                await s.rpc(install.STAGE, s.stage_argument)
            if fault == 'lost_cycle':
                with self.assertRaises(RuntimeError): await s.rpc(install.owner.CYCLE, b'\3')

    async def test_unprepared_files_vendor_auth_unsigned_stage_settings_and_motion_are_denied(self):
        target = item()
        s = install.InstallSession(None, target)
        s.identity_verified = s.image_verified = s.operator_verified = s.login_attempted = True
        s.channel = 1
        for op, raw in [((4826,5),b'x'), ((4664,10),b'\2'), ((4664,11),bytes(256)),
                        ((4842,9),bytes(196)), (install.STAGE,s.stage_argument),
                        (install.RETIRE,b''), ((4736,2),b'\0'), ((4562,0),b'')]:
            with self.assertRaises(RuntimeError, msg=str(op)):
                s.prepare_request(frame(1,b'\0\xaf'+struct.pack('<HHH',*op,len(raw))+raw))

    async def test_retirement_requires_exact_observed_owned_stage_and_is_one_shot(self):
        s = install.InstallSession(None, item())
        s.identity_verified = s.image_verified = True
        s.channel = 1
        with self.assertRaises(RuntimeError): s.arm_retirement(ready())
        s.owned_stage_verified = True
        s.arm_retirement(ready())
        request = frame(1,b'\0\xaf'+struct.pack('<HHH',*install.RETIRE,0))
        s.prepare_request(request)
        with self.assertRaises(RuntimeError): s.prepare_request(request)
        self.assertTrue(s.retire_sent)


if __name__ == '__main__':
    unittest.main()
