"""Execute native file hashing/RSA with only file I/O and logging mocked.

No mower access. Test keys exist only in process memory. The read-error case
must fail before any owner-routing candidate is considered for installation.
"""
import hashlib
import struct
import unittest

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa, padding, utils
from prepare_owner_installer import build, BASE_IMAGE, FILENAME
from test_owner_installer_policy import NativeRSAVM
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3

NAME = b'cxu-0123456789abcdef.bin'
SIG = b'cxu-0123456789abcdef.sig'


class NativeFileVM(NativeRSAVM):
    def __init__(self, image, files, fail_after=None):
        self.files, self.open_files, self.fail_after = files, {}, fail_after
        self.failed_reads = []
        super().__init__(image)
        # RM0386 section4: fixed polynomial0x04C11DB7, word input, resetFFFFFFFF.
        # https://www.st.com/resource/en/reference_manual/rm0386-stm32f469xx-and-stm32f479xx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf
        self.crc = 0xFFFFFFFF
        self.cpu.mem_map(0x40023000, 0x1000)
        self.cpu.hook_add(UC_HOOK_MEM_READ, self.crc_read, begin=0x40023000, end=0x4002300B)
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, self.crc_write, begin=0x40023000, end=0x4002300B)

    def crc_read(self, cpu, access, address, size, value, user):
        assert size == 4 and address in (0x40023000, 0x40023008)
        cpu.mem_write(address, struct.pack('<I', self.crc if address == 0x40023000 else 0))

    def crc_write(self, cpu, access, address, size, value, user):
        assert size == 4 and address in (0x40023000, 0x40023008)
        if address == 0x40023008:
            assert value == 1
            self.crc = 0xFFFFFFFF
        else:
            self.crc ^= value
            for _ in range(32):
                self.crc = ((self.crc << 1) ^ (0x04C11DB7 if self.crc & 0x80000000 else 0)) & 0xFFFFFFFF

    def string(self, pointer):
        value = bytes(self.cpu.mem_read(pointer, 196)).split(b'\0', 1)[0]
        assert len(value) < 196
        return value

    def hook(self, cpu, address, size, user):
        if address == 0x08063E7C:
            context = cpu.reg_read(UC_ARM_REG_R0)
            assert cpu.reg_read(UC_ARM_REG_R1) == 0
            name = self.string(cpu.reg_read(UC_ARM_REG_R2))
            if name not in self.files:
                self.finish(0)
            else:
                assert context not in self.open_files
                self.open_files[context] = [name, 0]
                self.finish(1)
        elif address == 0x08063FC6:
            context, count, dest, out_count = (cpu.reg_read(r) for r in
                (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
            name, offset = self.open_files[context]
            assert 0 < count <= 256
            failure = self.fail_after
            if isinstance(failure, int):
                failure = (NAME, failure)
            if failure is not None and name == failure[0] and offset >= failure[1]:
                cpu.mem_write(out_count, bytes(4))
                self.failed_reads.append((name.decode(), offset))
                self.finish(0)  # Native SPIFFS wrapper returns false on error.
            else:
                data = self.files[name][offset:offset + count]
                if data:
                    cpu.mem_write(dest, data)
                cpu.mem_write(out_count, struct.pack('<I', len(data)))
                self.open_files[context][1] += len(data)
                self.finish(1)  # Including successful EOF with zero bytes.
        elif address == 0x08063FB0:
            self.finish(len(self.files[self.open_files[cpu.reg_read(UC_ARM_REG_R0)][0]]))
        elif address == 0x08063FEA:
            del self.open_files[cpu.reg_read(UC_ARM_REG_R0)]
            self.finish(1)
        elif address == 0x0803FA7C:
            self.finish(1)  # Logging boundary only.
        elif (0x08059624 <= address < 0x08059786 or 0x0803754A <= address < 0x08037560
              or 0x08037740 <= address < 0x08037820):
            return  # Native file-verification and SHA helpers execute unchanged.
        else:
            super().hook(cpu, address, size, user)


class OwnerFileVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.image, cls.metadata = build(BASE_IMAGE.read_bytes(),
            cls.key.public_key().public_numbers().n.to_bytes(256, 'big'))

    def verify(self, payload, signed_payload=None, signature=None, fail_after=None):
        digest = hashlib.sha256(payload if signed_payload is None else signed_payload).digest()
        if signature is None:
            signature = self.key.sign(digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
        vm = NativeFileVM(self.image, {NAME: payload, SIG: signature}, fail_after)
        vm.cpu.mem_write(0x20008C68, b'\1')
        vm.cpu.mem_write(0x20030134, b'\1')
        vm.cpu.mem_write(0x20001000, NAME + b'\0')
        vm.cpu.mem_write(0x20001200, SIG + b'\0')
        vm.cpu.reg_write(UC_ARM_REG_R0, 0x20001000)
        vm.cpu.reg_write(UC_ARM_REG_R1, 0x20001200)
        vm.cpu.reg_write(UC_ARM_REG_R2, 7)
        result = vm.run(FILENAME, instructions=7_000_000)
        self.assertEqual(vm.open_files, {})
        return result, vm

    def test_native_hash_and_rsa_accept_complete_owner_file(self):
        payload = bytes((n * 37 + 11) % 256 for n in range(4097))
        result, vm = self.verify(payload)
        self.assertEqual(result, 1)
        self.assertEqual(len(vm.calls), 1)
        self.assertEqual(vm.calls[0][0], 'native-rsa-primitive')

    def test_native_hash_rejects_changed_file(self):
        payload = bytes(range(256)) * 2
        self.assertEqual(self.verify(payload + b'changed', signed_payload=payload)[0], 0)

    def test_wrong_signature_length_rejected_before_rsa(self):
        result, vm = self.verify(b'inert file', signature=bytes(255))
        self.assertEqual(result, 0)
        self.assertEqual(vm.calls, [])

    def test_owner_read_error_does_not_authenticate_only_a_signed_prefix(self):
        prefix = bytes(range(256))
        result, vm = self.verify(prefix + b'additional unread file data', signed_payload=prefix, fail_after=256)
        self.assertTrue(vm.failed_reads)
        self.assertEqual(result, 0, 'Owner verification must reject an I/O failure before EOF')

    def test_successful_empty_file_eof_is_not_a_read_error(self):
        self.assertEqual(self.verify(b'')[0], 1)

    def test_error_after_reading_all_body_bytes_still_rejected(self):
        payload = bytes(range(256))
        result, vm = self.verify(payload, fail_after=256)
        self.assertTrue(vm.failed_reads)
        self.assertEqual(result, 0)
        self.assertEqual(vm.calls, [])

    def test_signature_read_error_rejected_before_rsa(self):
        result, vm = self.verify(b'inert payload', fail_after=(SIG, 0))
        self.assertTrue(vm.failed_reads)
        self.assertEqual(result, 0)
        self.assertEqual(vm.calls, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
