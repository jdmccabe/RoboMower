import struct
import unittest
from unittest.mock import AsyncMock, patch

from ble_status import frame
import logging_tls_trial as h
from test_collector_command_file import (CommandFileFixture, FILE_NAME, LOAD_TYPE,
    LOAD_COMMANDS, GET_COMMAND, COMMAND_OUTPUT_SIZE, RELEASE)
from onboard_logger import inspect_bindings as native


class Profiles(unittest.TestCase):
    def test_native_parser_accepts_all_fixed_programs_on_the_current_image(self):
        image = h.workers.patch.build(h.workers.before.read_bytes())
        for mode in h.profile.MODES:
            vm = CommandFileFixture(image, h.PROGRAMS[mode], name=h.profile.collector.COMMAND_PATH)
            self.assertEqual(vm.allocate(), (1, 0))
            self.assertEqual(vm.run(LOAD_TYPE, 0, FILE_NAME), 1)
            self.assertEqual(vm.run(LOAD_COMMANDS, 0, FILE_NAME), 1)
            for number, command in enumerate(h.profile.commands(mode)):
                self.assertEqual(vm.run(GET_COMMAND, 0, 0, number, native.OUTPUT), 1)
                raw = bytes(vm.cpu.mem_read(native.OUTPUT, COMMAND_OUTPUT_SIZE))
                payload = bytes.fromhex(command['payload'])
                self.assertEqual(struct.unpack_from('<4H', raw, 0x20),
                    (40, int(command['msgType']), int(command['subCmd']), len(payload)))
                self.assertEqual(raw[0x28:0x28 + len(payload)], payload)
                self.assertEqual(struct.unpack_from('<H', raw, 0x12C), (0,))
            vm.cpu.mem_write(native.OUTPUT, bytes(2))
            self.assertEqual(vm.run(RELEASE, native.OUTPUT), 1)

    def test_only_tls_pair_owned_disconnect_and_original_profile_are_available(self):
        for mode in h.profile.MODES:
            commands = h.profile.commands(mode)
            expected = h.profile.network.DISCONNECT if mode == 'disconnect' else h.profile.TLS
            self.assertEqual([(int(c['msgType']), int(c['subCmd'])) for c in commands], [expected, (5612, 2)])
            if mode != 'disconnect':
                self.assertEqual(bytes.fromhex(commands[0]['payload']), struct.pack('<I?', 1, mode == 'tls_on'))
            self.assertEqual(bytes.fromhex(commands[1]['payload']), struct.pack('<I', 8))
            self.assertTrue(h.permitted(h.ORIGINAL, h.PROGRAMS[mode]))
            self.assertTrue(h.permitted(h.PROGRAMS[mode], h.ORIGINAL))
        self.assertFalse(h.permitted(h.ORIGINAL, b'arbitrary'))
        self.assertFalse(h.permitted(h.PROGRAMS['tls_off'], h.PROGRAMS['tls_on']))
        with self.assertRaises(ValueError): h.profile.commands('arbitrary')


class Gateway(unittest.IsolatedAsyncioTestCase):
    async def test_default_never_opens_bluetooth_or_listener(self):
        with patch.object(h, 'execute', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)

    async def test_pc_cannot_send_a_direct_tls_setter_even_when_armed(self):
        session = h.Session(None, h.provision.initial_record(), lambda: None)
        data = struct.pack('<I?', 1, False)
        session.extra = h.profile.TLS, data
        packet = frame(9, b'\0\xaf' + struct.pack('<HHH', *h.profile.TLS, len(data)) + data)
        with self.assertRaisesRegex(RuntimeError, 'No direct PC TLS setter'):
            session.prepare_request(packet)

    async def test_tls_read_requires_exact_socket_boolean_and_success(self):
        for flag in (False, True):
            self.assertEqual(h.decode_tls(0, struct.pack('<I?', 1, flag)), flag)
        for code, raw in ((1, struct.pack('<I?', 1, True)), (0, b'\1'),
                          (0, struct.pack('<I?', 2, True)), (0, struct.pack('<IB', 1, 2))):
            with self.assertRaises(RuntimeError): h.decode_tls(code, raw)

    async def test_bad_preimage_never_writes_and_failed_write_closes_without_success(self):
        from types import SimpleNamespace
        session = SimpleNamespace(debug=AsyncMock(return_value={'state': 6}), file=AsyncMock())
        with self.assertRaisesRegex(RuntimeError, 'Idle'):
            await h.replace(session, h.ORIGINAL, h.PROGRAMS['tls_off'], {}, 'off', lambda: None)
        session.file.assert_not_awaited()
        session.debug.return_value = {'state': 0}
        with patch.object(h.provision.io, 'read_closed', AsyncMock(return_value=b'wrong')):
            with self.assertRaisesRegex(RuntimeError, 'preimage'):
                await h.replace(session, h.ORIGINAL, h.PROGRAMS['tls_off'], {}, 'off', lambda: None)
        session.file.assert_not_awaited()
        session.file = AsyncMock(side_effect=[(0, b'abcd'), (1, b''), (0, b'')])
        record = {}
        with patch.object(h.provision.io, 'read_closed', AsyncMock(return_value=h.ORIGINAL)):
            with self.assertRaisesRegex(RuntimeError, 'acknowledgement'):
                await h.replace(session, h.ORIGINAL, h.PROGRAMS['tls_off'], record, 'off', lambda: None)
        self.assertEqual(session.file.await_args_list[-1].args, (3, b'abcd'))
        self.assertNotIn('verified', record['profile_writes']['off'])


if __name__ == '__main__':
    unittest.main()
