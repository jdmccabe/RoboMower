"""Check the deployed scanner on MicroPython without accessing any GPIO.

Run using mpremote while preparing the Pico. This does not test electrical
timing, the mower wiring, or the mower's debug interface. All links are fakes.
"""

import hashlib
import os

import pico_swd_id_scan as scanner


def check():
    expected_hash = "ac388ef8467e53642670c30135a5ca06c6703c888096f2669f44eeacba5bace5"
    with open("pico_swd_id_scan.py", "rb") as source:
        digest = hashlib.sha256(source.read()).digest().hex()
    assert digest == expected_hash, "Deployed scanner differs from reviewed source"
    assert "main.py" not in os.listdir(), "Unexpected startup program"
    assert "boot.py" not in os.listdir(), "Unexpected boot program"
    assert scanner.parity32(0) == 0
    assert scanner.parity32(1) == 1
    assert scanner.parity32(0xFFFFFFFF) == 0

    links = []

    class FakeLink:
        def __init__(self, clock, data):
            self.pair = (clock, data)
            self.reads = 0
            self.released = False
            links.append(self)

        def read_id(self):
            self.reads += 1
            return scanner.EXPECTED_DPIDR if self.reads < 3 else None

        def release(self):
            self.released = True

    assert scanner.scan(FakeLink, lambda *args: None) is None
    assert [link.pair for link in links] == [
        (0, 1), (0, 6), (4, 1), (4, 6), (5, 1), (5, 6)
    ]
    assert sum(link.reads for link in links) == 18
    assert all(link.released for link in links)

    def forbidden_link(*args):
        raise AssertionError("Cancellation tried to create a link")

    assert scanner.main(
        make_link=forbidden_link,
        ask=lambda prompt: "cancel",
        emit=lambda *args: None,
    ) is None
    print("PICO_RUNTIME_CHECK_PASS")
    print("Reviewed file hash matched; no startup program present")
    print("Import, parity, six-pair/18-read bound, release and cancellation passed")
    print("No machine.Pin calls or physical SWD transactions were performed")


check()
