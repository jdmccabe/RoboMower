"""Offline argument and response checks for the fixed management reader."""
import struct
import unittest
import read_collector_management as reader


class ManagementReaderTests(unittest.TestCase):
    def test_exact_schema_and_restricted_arguments(self):
        self.assertEqual(len(reader.patch.audit_model()), 11)
        for op in reader.patch.GLOBAL_GETTERS:
            reader.audit(op, b'')
            with self.assertRaises(RuntimeError):
                reader.audit(op, bytes(4))
        for op in reader.patch.CHANNEL_GETTERS:
            for channel in (8, 9):
                reader.audit(op, struct.pack('<I', channel))
            for channel in (0, 7, 10, 0xFFFFFFFF):
                with self.assertRaises(RuntimeError):
                    reader.audit(op, struct.pack('<I', channel))
        for op in ((5412, 8), (5412, 9), (5412, 14), (5612, 1), (4826, 5), (4664, 4), (4562, 0)):
            with self.assertRaises(RuntimeError):
                reader.audit(op, b'')
        with self.assertRaises(RuntimeError):
            reader.audit((4664, 10), b'\3')

    def test_native_cfg_layout_flags_and_exact_length(self):
        raw = struct.pack('<4IH3B64s', 1000, 30, 4, 1, 123, 1, 0, 1, b'OwnerTelemetry')
        result = reader.decode_reply((5412, 7), raw)
        self.assertEqual(result['msRepeatTime'], 1000)
        self.assertEqual(result['numLogFiles'], 4)
        self.assertEqual(result['sequenceCounterId'], 123)
        self.assertEqual(result['basepathName'], 'OwnerTelemetry')
        for invalid in (raw[:-1], raw + b'\0', raw[:18] + b'\2' + raw[19:], raw[:21] + b'x'*64):
            with self.assertRaises(RuntimeError):
                reader.decode_reply((5412, 7), invalid)

    def test_boolean_count_state_and_raw_debug_are_explicit(self):
        self.assertIs(reader.decode_reply((5412, 12), b'\0'), False)
        self.assertEqual(reader.decode_reply((5412, 5), struct.pack('<I', 10)), 10)
        for invalid in (b'', b'\2', b'\0\0'):
            with self.assertRaises(RuntimeError):
                reader.decode_reply((5412, 0), invalid)
        self.assertEqual(reader.decode_reply((5612, 0), b'abc')['encoding'], 'raw_native_reply')


if __name__ == '__main__':
    unittest.main(verbosity=2)
