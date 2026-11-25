"""Read-only native-schema and forbidden-operation checks, no hardware."""
import struct
import unittest
from unittest.mock import patch

from ble_status import Session, frame
import capture_recovery_state as capture


class Gates(unittest.TestCase):
    def test_fixed_catalogue_is_zero_argument_and_public_or_service(self):
        self.assertEqual(len(set(capture.OPS)), 33)
        for op in capture.OPS:
            m = capture.method(op)
            self.assertFalse(m['inParams'])
            self.assertTrue(m['outParams'])
        for op in ((4586, 4), (4586, 9), (4466, 19), (4466, 20), (4464, 7), (5100, 1), (4736, 2)):
            with self.assertRaises(RuntimeError):
                capture.method(op)

    def test_multi_boolean_outputs_preserve_independent_latches(self):
        values = capture.decode((4466, 15), bytes((1, 0, 0)))
        self.assertEqual({k: v['value'] for k, v in values.items()}, dict(active=True, lift10s=False, upsideDown=False))
        for bad in (b'\0', b'\0\0\0\0', b'\2\0\0'):
            with self.assertRaises(RuntimeError):
                capture.decode((4466, 15), bad)

    def test_native_state_enum_and_uint32_error_widths(self):
        self.assertEqual(capture.decode((4586, 100), b'\2')['state']['enum'], 'MOWERAPP_INTSTATE_STOPPED')
        self.assertEqual(capture.decode((4586, 6), bytes(4))['errorCode']['value'], 0)
        with self.assertRaises(RuntimeError):
            capture.decode((4586, 6), b'\0')

    def test_wire_guard_rejects_commands_and_getter_arguments(self):
        obj = object.__new__(capture.RecoverySession)
        for op in ((4586, 4), (4586, 9), (4466, 19), (4464, 7), (4562, 0), (4664, 4), (4674, 2), (4842, 1)):
            with self.assertRaises(RuntimeError):
                obj.prepare_request(frame(7, b'\0\xaf' + struct.pack('<HHH', *op, 0)))
        with self.assertRaises(RuntimeError):
            obj.prepare_request(frame(7, b'\0\xaf' + struct.pack('<HHH', 4466, 15, 1) + b'\0'))
        with patch.object(Session, 'prepare_request', return_value=b'accepted'):
            self.assertEqual(obj.prepare_request(frame(7, b'\0\xaf' + struct.pack('<HHH', 4466, 15, 0))), b'accepted')


class SecretPaths(unittest.IsolatedAsyncioTestCase):
    async def test_inherited_operator_pin_helpers_are_disabled(self):
        for method in ('request', 'check'):
            with self.assertRaises(RuntimeError):
                await getattr(capture.RecoverySession, method)(object(), 4664, 4)


if __name__ == '__main__':
    unittest.main(verbosity=2)
