"""Check flash-read bounds, posted pipeline, protection gate and export."""
import base64
import hashlib
import struct
import unittest
from unittest.mock import patch

import pico_swd_flash_read as flash


class FlashReadTests(unittest.TestCase):
    def make_stub(self):
        link = object.__new__(flash.FlashReader)
        link.flash_read_enabled = True
        link.blocks = 0
        link.transactions = 0
        link.total_transactions = 0
        link.allowed_csw = 0x23000052
        link.allow_vectors = False
        link.half_delay = 20
        link.parity_recoveries = 0
        return link

    def test_parity_recovery_does_not_repeat_ap_access(self):
        link = self.make_stub()
        with patch.object(flash.ReadProbe, 'transfer', side_effect=[RuntimeError('SWD data parity error'), 0x12345678, 0x12345678]) as tx:
            self.assertEqual(link.transfer(1, 1, 12), 0x12345678)
        self.assertEqual([call.args for call in tx.call_args_list],
                         [(1, 1, 12, None), (0, 1, 8), (0, 1, 8)])
        self.assertEqual(link.half_delay, 20)
        self.assertEqual(link.parity_recoveries, 1)

    def test_disagreeing_resends_stop(self):
        link = self.make_stub()
        with patch.object(flash.ReadProbe, 'transfer', side_effect=[RuntimeError('SWD data parity error'), 1, 2]):
            with self.assertRaisesRegex(RuntimeError, 'disagree'):
                link.transfer(1, 1, 12)
        self.assertEqual(link.half_delay, 20)

    def test_fault_is_never_resend_retried(self):
        link = self.make_stub()
        with patch.object(flash.ReadProbe, 'transfer', side_effect=RuntimeError('SWD ACK 4')) as tx:
            with self.assertRaisesRegex(RuntimeError, 'ACK 4'):
                link.transfer(1, 1, 12)
            self.assertEqual(tx.call_count, 1)

    def test_resend_budget_is_finite(self):
        link = self.make_stub()
        link.parity_recoveries = 64
        with patch.object(flash.ReadProbe, 'transfer', side_effect=RuntimeError('SWD data parity error')) as tx:
            with self.assertRaisesRegex(RuntimeError, 'budget'):
                link.transfer(1, 1, 12)
            self.assertEqual(tx.call_count, 1)

    def test_aligned_complete_flash_bounds(self):
        flash.check_block(0x08000000)
        flash.check_block(0x081FFE00)
        for address in (0x07FFFE00, 0x08200000, 0x08000004, 0x20000000):
            with self.assertRaises(ValueError):
                flash.check_block(address)

    def test_only_read_addresses_added_to_write_guard(self):
        link = self.make_stub()
        link.guard(1, 0, 4, 0x081FFC00)
        for address, value in ((12, 0x08000000), (4, 0x20000000), (4, 0x08200000),
                               (4, 0x08000001), (0, 0xFFFFFFFF)):
            with self.assertRaises(ValueError):
                link.guard(1, 0, address, value)

    def test_posted_pipeline_has_no_lost_or_extra_word(self):
        link = self.make_stub()
        words = list(range(128))
        replies = iter([0xDEADBEEF] + words[:-1])
        requests = []

        def transfer(ap, read, address, value=None):
            requests.append((ap, read, address, value))
            return next(replies) if read else None

        link.transfer = transfer
        link.dp_read = lambda address: words[-1] if address == 12 else 0xF0000000
        data = link.read_block(0x08000400)
        self.assertEqual(data, struct.pack('<128I', *words))
        self.assertEqual(requests[0], (1, 0, 4, 0x08000400))
        self.assertEqual(requests[1:], [(1, 1, 12, None)] * 128)

    def test_faulted_block_data_is_not_returned(self):
        link = self.make_stub()
        link.transfer = lambda *args: 0
        link.dp_read = lambda address: 0x20 if address == 4 else 0
        with self.assertRaisesRegex(RuntimeError, 'AP error'):
            link.read_block(0x08000000)

    def test_block_budget_prevents_transaction(self):
        link = self.make_stub()
        link.blocks = flash.MAX_BLOCKS
        link.transfer = lambda *args: self.fail('Budget exhaustion must precede a transaction')
        with self.assertRaises(RuntimeError):
            link.read_block(0x08000000)

    def test_protection_gate_never_enables_flash_reads(self):
        link = self.make_stub()
        link.flash_read_enabled = False
        link.select_swd = lambda: None
        link.dp_read = lambda address: 0x2BA01477 if address == 0 else 0xF0000000
        link.dp_write = lambda *args: None
        link.ap_read = lambda address: 0x24770011 if address == 12 else 0x23000040
        link.transfer = lambda *args: None
        link.read_word = lambda address: 0x434 if address == 0xE0042000 else 0x0FFFBBED
        with self.assertRaisesRegex(RuntimeError, 'protection'):
            link.open_session()
        self.assertFalse(link.flash_read_enabled)

    def test_two_pass_export_hashes_and_offsets(self):
        class Link:
            half_delay = 20
            released = False
            closed = False

            def open_session(self): pass
            def read_block(self, address): return bytes([((address - flash.FLASH_BASE) // 512) & 255]) * 512
            def close_session(self): self.closed = True
            def release(self): self.released = True

        link, output = Link(), []
        with patch.object(flash, 'FLASH_BYTES', 1024):
            flash.backup_two(link, lambda *args: output.append(args))
        chunks = [v for v in output if v[0] == 'FLASH_CHUNK']
        self.assertEqual([(v[1], v[2]) for v in chunks], [(1, 0), (1, 512), (2, 0), (2, 512)])
        for v in chunks:
            data = base64.b64decode(v[4])
            self.assertEqual(hashlib.sha256(data).hexdigest(), v[3])
        ends = [v for v in output if v[0] == 'FLASH_PASS_END']
        expected = hashlib.sha256(bytes(512) + bytes([1]) * 512).hexdigest()
        self.assertEqual([v[2] for v in ends], [expected, expected])
        self.assertTrue(link.released and link.closed)

    def test_calibration_mismatch_stops_before_bulk(self):
        class Link:
            half_delay = 20
            count = 0
            released = False
            def open_session(self): pass
            def read_block(self, address):
                self.count += 1
                return bytes([self.count]) * 512
            def release(self): self.released = True

        link, output = Link(), []
        with self.assertRaisesRegex(RuntimeError, 'calibration'):
            flash.backup_two(link, lambda *args: output.append(args))
        self.assertEqual(link.count, 2)
        self.assertTrue(link.released)
        self.assertFalse(output)


if __name__ == '__main__':
    unittest.main()
