"""Offline ARM routing tests, with both mocked and unchanged native RSA runs.

This does not prove filesystem staging, watchdog behavior, installation or
physical recovery. No private test key is saved.
"""
import hashlib
import re
import struct
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa, padding, utils
from prepare_owner_installer import build, BASE_IMAGE, FILENAME, MODULUS
from test_wifi_transport_patch import boot_validator
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
    UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

RETURN, STACK = 0x08020100, 0x2004F000
SAVED = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
         UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)


class VM:
    def __init__(self, image):
        c = self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        c.mem_map(0x08000000, 0x200000)
        c.mem_write(0x08000000, image)
        c.mem_protect(0x08000000, 0x200000, UC_PROT_READ | UC_PROT_EXEC)
        c.mem_map(0x20000000, 0x50000)
        self.returned, self.calls = False, []
        self.saved = {reg: 0x11223300 + i for i, reg in enumerate(SAVED)}
        for reg, value in self.saved.items():
            c.reg_write(reg, value)
        c.reg_write(UC_ARM_REG_SP, STACK)
        c.reg_write(UC_ARM_REG_LR, RETURN | 1)
        c.hook_add(UC_HOOK_CODE, self.hook)

    def word(self, address):
        return int.from_bytes(self.cpu.mem_read(address, 4), 'little')

    def finish(self, value):
        self.cpu.reg_write(UC_ARM_REG_R0, value)
        self.cpu.reg_write(UC_ARM_REG_PC, self.cpu.reg_read(UC_ARM_REG_LR))

    def hook(self, cpu, address, size, user):
        if address == RETURN:
            self.returned = True
            cpu.emu_stop()
        elif address == 0x08059624:
            self.calls.append(('file-verifier', cpu.reg_read(UC_ARM_REG_R0),
                               cpu.reg_read(UC_ARM_REG_R1), cpu.reg_read(UC_ARM_REG_R2)))
            self.finish(1)
        elif address == 0x080201B4:
            dest, src, length = (cpu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
            assert dest in (0x20008C6C, 0x20008E74) and 0 < length <= 256
            cpu.mem_write(dest, bytes(cpu.mem_read(src, length)))
            self.finish(dest)  # Copy boundary, not an RSA result.
        elif address == 0x0802E770:
            context = cpu.reg_read(UC_ARM_REG_R0)
            np, nl, ep, el = struct.unpack('<4I', cpu.mem_read(context, 16))
            assert nl == 256 and el == 3 and cpu.reg_read(UC_ARM_REG_R2) == 3
            n = int.from_bytes(cpu.mem_read(np, nl), 'big')
            e = int.from_bytes(cpu.mem_read(ep, el), 'big')
            digest = bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R1), 32))
            signature = bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R3), 256))
            self.calls.append(('rsa-primitive-host-mock', hashlib.sha256(n.to_bytes(256, 'big')).hexdigest()))
            try:
                rsa.RSAPublicNumbers(e, n).public_key().verify(signature, digest,
                    padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
                result = 0x3EB
            except InvalidSignature:
                result = 0
            self.finish(result)
        elif address == 0x08037CC2:
            raise AssertionError('Native assertion boundary entered')
        else:
            allowed = ((0x08037B00, 0x08037BF6), (0x08037532, 0x08037538),
                       (0x08045784, 0x080457C2), (0x08045878, 0x0804591C),
                       (0x081AF240, 0x081AF480))
            assert any(lo <= address < hi for lo, hi in allowed), f'Unexpected code {address:08X}'

    def run(self, entry, instructions=100_000):
        self.cpu.emu_start(entry | 1, RETURN + 2, count=instructions)
        assert self.returned, 'Bounded native routing did not return'
        assert self.cpu.reg_read(UC_ARM_REG_SP) == STACK
        for reg, value in self.saved.items():
            assert self.cpu.reg_read(reg) == value, 'Callee-saved register changed'
        return self.cpu.reg_read(UC_ARM_REG_R0)


class NativeRSAVM(VM):
    """Execute the software RSA primitive and memory copies without mocks."""
    def hook(self, cpu, address, size, user):
        if address == RETURN:
            return super().hook(cpu, address, size, user)
        if 0x08020000 <= address < 0x080373D4:
            if address == 0x0802E770:
                np, nl, ep, el = struct.unpack('<4I', cpu.mem_read(cpu.reg_read(UC_ARM_REG_R0), 16))
                assert nl == 256 and el == 3
                self.calls.append(('native-rsa-primitive', hashlib.sha256(cpu.mem_read(np, nl)).hexdigest()))
            return
        return super().hook(cpu, address, size, user)

    def run(self, entry, instructions=5_000_000):
        return super().run(entry, instructions)


class OwnerPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.modulus = cls.key.public_key().public_numbers().n.to_bytes(256, 'big')
        cls.base = BASE_IMAGE.read_bytes()
        cls.image, cls.metadata = build(cls.base, cls.modulus)

    def test_native_boot_validator_accepts_extended_image(self):
        self.assertEqual(boot_validator(self.image), 1)
        self.assertEqual(self.metadata['sectors'], [5, 6, 21, 23])
        self.assertEqual(self.image[:0x20000], self.base[:0x20000])
        self.assertEqual(self.image[MODULUS - 0x08000000:MODULUS - 0x08000000 + 256], self.modulus)

    def filename_key(self, name):
        vm = VM(self.image)
        pointer = 0 if name is None else 0x20001000
        if name is not None:
            vm.cpu.mem_write(pointer, name + b'\0')
        vm.cpu.reg_write(UC_ARM_REG_R0, pointer)
        vm.cpu.reg_write(UC_ARM_REG_R1, 0x20001200)
        vm.cpu.reg_write(UC_ARM_REG_R2, 7)
        self.assertEqual(vm.run(FILENAME), 1)
        self.assertEqual(len(vm.calls), 1)
        self.assertEqual(vm.calls[0][1:3], (pointer, 0x20001200))
        return vm.calls[0][3]

    def test_exact_owner_namespace_selects_owner_key(self):
        for token in (b'0123456789abcdef', b'aaaaaaaaaaaaaaaa', b'0000000000000000'):
            self.assertEqual(self.filename_key(b'cxu-' + token + b'.bin'), 0xF0)

    def test_vendor_names_and_malformed_owner_names_keep_vendor_key(self):
        for name in (None, b'', b'Install/40.75_Main-Installer-P21_112.1.bin',
                     b'cxu-0123456789ABCDEF.bin', b'cxu-0123456789abcdef.bin.gz',
                     b'../cxu-0123456789abcdef.bin', b'cxu-0123456789abcdef.bin.extra',
                     b'cxu-0123456789abcde.bin', b'cxu-0123456789abcdef0.bin',
                     b'cxu-0123456789abcdeg.bin', b'cxu-0123456789abcdef.sig'):
            with self.subTest(name=name):
                self.assertEqual(self.filename_key(name), 7)

    def verify(self, key_id, digest, signature, vm_type=VM):
        vm = vm_type(self.image)
        vm.cpu.mem_write(0x20008C68, b'\x01')
        vm.cpu.mem_write(0x20030134, b'\x01')
        vm.cpu.mem_write(0x20001000, digest)
        vm.cpu.mem_write(0x20001200, signature)
        vm.cpu.mem_write(STACK, struct.pack('<II', len(signature), 0x20001200))
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3),
                              (0, key_id, 32, 0x20001000)):
            vm.cpu.reg_write(reg, value)
        return vm.run(0x08037B00), vm.calls

    def test_native_owner_key_context_accepts_owner_signature_with_mocked_primitive(self):
        digest = hashlib.sha256(b'inert test payload, no installer').digest()
        signature = self.key.sign(digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
        result, calls = self.verify(0xF0, digest, signature)
        self.assertEqual(result, 1)
        self.assertEqual(calls, [('rsa-primitive-host-mock', hashlib.sha256(self.modulus).hexdigest())])

    def test_changed_payload_or_signature_rejected_with_mocked_primitive(self):
        digest = hashlib.sha256(b'inert test payload').digest()
        signature = self.key.sign(digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
        for d, s in ((bytes([digest[0] ^ 1]) + digest[1:], signature),
                     (digest, signature[:-1] + bytes([signature[-1] ^ 1]))):
            self.assertEqual(self.verify(0xF0, d, s)[0], 0)

    def test_vendor_key_still_uses_original_public_modulus(self):
        digest = hashlib.sha256(b'owner signature is not a vendor signature').digest()
        signature = self.key.sign(digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
        result, calls = self.verify(7, digest, signature)
        self.assertEqual(result, 0)
        self.assertEqual(calls, [('rsa-primitive-host-mock',
            '62af615effb810e6941c7c7aa1df3c11abb053621a4463af745e297e2a6ab8b4')])

    def test_unknown_key_not_admitted(self):
        result, calls = self.verify(0xF1, bytes(32), bytes(256))
        self.assertEqual(result, 0)
        self.assertEqual(calls, [])

    def test_unchanged_native_rsa_primitive_accepts_owner_signature(self):
        digest = hashlib.sha256(b'inert payload native RSA positive case').digest()
        signature = self.key.sign(digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
        result, calls = self.verify(0xF0, digest, signature, NativeRSAVM)
        self.assertEqual(result, 1)
        self.assertEqual(calls, [('native-rsa-primitive', hashlib.sha256(self.modulus).hexdigest())])

    def test_unchanged_native_rsa_rejects_changed_data_and_signature(self):
        digest = hashlib.sha256(b'inert payload native RSA negative cases').digest()
        signature = self.key.sign(digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
        for d, s in ((bytes([digest[0] ^ 1]) + digest[1:], signature),
                     (digest, signature[:-1] + bytes([signature[-1] ^ 1]))):
            self.assertEqual(self.verify(0xF0, d, s, NativeRSAVM)[0], 0)

    def test_unchanged_native_vendor_rsa_rejects_owner_signature(self):
        digest = hashlib.sha256(b'keep vendor authentication distinct').digest()
        signature = self.key.sign(digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
        result, calls = self.verify(7, digest, signature, NativeRSAVM)
        self.assertEqual(result, 0)
        self.assertEqual(calls, [('native-rsa-primitive',
            '62af615effb810e6941c7c7aa1df3c11abb053621a4463af745e297e2a6ab8b4')])

    def test_builder_rejects_changed_base_and_invalid_public_modulus(self):
        with self.assertRaisesRegex(ValueError, 'accepted transport'):
            build(bytes(0x200000), self.modulus)
        with self.assertRaisesRegex(ValueError, 'owner public modulus'):
            build(self.base, bytes(256))


if __name__ == '__main__':
    unittest.main(verbosity=2)
