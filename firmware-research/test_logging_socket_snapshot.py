import gzip
import struct
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import cbor2
import logging_socket_snapshot as h
from test_collector_command_file import (CommandFileFixture, FILE_NAME, LOAD_TYPE,
    LOAD_COMMANDS, GET_COMMAND, COMMAND_OUTPUT_SIZE, RELEASE)
from onboard_logger import inspect_bindings as native


class Snapshot(unittest.TestCase):
    def test_actual_native_parser_accepts_only_fixed_getters_and_maintenance(self):
        image = h.workers.patch.build(h.workers.before.read_bytes())
        vm = CommandFileFixture(image, h.DIAGNOSTIC, name=h.profile.COMMAND_PATH)
        # The 67-byte response template takes more parser work than the
        # earlier short telemetry commands. Keep the same native execution,
        # complete-return and RAM bounds, with a finite larger CPU budget.
        emulate = vm.cpu.emu_start
        vm.cpu.emu_start = lambda *args, **kwargs: emulate(*args, **dict(kwargs, count=600000))
        self.assertEqual(vm.allocate(), (1, 0))
        self.assertEqual(vm.run(LOAD_TYPE, 0, FILE_NAME), 1)
        self.assertEqual(vm.run(LOAD_COMMANDS, 0, FILE_NAME), 1)
        for number, command in enumerate(h.commands()):
            self.assertEqual(vm.run(GET_COMMAND, 0, 0, number, native.OUTPUT), 1)
            raw = bytes(vm.cpu.mem_read(native.OUTPUT, COMMAND_OUTPUT_SIZE))
            args = bytes.fromhex(command['payload'])
            self.assertEqual(struct.unpack_from('<4H', raw, 0x20),
                (40, int(command['msgType']), int(command['subCmd']), len(args)))
            self.assertEqual(raw[0x28:0x28 + len(args)], args)
            self.assertEqual(struct.unpack_from('<H', raw, 0x12C)[0], len(bytes.fromhex(command['expectedRsp'])))
        vm.cpu.mem_write(native.OUTPUT, bytes(2))
        self.assertEqual(vm.run(RELEASE, native.OUTPUT), 1)
        self.assertEqual(len(h.READS), 8)
        self.assertTrue(all(name.split('.')[1].startswith(('Get', 'Is')) for _, _, name, _ in h.READS))
        self.assertEqual(h.commands()[-1], h.profile.commands()[-1])

    def test_decoder_preserves_typed_results_and_rejects_missing_or_invalid_data(self):
        nodes = [dict(ni=0, name='Main', type=40, swVersionString=h.profile.decoder.VERSION)]
        values = {(op[0] << 16) | op[1]: bytes(width) for op, _, _, width in h.READS}
        for minor in (12, 13):
            values[(5092 << 16) | minor] = struct.pack('<I?', 1, True)
        values[(5092 << 16) | 3] = struct.pack('<II', 1, 0)
        values[(5916 << 16) | 42] = (b'192.168.50.20\0'.ljust(16, b'\0') + bytes(46) + bytes((44, 1, 1, 1, 0)))
        values[(h.profile.CONTROL[0] << 16) | h.profile.CONTROL[1]] = struct.pack('<4I', 12, 0, 1, 3 << 8)
        document = dict(swPkgVersion='', cfgPkgVersion='', nodes=nodes, recordings=[
            dict(st=1, ms=5000 * n, rsp=[dict(ni=0, a=dict(s=deepcopy(values)))]) for n in (1, 2)])
        encode = lambda d: gzip.compress(cbor2.dumps(d))
        decoded = h.decode(encode(document))
        self.assertEqual(len(decoded['samples']), 2)
        self.assertEqual(decoded['samples'][0]['values']['Wifi.GetConnectionInfo']['ipv4'], '192.168.50.20')
        self.assertTrue(decoded['samples'][0]['values']['Network.GetAvailable']['available']['raw'])
        self.assertFalse(decoded['telemetry_or_field_credit'])
        for mode in ('missing', 'invalid_bool', 'invalid_ip', 'wrong_node'):
            broken = deepcopy(document)
            fields = broken['recordings'][0]['rsp'][0]['a']['s']
            if mode == 'missing': fields.pop((5092 << 16) | 12)
            if mode == 'invalid_bool': fields[(5092 << 16) | 12] = struct.pack('<IB', 1, 2)
            if mode == 'invalid_ip': fields[(5916 << 16) | 42] = b'invalid'.ljust(67, b'\0')
            if mode == 'wrong_node': broken['nodes'][0]['swVersionString'] = 'other'
            with self.assertRaises((ValueError, RuntimeError)): h.decode(encode(broken))


class Gateway(unittest.IsolatedAsyncioTestCase):
    async def test_default_offline_and_fixed_socket_tls_state(self):
        with patch.object(h, 'execute', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]), 0)
        session = SimpleNamespace(rpc=AsyncMock(return_value=(0, struct.pack('<I?', 1, True))))
        await h.tls(session)
        for reply in ((0, struct.pack('<I?', 1, False)), (0, struct.pack('<I?', 2, True)), (1, b'')):
            session.rpc.return_value = reply
            with self.assertRaises(RuntimeError): await h.tls(session)

    async def test_bad_preimage_never_writes_and_failed_write_closes_without_success(self):
        session = SimpleNamespace(debug=AsyncMock(return_value={'state': 0}), file=AsyncMock())
        with patch.object(h.provision.io, 'read_closed', AsyncMock(return_value=b'wrong')):
            with self.assertRaisesRegex(RuntimeError, 'preimage'):
                await h.replace(session, h.ORIGINAL, h.DIAGNOSTIC, {}, 'snapshot', lambda: None)
        session.file.assert_not_awaited()
        session.file = AsyncMock(side_effect=[(0, b'abcd'), (1, b''), (0, b'')])
        record = {}
        with patch.object(h.provision.io, 'read_closed', AsyncMock(return_value=h.ORIGINAL)):
            with self.assertRaisesRegex(RuntimeError, 'acknowledgement'):
                await h.replace(session, h.ORIGINAL, h.DIAGNOSTIC, record, 'snapshot', lambda: None)
        self.assertEqual(session.file.await_args_list[-1].args, (3, b'abcd'))
        self.assertNotIn('verified', record['profile_writes']['snapshot'])


if __name__ == '__main__':
    unittest.main()
