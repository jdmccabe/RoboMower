import unittest
from unittest.mock import AsyncMock, patch

import logging_network_trace_v2 as h


class DeclaredLogLevel(unittest.IsolatedAsyncioTestCase):
    async def test_metadata_and_real_wrapper_both_encode_one_byte(self):
        from onboard_logger.inspect_bindings import load, Cs, CS_ARCH_ARM, CS_MODE_THUMB, BASE
        image, model = load()
        enum, = [t for t in model['types'] if t['name'] == 'tILog_Level']
        self.assertEqual(enum['type'], 'uint8')
        decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        instructions = [(i.mnemonic, i.op_str) for i in decoder.disasm(image[0x1A88E2:0x1A8902], BASE + 0x1A88E2)]
        self.assertIn(('movs', 'r2, #1'), instructions)
        self.assertTrue(any(op.startswith('strb') for op, _ in instructions))
        self.assertEqual(h.level(b'\0'), 0)
        for value in (bytes(4), b'', b'\1'):
            with self.assertRaises(RuntimeError):
                h.level(value)

    async def test_bad_width_stops_before_owned_file_recovery(self):
        session = type('Fixture', (), {})()
        session.record = {}
        session.rpc = AsyncMock(return_value=(0, bytes(4)))
        with patch.object(h, 'old_ready', new=AsyncMock()), \
             patch.object(h.h, 'replace_profile', new=AsyncMock(side_effect=AssertionError('Mutation'))):
            with self.assertRaises(RuntimeError):
                await h.recovery_ready(session)
            h.h.replace_profile.assert_not_called()

    async def test_verified_recovery_is_not_repeated_and_default_is_offline(self):
        session = type('Fixture', (), {})()
        session.record = dict(known_profile_recovery_verified=True)
        session.rpc = AsyncMock(side_effect=AssertionError('Repeated recovery'))
        with patch.object(h, 'old_ready', new=AsyncMock()):
            await h.recovery_ready(session)
        with patch.object(h.h.provision.login.read, 'BleakClient', side_effect=AssertionError('Hardware')):
            self.assertEqual(h.previous.main([]), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
