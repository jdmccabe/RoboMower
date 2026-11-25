"""Bounded identity/protection reads using verified F=clock, B=data.

No target-memory write primitive exists. DP/AP writes are restricted to
volatile debug-power, status-clear, AP selection, CSW and whitelisted read
addresses. No core halt/reset, flash programming, unlock or option write.
Importing this file initializes no hardware. Call probe() explicitly.

Definitions checked against Arm CMSIS-DAP SW_DP.c, OpenOCD arm_adi_v5.h and
STMicroelectronics stm32f469xx.h / stm32f4xx_hal_flash_ex.c.
"""

from pico_swd_id_scan import SWDLink, EXPECTED_DPIDR, parity32


IDENTITY_READS = (0xE0042000, 0x40023C14, 0x40023C18, 0xE000ED00, 0x1FFF7A20)
VECTOR_READS = tuple(0x08000000 + 4 * n for n in range(8))
MAX_TRANSACTIONS = 160
MAX_WAIT = 5


def request_byte(ap, read, address):
    if ap not in (0, 1) or read not in (0, 1) or address not in (0, 4, 8, 12):
        raise ValueError("Invalid SWD header fields")
    fields = ap | (read << 1) | ((address >> 2) << 2)
    return 0x81 | (fields << 1) | ((bin(fields).count("1") & 1) << 5)


class ReadProbe(SWDLink):
    def __init__(self, pin_type, sleep_us):
        super().__init__(pin_type, sleep_us, 5, 1)
        self.transactions = 0
        self.allowed_csw = None
        self.allow_vectors = False

    def select_swd(self):
        self.clock.init(self.Pin.OUT, value=0)
        self.data.init(self.Pin.OUT, value=1)
        self._write_bits((1 << 56) - 1, 56)
        self._write_bits(0xE79E, 16)
        self._write_bits((1 << 56) - 1, 56)
        self._write_bits(0, 8)

    def guard(self, ap, read, address, value):
        request_byte(ap, read, address)
        if read:
            if value is not None:
                raise ValueError("Read must not carry write data")
            return
        if not isinstance(value, int) or not 0 <= value <= 0xFFFFFFFF:
            raise ValueError("Invalid write word")
        if ap == 0:
            valid = ((address == 0 and value == 0x1E) or
                     (address == 4 and value in (0, 0x10000000, 0x40000000, 0x50000000)) or
                     (address == 8 and value in (0, 0xF0)))
        else:
            valid = ((address == 0 and self.allowed_csw is not None and value == self.allowed_csw) or
                     (address == 4 and (value in IDENTITY_READS or
                                       (self.allow_vectors and value in VECTOR_READS))))
        if not valid:
            raise ValueError("Write outside debug configuration/read-address whitelist")

    def transfer(self, ap, read, address, value=None):
        self.guard(ap, read, address, value)
        for retry in range(MAX_WAIT):
            if self.transactions >= MAX_TRANSACTIONS:
                raise RuntimeError("Transaction budget exhausted")
            self.transactions += 1
            self.data.init(self.Pin.OUT, value=1)
            self._write_bits(request_byte(ap, read, address), 8)
            self.data.init(self.Pin.IN, pull=None)
            self._cycle()
            ack = self._read_bits(3)
            result = None
            parity_ok = True
            if ack == 1 and read:
                result = self._read_bits(32)
                parity_ok = self._read_bits(1) == parity32(result)
                self._cycle()
                self.data.init(self.Pin.OUT, value=0)
            else:
                self._cycle()
                self.data.init(self.Pin.OUT, value=0)
                if ack == 1:
                    self._write_bits(value, 32)
                    self._write_bits(parity32(value), 1)
            self._write_bits(0, 8)
            self.data.value(1)
            if ack == 2:
                self.sleep_us(200)
                continue
            if ack != 1:
                raise RuntimeError("SWD ACK %d at AP=%d read=%d addr=%d" % (ack, ap, read, address))
            if not parity_ok:
                raise RuntimeError("SWD data parity error")
            return result
        raise RuntimeError("SWD WAIT limit exhausted")

    def dp_read(self, address):
        return self.transfer(0, 1, address)

    def dp_write(self, address, value):
        self.transfer(0, 0, address, value)

    def ap_read(self, address):
        self.transfer(1, 1, address)  # Posted read: discard preceding result.
        value = self.dp_read(12)
        if self.dp_read(4) & 0xA2:  # Sticky overrun/error or write-data parity error.
            raise RuntimeError("AP read left debug-port error status set")
        return value

    def read_word(self, address):
        self.transfer(1, 0, 4, address)  # TAR only, never DRW write.
        return self.ap_read(12)


def probe(link, emit=print):
    """One bounded probe. Fault/parity failure stops; no unlock or retry pass."""
    result = {}
    try:
        link.select_swd()
        result["dpidr"] = link.dp_read(0)
        emit("DPIDR", hex(result["dpidr"]))
        if result["dpidr"] != EXPECTED_DPIDR:
            raise RuntimeError("Unexpected debug port")
        link.dp_write(0, 0x1E)
        link.dp_write(8, 0)
        original_power = link.dp_read(4) & 0x50000000
        result["original_power_requests"] = original_power
        link.dp_write(4, 0x50000000)
        for _ in range(10):
            status = link.dp_read(4)
            if status & 0xA0000000 == 0xA0000000:
                break
            link.sleep_us(1000)
        else:
            raise RuntimeError("Debug power acknowledgement absent")
        result["ctrl_stat"] = status
        emit("DP_CTRL_STAT", hex(status))
        link.dp_write(8, 0xF0)
        result["ap_idr"] = link.ap_read(12)
        emit("AP_IDR", hex(result["ap_idr"]))
        if ((result["ap_idr"] >> 17) & 0x7FF) != 0x23B or ((result["ap_idr"] >> 13) & 15) != 8 or result["ap_idr"] & 15 != 1:
            raise RuntimeError("Expected ARM AHB memory AP not present")
        link.dp_write(8, 0)
        csw = link.ap_read(0)
        result["original_csw"] = csw
        emit("AP_CSW", hex(csw))
        if not csw & 0x40:
            result["status"] = "MEMORY_AP_DISABLED; protection level unknown"
        else:
            link.allowed_csw = (csw & ~0x37) | 2  # Word size, no increment; preserve implementation fields.
            link.transfer(1, 0, 0, link.allowed_csw)
            device_id = link.read_word(0xE0042000)
            result["dbgmcu_idcode"] = device_id
            emit("DBGMCU_IDCODE", hex(device_id))
            if device_id & 0xFFF != 0x434:
                raise RuntimeError("Unexpected STM32 family; stopping before option/flash reads")
            option = link.read_word(0x40023C14)
            result["flash_optcr"] = option
            result["rdp_byte"] = (option >> 8) & 0xFF
            emit("FLASH_OPTCR_READ", hex(option), "RDP_BYTE", hex(result["rdp_byte"]))
            if result["rdp_byte"] != 0xAA:
                result["status"] = "RDP2" if result["rdp_byte"] == 0xCC else "RDP1"
                emit("NO_FLASH_READ; protection unchanged", result["status"])
            else:
                result["flash_optcr1"] = link.read_word(0x40023C18)
                result["cpuid"] = link.read_word(0xE000ED00)
                result["flash_size_kib"] = (link.read_word(0x1FFF7A20) >> 16) & 0xFFFF
                emit("CPUID", hex(result["cpuid"]), "FLASH_KIB", result["flash_size_kib"])
                if (result["cpuid"] >> 4) & 0xFFF != 0xC24 or result["flash_size_kib"] != 2048:
                    raise RuntimeError("Unexpected CPU or flash size; no vector reads")
                link.allow_vectors = True
                result["vectors"] = [link.read_word(addr) for addr in VECTOR_READS]
                emit("FLASH_VECTOR_WORDS", [hex(word) for word in result["vectors"]])
                result["status"] = "RDP0_SAMPLE_READ"
        if link.allowed_csw is not None:
            link.allowed_csw = result["original_csw"]
            link.transfer(1, 0, 0, link.allowed_csw)
            result["csw_restored"] = True
        link.dp_write(4, original_power)
        result["power_requests_restored"] = True
        result["transactions"] = link.transactions
        emit("PROBE_RESULT", result)
        return result
    finally:
        link.release()
