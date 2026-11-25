"""Diagnostic observer for the reviewed SWD-ID scanner; no scan on import.

Uses the existing transaction unchanged, records returned fields, and emits
diagnostics only after read_id has released the pins. No extra requests.
"""

from pico_swd_id_scan import SWDLink


class TracedSWDLink(SWDLink):
    def __init__(self, pin_type, sleep_us, clock_gpio, data_gpio, emit=print):
        self.clock_gpio = clock_gpio
        self.data_gpio = data_gpio
        self.emit = emit
        self.received = []
        super().__init__(pin_type, sleep_us, clock_gpio, data_gpio)

    def _read_bits(self, count):
        value = super()._read_bits(count)
        self.received.append((count, value))
        return value

    def read_id(self):
        self.received = []
        result = None
        try:
            result = super().read_id()
            return result
        finally:
            self.emit("ID_FRAME", {
                "clock_gpio": self.clock_gpio,
                "data_gpio": self.data_gpio,
                "received_count_value": self.received,
                "accepted": result is not None,
            })
