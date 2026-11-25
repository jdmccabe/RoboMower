"""Host simulation of actual scanner control flow and GPIO bit transactions."""
import unittest

import pico_swd_id_scan as scan


def frame(word=scan.EXPECTED_DPIDR, parity=None, ack=1):
    bits = [(ack >> index) & 1 for index in range(3)]
    if ack == 1:
        bits += [(word >> index) & 1 for index in range(32)]
        bits += [scan.parity32(word) if parity is None else parity]
    return bits


class PinBank:
    def __init__(self, bits):
        self.bits = iter(bits)
        self.pins = {}
        self.host_bits = []
        self.events = []
        self.read_count = 0
        bank = self

        class Pin:
            IN = 0
            OUT = 1

            def __new__(cls, gpio, mode, **kwargs):
                obj = super().__new__(cls)
                obj.gpio = gpio
                obj.level = 0
                bank.pins[gpio] = obj
                obj.init(mode, **kwargs)
                return obj

            def init(self, mode, pull=None, value=None):
                self.mode = mode
                if value is not None:
                    self.level = value
                bank.events.append(("mode", self.gpio, mode, value, pull))

            def value(self, value=None):
                if value is None:
                    if self.mode != self.IN:
                        raise AssertionError("Read while host drives the data wire")
                    bank.read_count += 1
                    return next(bank.bits)
                if self.mode != self.OUT:
                    raise AssertionError("Write while GPIO is an input")
                self.level = value
                bank.events.append(("write", self.gpio, value))
                if self.gpio == 0 and value == 1:
                    data = bank.pins[1]
                    if data.mode == self.OUT:
                        bank.host_bits.append(data.level)

        self.Pin = Pin

    def link(self):
        return scan.SWDLink(self.Pin, lambda delay: None, 0, 1)


class ScannerTests(unittest.TestCase):
    def assert_released(self, bank):
        self.assertTrue(all(pin.mode == bank.Pin.IN for pin in bank.pins.values()))

    def test_constructor_is_input_only(self):
        bank = PinBank([])
        bank.link()
        self.assert_released(bank)
        self.assertFalse(any(event[0] == "write" for event in bank.events))

    def test_exact_id_read_wire_request_and_parity(self):
        bank = PinBank(frame())
        self.assertEqual(bank.link().read_id(), scan.EXPECTED_DPIDR)
        expected = [1] * 56
        expected += [(0xE79E >> index) & 1 for index in range(16)]
        expected += [1] * 56 + [0] * 8
        expected += [(0xA5 >> index) & 1 for index in range(8)]
        self.assertEqual(bank.host_bits, expected)
        self.assertEqual(bank.read_count, 36)
        self.assert_released(bank)

    def test_bad_parity_is_rejected(self):
        bank = PinBank(frame(parity=1 - scan.parity32(scan.EXPECTED_DPIDR)))
        self.assertIsNone(bank.link().read_id())
        self.assert_released(bank)

    def test_fault_wait_and_invalid_ack_are_rejected(self):
        for ack in (0, 2, 4, 7):
            with self.subTest(ack=ack):
                bank = PinBank(frame(ack=ack))
                self.assertIsNone(bank.link().read_id())
                self.assertEqual(bank.read_count, 3)
                self.assert_released(bank)

    def test_unexpected_ids_are_rejected_even_with_good_parity(self):
        for word in (0, 0xFFFFFFFF, 0x2BA01476, 0x0BB11477):
            with self.subTest(word=word):
                bank = PinBank(frame(word=word))
                self.assertIsNone(bank.link().read_id())
                self.assert_released(bank)

    def test_interrupted_frame_releases_both_gpio(self):
        bank = PinBank([1, 0, 0, 1])
        with self.assertRaises(StopIteration):
            bank.link().read_id()
        self.assert_released(bank)

    def test_forbidden_gpio_is_rejected_before_pin_creation(self):
        for clk, dio in ((2, 1), (3, 1), (7, 1), (8, 1), (0, 2), (0, 3), (0, 7), (0, 8)):
            bank = PinBank([])
            with self.subTest(clk=clk, dio=dio):
                with self.assertRaises(ValueError):
                    scan.SWDLink(bank.Pin, lambda delay: None, clk, dio)
                self.assertFalse(bank.pins)

    def test_only_six_pairs_and_three_reads_per_pair(self):
        created = []

        class Link:
            def __init__(self, clk, dio):
                self.pair = (clk, dio)
                self.reads = 0
                self.released = False
                created.append(self)

            def read_id(self):
                self.reads += 1
                return scan.EXPECTED_DPIDR if self.reads < 3 else None

            def release(self):
                self.released = True

        self.assertIsNone(scan.scan(Link, lambda *args: None))
        self.assertEqual([link.pair for link in created],
                         [(0, 1), (0, 6), (4, 1), (4, 6), (5, 1), (5, 6)])
        self.assertEqual(sum(link.reads for link in created), 18)
        self.assertTrue(all(link.released for link in created))

    def test_match_requires_three_replies_and_stops(self):
        created = []

        class Link:
            def __init__(self, clk, dio):
                self.reads = 0
                self.released = False
                created.append(self)

            def read_id(self):
                self.reads += 1
                return scan.EXPECTED_DPIDR

            def release(self):
                self.released = True

        result = scan.scan(Link, lambda *args: None)
        self.assertEqual((result["clock_pad"], result["data_pad"]), ("A", "B"))
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].reads, 3)
        self.assertTrue(created[0].released)

    def test_cancel_never_creates_link(self):
        def forbidden(*args):
            self.fail("A cancelled scan must not initialize GPIO")
        self.assertIsNone(scan.main(forbidden, lambda prompt: "cancel", lambda *args: None))

    def test_keyboard_interrupt_stops_scan_and_releases(self):
        created = []

        class Link:
            def __init__(self, clk, dio):
                self.released = False
                created.append(self)

            def read_id(self):
                raise KeyboardInterrupt

            def release(self):
                self.released = True

        with self.assertRaises(KeyboardInterrupt):
            scan.scan(Link, lambda *args: None)
        self.assertEqual(len(created), 1)
        self.assertTrue(created[0].released)


if __name__ == "__main__":
    unittest.main()
