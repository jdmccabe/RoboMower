"""Offline CPU tests for the proposed private-LAN update transport hook.

This emulates one getter, not a complete mower or a successful Wi-Fi session.
Set WIFI_TEST_IMAGE to test a candidate; the original image is the baseline.
"""
import os
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools/firmware-analysis-deps"))
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
    UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)

ORIGINAL = ROOT / "private/first-write-test-20261023/artifacts/original-full.bin"
IMAGE = Path(os.environ.get("WIFI_TEST_IMAGE", str(ORIGINAL)))
ENTRY = 0x0806FCA4
RETURN = 0x08020100
OUTPUT = 0x20001000
STACK = 0x20008000
SAVED = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
         UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)


def emulate(image, backend=1, host=b"192.168.1.20", tls=1,
            config_present=True, host_available=True, terminate=True):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    cpu.mem_map(0x08000000, 0x200000)
    cpu.mem_write(0x08000000, image)
    cpu.mem_map(0x20000000, 0x10000)
    cpu.mem_map(0xC0000000, 0x4000)
    cpu.mem_write(OUTPUT, b"\x7e")
    for n in range(4):
        profile = 0xC0001000 + n * 0x40
        cpu.mem_write(0xC0000004 + n * 0x18C, struct.pack("<I", profile))
        cpu.mem_write(profile + 0x12, bytes([tls]))
    saved = {r: 0x11220000 + n * 0x101 for n, r in enumerate(SAVED)}
    for reg, value in saved.items():
        cpu.reg_write(reg, value)
    cpu.reg_write(UC_ARM_REG_R0, backend)
    cpu.reg_write(UC_ARM_REG_R1, OUTPUT)
    cpu.reg_write(UC_ARM_REG_R2, 0x22222222)
    cpu.reg_write(UC_ARM_REG_R3, 0x33333333)
    cpu.reg_write(UC_ARM_REG_SP, STACK)
    cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
    host_calls = []
    completed = []

    def read_word(address):
        return struct.unpack("<I", cpu.mem_read(address, 4))[0]

    def finish_call(value):
        cpu.reg_write(UC_ARM_REG_R0, value)
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def code_hook(_cpu, address, _size, _data):
        if address == RETURN:
            completed.append(True)
            cpu.emu_stop()
        elif address in (0x08071BA6, 0x08071AD0):
            finish_call(1)
        elif address == 0x080380A4:
            assert cpu.reg_read(UC_ARM_REG_R0) == 0x1F1
            assert cpu.reg_read(UC_ARM_REG_R3) == 1
            target = read_word(cpu.reg_read(UC_ARM_REG_SP))
            assert target == OUTPUT
            if config_present:
                cpu.mem_write(target, bytes([tls]))
            finish_call(int(config_present))
        elif address == 0x0806F2F6:
            assert cpu.reg_read(UC_ARM_REG_R0) == 1
            assert cpu.reg_read(UC_ARM_REG_R1) == 100
            target = cpu.reg_read(UC_ARM_REG_R2)
            port = cpu.reg_read(UC_ARM_REG_R3)
            assert STACK - 200 <= target < STACK
            assert port == target + 100
            host_calls.append(host)
            if host_available:
                payload = (host + b"\0") if terminate else host
                assert len(payload) <= 100
                cpu.mem_write(target, payload)
                cpu.mem_write(port, struct.pack("<H", 53884))
            for reg in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12):
                cpu.reg_write(reg, 0xAABBCCDD)
            finish_call(int(host_available))

    def write_hook(_cpu, _access, address, size, _value, _data):
        assert (STACK - 200 <= address and address + size <= STACK) or (address == OUTPUT and size == 1), hex(address)

    cpu.hook_add(UC_HOOK_CODE, code_hook)
    cpu.hook_add(UC_HOOK_MEM_WRITE, write_hook)
    cpu.emu_start(ENTRY | 1, RETURN + 2, count=3000)
    assert completed, "Getter did not return within the instruction bound"
    assert cpu.reg_read(UC_ARM_REG_SP) == STACK
    for reg, value in saved.items():
        assert cpu.reg_read(reg) == value, f"Callee-saved register changed: {reg}"
    return cpu.reg_read(UC_ARM_REG_R0), cpu.mem_read(OUTPUT, 1)[0], host_calls


def boot_validator(image):
    """Execute the unchanged native boot validator and byte-sum routine."""
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    cpu.mem_map(0x08000000, 0x200000)
    cpu.mem_write(0x08000000, bytes(image))
    cpu.mem_map(0x20000000, 0x40000)
    cpu.reg_write(UC_ARM_REG_SP, STACK)
    cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
    returned = []

    def stop(_cpu, _address, _size, _data):
        returned.append(True)
        cpu.emu_stop()

    cpu.hook_add(UC_HOOK_CODE, stop, begin=RETURN, end=RETURN)
    cpu.emu_start(0x08006E9B, RETURN + 2, timeout=3000000, count=20000000)
    assert returned, "Boot validation exceeded its emulator budget"
    assert cpu.reg_read(UC_ARM_REG_SP) == STACK
    return cpu.reg_read(UC_ARM_REG_R0)


class WifiTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = IMAGE.read_bytes()
        assert len(cls.image) == 0x200000

    def test_private_ipv4_update_backend_can_use_local_transport(self):
        for host in (b"10.0.0.1", b"10.255.254.1", b"172.16.0.1", b"172.31.255.254", b"192.168.1.20"):
            for config_present in (False, True):
                with self.subTest(host=host, config_present=config_present):
                    ret, tls, _ = emulate(self.image, host=host, config_present=config_present)
                    self.assertEqual((ret, tls), (1, 0))

    def test_public_names_addresses_and_malformed_input_keep_tls(self):
        hosts = (b"fota.husqvarna.net", b"example.com", b"8.8.8.8", b"172.15.1.1",
                 b"172.32.1.1", b"192.167.1.1", b"127.0.0.1", b"169.254.1.1",
                 b"192.168.evil.com", b"10.0.0.1.example.com", b"10.0.0.256",
                 b"10.0.0.-1", b"10.0.0.1 ", b"10.0.0.1:80", b"10.0.0",
                 b"10..0.1", b"010.0.0.1", b"10.00.0.1", b"0x0a.0.0.1",
                 b"10.0.0.0001", b"", b"::1")
        for host in hosts:
            with self.subTest(host=host):
                self.assertEqual(emulate(self.image, host=host)[:2], (1, 1))

    def test_other_backends_are_unchanged(self):
        for backend in (0, 2, 3):
            for tls in (0, 1):
                with self.subTest(backend=backend, tls=tls):
                    ret, observed, calls = emulate(self.image, backend=backend, tls=tls)
                    self.assertEqual((ret, observed, calls), (1, tls, []))

    def test_disabled_tls_and_failed_hostname_read_are_unchanged(self):
        self.assertEqual(emulate(self.image, tls=0)[:2], (1, 0))
        self.assertEqual(emulate(self.image, host_available=False)[:2], (1, 1))

    def test_invalid_backend_does_not_write_output(self):
        for backend in (4, 255):
            self.assertEqual(emulate(self.image, backend=backend), (0, 0x7E, []))

    def test_nonterminated_hostname_is_bounded(self):
        self.assertEqual(emulate(self.image, host=b"1" * 100, terminate=False)[:2], (1, 1))

    def test_native_boot_validator_accepts_image(self):
        self.assertEqual(boot_validator(self.image), 1)

    def test_native_boot_validator_rejects_corruption(self):
        damaged = bytearray(self.image)
        damaged[0x40000] ^= 1
        self.assertEqual(boot_validator(damaged), 0)
        damaged = bytearray(self.image)
        damaged[0x1FFF0C] ^= 1
        self.assertEqual(boot_validator(damaged), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
