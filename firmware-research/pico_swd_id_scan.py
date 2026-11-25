"""Bounded RP2040/MicroPython SWD identification experiment, not a programmer.

OFFLINE TESTED ONLY. Do not run on a mower until wiring and motor isolation
have been checked. Unknown GPIO functions can affect the running device.

Proposed Pico GPIO mapping, each signal through a 1 kohm series resistor:
    GP0=A, GP1=B, GP4=E, GP5=F, GP6=G; Pico GND=I.
Leave C, D, H, J and every Pico power-output pin disconnected.
Only try clock A/E/F against data B/G. Failure does not exclude another pinout.

Wire requests: SWJ line reset/select and DP address-zero READ (0xA5) only.
No AP access, memory writes, flash operations, option bytes or core reset.
Changing JTAG/SWD selection is a volatile debug-port state change.

Sources: ST RM0386; Arm CMSIS-DAP SW_DP.c; OpenOCD stm32f4x.cfg.
DPIDR 0x2BA01477 identifies the expected ARM debug port, not an exact MCU,
protection level, successful flash read or complete mower recovery route.
"""

EXPECTED_DPIDR = 0x2BA01477
READ_ID_REQUEST = 0xA5
SWJ_SELECT_SWD = 0xE79E
VERIFY_READS = 3
CLOCKS = (("A", 0), ("E", 4), ("F", 5))
DATA = (("B", 1), ("G", 6))


def parity32(word):
    return bin(word & 0xFFFFFFFF).count("1") & 1


class SWDLink:
    """One allowed GPIO pair; constructor leaves both contacts as inputs."""

    def __init__(self, pin_type, sleep_us, clock_gpio, data_gpio):
        if clock_gpio not in (0, 4, 5) or data_gpio not in (1, 6):
            raise ValueError("GPIO pair outside the fixed candidate set")
        self.Pin = pin_type
        self.sleep_us = sleep_us
        self.clock = None
        self.data = None
        try:
            self.clock = pin_type(clock_gpio, pin_type.IN, pull=None)
            self.data = pin_type(data_gpio, pin_type.IN, pull=None)
        except BaseException:
            self.release()
            raise

    def release(self):
        # Restore the clock first so releasing data cannot create another edge.
        if self.clock is not None:
            self.clock.init(self.Pin.IN, pull=None)
        if self.data is not None:
            self.data.init(self.Pin.IN, pull=None)

    def _cycle(self, read=False):
        # Same falling-edge / sample / rising-edge ordering as CMSIS-DAP.
        self.clock.value(0)
        self.sleep_us(20)
        bit = self.data.value() if read else None
        self.clock.value(1)
        self.sleep_us(20)
        return bit

    def _write_bits(self, value, count):
        for index in range(count):
            self.data.value((value >> index) & 1)
            self._cycle()

    def _read_bits(self, count):
        value = 0
        for index in range(count):
            value |= (self._cycle(read=True) & 1) << index
        return value

    def read_id(self):
        try:
            # Measured candidate clocks idle low; candidate data contacts high.
            self.clock.init(self.Pin.OUT, value=0)
            self.data.init(self.Pin.OUT, value=1)
            self._write_bits((1 << 56) - 1, 56)
            self._write_bits(SWJ_SELECT_SWD, 16)
            self._write_bits((1 << 56) - 1, 56)
            self._write_bits(0, 8)
            self._write_bits(READ_ID_REQUEST, 8)
            self.data.init(self.Pin.IN, pull=None)
            self._cycle()  # One turnaround cycle before the target's ACK.
            ack = self._read_bits(3)
            if ack != 1:
                return None
            word = self._read_bits(32)
            parity = self._read_bits(1)
            self._cycle()  # Target-to-host turnaround; keep data released.
            if parity != parity32(word) or word != EXPECTED_DPIDR:
                return None
            return word
        finally:
            self.release()


def scan(make_link, emit=print):
    """At most six candidate pairs and 18 ID requests. No automatic expansion."""
    attempts = 0
    for clock_pad, clock_gpio in CLOCKS:
        for data_pad, data_gpio in DATA:
            attempts += 1
            link = make_link(clock_gpio, data_gpio)
            confirmed = True
            try:
                for repeat in range(VERIFY_READS):
                    if link.read_id() != EXPECTED_DPIDR:
                        confirmed = False
                        break
            finally:
                link.release()
            if confirmed:
                result = {
                    "clock_pad": clock_pad,
                    "data_pad": data_pad,
                    "clock_gpio": clock_gpio,
                    "data_gpio": data_gpio,
                    "dpidr": EXPECTED_DPIDR,
                    "matching_reads": VERIFY_READS,
                    "candidate_pairs_tried": attempts,
                }
                emit("CONFIRMED_ID_RESPONSE", result)
                return result
    emit("NO_CONFIRMED_ID_RESPONSE", {"candidate_pairs_tried": attempts})
    return None


def main(make_link=None, ask=input, emit=print):
    emit("Active ID-only pin test. No flash, memory or protection operations.")
    emit("Wiring must be reviewed; mower blade/wheel drives must be isolated.")
    if ask("Type MOTORS ISOLATED to begin, otherwise cancel: ").strip() != "MOTORS ISOLATED":
        emit("CANCELLED: no GPIO initialized or driven")
        return None
    if make_link is None:
        from machine import Pin
        from time import sleep_us
        make_link = lambda clk, dio: SWDLink(Pin, sleep_us, clk, dio)
    return scan(make_link, emit)


# Importing this file does not initialize hardware or start a scan. On a Pico,
# invoke main() explicitly only after reviewing the physical setup.
