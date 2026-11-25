"""Batched stdout capture for MicroPython raw REPL's two EOT markers."""
import time


def stdout_lines(serial_port, idle_timeout=30):
    phase = 0
    pending_line = b""
    error = b""
    deadline = time.monotonic() + idle_timeout
    while True:
        count = max(1, min(16384, serial_port.in_waiting))
        packet = serial_port.read(count)
        if not packet:
            if time.monotonic() >= deadline:
                raise TimeoutError("Pico raw stream stalled")
            continue
        deadline = time.monotonic() + idle_timeout
        while packet:
            part, separator, rest = packet.partition(b"\x04")
            if phase == 0:
                pending_line += part
                while b"\n" in pending_line:
                    line, pending_line = pending_line.split(b"\n", 1)
                    yield line.decode("utf-8") + "\n"
                if separator and pending_line:
                    yield pending_line.decode("utf-8")
                    pending_line = b""
            else:
                error += part
            if separator:
                phase += 1
                if phase == 2:
                    if error:
                        raise RuntimeError("Pico execution failed: " + error.decode("utf-8", "replace"))
                    return
            packet = rest
