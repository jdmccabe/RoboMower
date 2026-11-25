import unittest

from pico_raw_stream import stdout_lines


class Serial:
    def __init__(self, parts):
        self.parts = list(parts)
        self.reads = []

    @property
    def in_waiting(self):
        return len(self.parts[0]) if self.parts else 0

    def read(self, n):
        self.reads.append(n)
        if not self.parts:
            return b""
        data, rest = self.parts[0][:n], self.parts[0][n:]
        if rest:
            self.parts[0] = rest
        else:
            self.parts.pop(0)
        return data


class RawStreamTests(unittest.TestCase):
    def test_arbitrary_packet_boundaries(self):
        data = b"first\r\nsecond\nlast\x04\x04>"
        for size in (1, 2, 3, 7, len(data)):
            port = Serial([data[n:n+size] for n in range(0, len(data), size)])
            self.assertEqual(list(stdout_lines(port)), ["first\r\n", "second\n", "last"])

    def test_available_data_is_batched(self):
        port = Serial([b"x" * 1000 + b"\n\x04\x04>"])
        self.assertEqual(len(list(stdout_lines(port))[0]), 1001)
        self.assertEqual(len(port.reads), 1)
        self.assertGreater(port.reads[0], 1000)

    def test_stderr_is_not_mistaken_for_success(self):
        port = Serial([b"partial\n\x04Trace", b"back\n\x04>"])
        output = stdout_lines(port)
        self.assertEqual(next(output), "partial\n")
        with self.assertRaisesRegex(RuntimeError, "Traceback"):
            list(output)

    def test_missing_eot_times_out(self):
        with self.assertRaises(TimeoutError):
            list(stdout_lines(Serial([]), idle_timeout=0))


if __name__ == "__main__":
    unittest.main()
