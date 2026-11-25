"""Read-only 2 MiB internal-flash backup over verified F/B debug pins.

No target-memory write primitive. Extends only the AP read-address whitelist
and uses word auto-increment. At most 8194 blocks (two backups + calibration),
512 bytes each; each block retains the inherited 160-transaction budget.
No scan or hardware initialization occurs on import.
"""

import hashlib
import struct

from pico_swd_read_probe import ReadProbe
from pico_swd_id_scan import EXPECTED_DPIDR

FLASH_BASE = 0x08000000
FLASH_BYTES = 2 * 1024 * 1024
BLOCK_BYTES = 512
MAX_BLOCKS = 8194


def check_block(address):
    if not isinstance(address, int) or address % BLOCK_BYTES or not FLASH_BASE <= address <= FLASH_BASE + FLASH_BYTES - BLOCK_BYTES:
        raise ValueError("Read block outside aligned internal-flash range")


class FlashReader(ReadProbe):
    def __init__(self, pin_type, sleep_us, half_delay=20):
        if half_delay not in (5, 20):
            raise ValueError("Unreviewed clock delay")
        self.half_delay = half_delay
        self.flash_read_enabled = False
        self.blocks = 0
        self.total_transactions = 0
        self.original_power = None
        self.original_csw = None
        self.parity_recoveries = 0
        super().__init__(pin_type, sleep_us)

    def transfer(self, ap, read, address, value=None):
        try:
            return super().transfer(ap, read, address, value)
        except RuntimeError as error:
            if str(error) != "SWD data parity error" or not read or not (ap or address == 12):
                raise
            if self.parity_recoveries >= 64:
                raise RuntimeError("Read parity recovery budget exhausted")
            self.parity_recoveries += 1
            delay = self.half_delay
            self.half_delay = 100
            try:
                # ADIv5 RESEND returns the same cached AP/RDBUFF result without
                # issuing another AP access or advancing the memory address.
                first = super().transfer(0, 1, 8)
                second = super().transfer(0, 1, 8)
                if first != second:
                    raise RuntimeError("Two parity-valid RESEND words disagree")
                print("READ_PARITY_RECOVERED", self.parity_recoveries)
                return first
            finally:
                self.half_delay = delay

    def _cycle(self, read=False):
        self.clock.value(0)
        self.sleep_us(self.half_delay)
        bit = self.data.value() if read else None
        self.clock.value(1)
        self.sleep_us(self.half_delay)
        return bit

    def guard(self, ap, read, address, value):
        if ap == 1 and read == 0 and address == 4 and self.flash_read_enabled:
            if isinstance(value, int) and FLASH_BASE <= value < FLASH_BASE + FLASH_BYTES and value % 4 == 0:
                return
        super().guard(ap, read, address, value)

    def open_session(self):
        self.select_swd()
        if self.dp_read(0) != EXPECTED_DPIDR:
            raise RuntimeError("Debug-port identity changed")
        self.dp_write(0, 0x1E)
        self.dp_write(8, 0)
        self.original_power = self.dp_read(4) & 0x50000000
        self.dp_write(4, 0x50000000)
        for _ in range(10):
            if self.dp_read(4) & 0xA0000000 == 0xA0000000:
                break
            self.sleep_us(1000)
        else:
            raise RuntimeError("Debug power not acknowledged")
        self.dp_write(8, 0xF0)
        if self.ap_read(12) != 0x24770011:
            raise RuntimeError("Memory AP identity changed")
        self.dp_write(8, 0)
        self.original_csw = self.ap_read(0)
        if not self.original_csw & 0x40:
            raise RuntimeError("Memory AP disabled")
        self.allowed_csw = (self.original_csw & ~0x37) | 2
        self.transfer(1, 0, 0, self.allowed_csw)
        if self.read_word(0xE0042000) & 0xFFF != 0x434:
            raise RuntimeError("Processor family changed")
        option = self.read_word(0x40023C14)
        if (option >> 8) & 0xFF != 0xAA or option & 0x80000000:
            raise RuntimeError("Read protection/PCROP gate failed; no flash backup attempted")
        if (self.read_word(0x1FFF7A20) >> 16) & 0xFFFF != 2048:
            raise RuntimeError("Internal flash size changed")
        self.allowed_csw = (self.original_csw & ~0x37) | 0x12
        self.transfer(1, 0, 0, self.allowed_csw)
        self.flash_read_enabled = True

    def read_block(self, address):
        check_block(address)
        if not self.flash_read_enabled or self.blocks >= MAX_BLOCKS:
            raise RuntimeError("Flash-read session absent or block budget exhausted")
        self.total_transactions += self.transactions
        self.transactions = 0
        self.blocks += 1
        self.transfer(1, 0, 4, address)
        self.transfer(1, 1, 12)  # Initiate first read; discard old posted value.
        data = bytearray()
        for _ in range(BLOCK_BYTES // 4 - 1):
            data.extend(struct.pack("<I", self.transfer(1, 1, 12)))
        data.extend(struct.pack("<I", self.dp_read(12)))
        if self.dp_read(4) & 0xA2:
            raise RuntimeError("Memory AP error during block read")
        return data

    def close_session(self):
        try:
            self.total_transactions += self.transactions
            self.transactions = 0
            self.flash_read_enabled = False
            self.allowed_csw = self.original_csw
            self.transfer(1, 0, 0, self.allowed_csw)
            self.dp_write(4, self.original_power)
        finally:
            self.release()


def backup_two(link, emit=print):
    """Stream two fixed-range copies. Host must verify each frame and both hashes."""
    import binascii

    try:
        link.open_session()
        slow = link.read_block(FLASH_BASE)
        link.half_delay = 20  # Conservative timing after the faster long read failed parity.
        fast = link.read_block(FLASH_BASE)
        if slow != fast:
            raise RuntimeError("Slow/fast calibration blocks differ; no full backup")
        emit("CALIBRATION_MATCH", hashlib.sha256(slow).digest().hex())
        for pass_number in (1, 2):
            digest = hashlib.sha256()
            emit("FLASH_PASS_BEGIN", pass_number, FLASH_BYTES)
            for offset in range(0, FLASH_BYTES, BLOCK_BYTES):
                data = link.read_block(FLASH_BASE + offset)
                digest.update(data)
                emit("FLASH_CHUNK", pass_number, offset,
                     hashlib.sha256(data).digest().hex(),
                     binascii.b2a_base64(data).strip().decode())
            emit("FLASH_PASS_END", pass_number, digest.digest().hex())
        link.close_session()
        emit("BACKUP_COMPLETE; volatile AP/power settings restored")
    finally:
        link.release()
