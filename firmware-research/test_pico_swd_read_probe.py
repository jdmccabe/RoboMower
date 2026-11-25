"""Wire-level simulation and write-boundary checks before live identity reads."""
import unittest

import pico_swd_read_probe as reader
from pico_swd_id_scan import EXPECTED_DPIDR, parity32
from test_pico_swd_id_scan import PinBank, frame


def make_link(bits):
    bank = PinBank(bits)

    class MappedPin:
        IN, OUT = bank.Pin.IN, bank.Pin.OUT

        def __new__(cls, gpio, mode, **kwargs):
            return bank.Pin(0 if gpio == 5 else gpio, mode, **kwargs)

    link = reader.ReadProbe(MappedPin, lambda us: None)
    link.select_swd()
    bank.host_bits.clear()
    return link, bank


class FakeChip:
    def __init__(self, rdp=0xAA, device=0x434, enabled=True):
        self.memory = {
            0xE0042000: 0x10000000 | device,
            0x40023C14: 0x0FFF00ED | (rdp << 8),
            0x40023C18: 0x0FFF0000,
            0xE000ED00: 0x410FC241,
            0x1FFF7A20: 2048 << 16,
        }
        self.memory.update({addr: 0x08001001 + i * 4 for i, addr in enumerate(reader.VECTOR_READS)})
        self.memory[0x08000000] = 0x20020000
        self.enabled = enabled
        self.reads = []
        self.writes = []
        self.selector = 0
        self.released = False
        self.transactions = 0
        self.allowed_csw = None
        self.sleep_us = lambda us: None

    def select_swd(self):
        pass

    def dp_read(self, address):
        return EXPECTED_DPIDR if address == 0 else 0xF0000000

    def dp_write(self, address, value):
        self.writes.append(("DP", address, value))
        if address == 8:
            self.selector = value

    def ap_read(self, address):
        if self.selector == 0xF0:
            return 0x24770011
        return 0x23000052 if self.enabled else 0x23000012

    def transfer(self, ap, read, address, value=None):
        self.writes.append(("AP", address, value))

    def read_word(self, address):
        self.reads.append(address)
        return self.memory[address]

    def release(self):
        self.released = True


class ReaderTests(unittest.TestCase):
    def test_known_request_encodings(self):
        cases = [(0, 1, 0, 0xA5), (0, 1, 4, 0x8D), (0, 0, 8, 0xB1),
                 (1, 0, 0, 0xA3), (1, 0, 4, 0x8B), (1, 1, 12, 0x9F),
                 (0, 1, 12, 0xBD)]
        for ap, read, address, expected in cases:
            self.assertEqual(reader.request_byte(ap, read, address), expected)

    def test_read_waveform_and_parity(self):
        link, bank = make_link(frame(word=0xF0000000))
        self.assertEqual(link.dp_read(4), 0xF0000000)
        expected = [(0x8D >> n) & 1 for n in range(8)] + [0] * 8
        self.assertEqual(bank.host_bits, expected)
        self.assertEqual(bank.read_count, 36)

    def test_write_waveform_and_parity(self):
        link, bank = make_link(frame(ack=1)[:3])
        link.dp_write(4, 0x50000000)
        expected = [(0xA9 >> n) & 1 for n in range(8)]
        expected += [(0x50000000 >> n) & 1 for n in range(32)]
        expected += [parity32(0x50000000)] + [0] * 8
        self.assertEqual(bank.host_bits, expected)
        self.assertEqual(bank.read_count, 3)

    def test_bad_parity_stops(self):
        link, bank = make_link(frame(parity=1 - parity32(EXPECTED_DPIDR)))
        with self.assertRaisesRegex(RuntimeError, "parity"):
            link.dp_read(0)
        self.assertEqual(link.transactions, 1)

    def test_wait_then_ok(self):
        link, bank = make_link(frame(ack=2) + frame())
        self.assertEqual(link.dp_read(0), EXPECTED_DPIDR)
        self.assertEqual(link.transactions, 2)

    def test_wait_is_bounded(self):
        link, bank = make_link(frame(ack=2) * 5)
        with self.assertRaisesRegex(RuntimeError, "WAIT"):
            link.dp_read(0)
        self.assertEqual(link.transactions, 5)

    def test_fault_is_not_retried(self):
        link, bank = make_link(frame(ack=4))
        with self.assertRaisesRegex(RuntimeError, "ACK 4"):
            link.dp_read(0)
        self.assertEqual(link.transactions, 1)

    def test_global_transaction_budget(self):
        link, bank = make_link([])
        link.transactions = reader.MAX_TRANSACTIONS
        with self.assertRaisesRegex(RuntimeError, "budget"):
            link.dp_read(0)
        self.assertEqual(bank.host_bits, [])

    def test_dangerous_writes_rejected_before_clocking(self):
        for ap, addr, value in [(1, 12, 0xDEADBEEF), (0, 4, 0x04000000),
                                (0, 0, 0xAA), (1, 4, 0x40023C04),
                                (1, 4, 0x20000000), (1, 4, 0x08000000),
                                (1, 0, 0x23000052)]:
            link, bank = make_link([])
            with self.assertRaises(ValueError):
                link.transfer(ap, 0, addr, value)
            self.assertEqual(bank.host_bits, [])

    def test_posted_memory_read_sequence(self):
        link = object.__new__(reader.ReadProbe)
        calls = []

        def transfer(ap, read, address, value=None):
            calls.append((ap, read, address, value))
            return 0xBAD if ap else (0x434 if address == 12 else 0xF0000000)

        link.transfer = transfer
        self.assertEqual(link.read_word(0xE0042000), 0x434)
        self.assertEqual(calls, [(1, 0, 4, 0xE0042000), (1, 1, 12, None),
                                 (0, 1, 12, None), (0, 1, 4, None)])

    def test_posted_read_sticky_error_rejects_data(self):
        link = object.__new__(reader.ReadProbe)
        link.transfer = lambda *args: 0
        link.dp_read = lambda address: 0x20 if address == 4 else 0
        with self.assertRaisesRegex(RuntimeError, "error status"):
            link.ap_read(12)

    def test_rdp1_and_rdp2_do_not_read_flash(self):
        for raw, level in [(0xBB, "RDP1"), (0xCC, "RDP2")]:
            chip = FakeChip(rdp=raw)
            result = reader.probe(chip, lambda *args: None)
            self.assertEqual(result["status"], level)
            self.assertEqual(chip.reads, [0xE0042000, 0x40023C14])
            self.assertTrue(chip.released)

    def test_rdp0_reads_only_fixed_sample(self):
        chip = FakeChip()
        result = reader.probe(chip, lambda *args: None)
        self.assertEqual(result["status"], "RDP0_SAMPLE_READ")
        self.assertEqual(chip.reads, list(reader.IDENTITY_READS) + list(reader.VECTOR_READS))
        self.assertEqual(result["flash_size_kib"], 2048)
        self.assertTrue(chip.released)

    def test_wrong_device_stops_before_options(self):
        chip = FakeChip(device=0x419)
        with self.assertRaisesRegex(RuntimeError, "Unexpected STM32"):
            reader.probe(chip, lambda *args: None)
        self.assertEqual(chip.reads, [0xE0042000])
        self.assertTrue(chip.released)

    def test_disabled_memory_ap_does_not_read_memory(self):
        chip = FakeChip(enabled=False)
        result = reader.probe(chip, lambda *args: None)
        self.assertIn("MEMORY_AP_DISABLED", result["status"])
        self.assertEqual(chip.reads, [])
        self.assertTrue(chip.released)

    def test_bad_cpu_or_size_does_not_read_vectors(self):
        for address in (0xE000ED00, 0x1FFF7A20):
            chip = FakeChip()
            chip.memory[address] = 0
            with self.assertRaisesRegex(RuntimeError, "Unexpected CPU"):
                reader.probe(chip, lambda *args: None)
            self.assertFalse(any(a in reader.VECTOR_READS for a in chip.reads))
            self.assertTrue(chip.released)


if __name__ == "__main__":
    unittest.main()
