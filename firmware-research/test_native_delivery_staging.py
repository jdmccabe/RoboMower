"""Execute the actual SDK signed-stage/retirement wrappers offline.

The unchanged owner-signed inert fixture checks the outer 196-byte API on both
exact images. Storage and settings boundaries are modeled, not hardware.
Set NATIVE_DELIVERY_SIGNED_CHECK=1 only after sealing/signing to check the two
actual release packages through the same native RSA and stage implementation.
"""
import os
import struct
import unittest
from unittest.mock import patch

import native_delivery_bundle as bundle
import test_native_owner_staging as native
from onboard_logger.inspect_bindings import CALLBACK
from test_owner_installer_policy import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_PC, UC_ARM_REG_LR

REQUEST, ARGUMENT = 0x20010000, 0x20011000


class SDKStageVM(native.ExtractionVM):
    def __init__(self, signature, *, fail_retire=False):
        self.replies, self.fail_retire = [], fail_retire
        super().__init__(signature)
        self.cpu.mem_write(REQUEST, struct.pack('<IHHHHI',1,4842,1,0,196,ARGUMENT))
        self.cpu.mem_write(ARGUMENT,native.NAME.ljust(196,b'\0'))
        self.cpu.reg_write(UC_ARM_REG_R0,REQUEST)
        self.cpu.reg_write(UC_ARM_REG_R1,CALLBACK|1)

    def hook(self,cpu,address,size,user):
        if address == CALLBACK:
            self.replies.append(tuple(cpu.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)))
            cpu.reg_write(UC_ARM_REG_PC,cpu.reg_read(UC_ARM_REG_LR))
        elif address == 0x080598D4:
            self.finish(len(self.string(cpu.reg_read(UC_ARM_REG_R0))))
        elif (0x08053712 <= address < 0x0805381C or 0x0819E552 <= address < 0x0819E5B8
              or 0x0819E64E <= address < 0x0819E656 or 0x0805E796 <= address < 0x0805E79E):
            pass
        elif address == 0x080646FC and cpu.reg_read(UC_ARM_REG_R1) == 280:
            assert cpu.reg_read(UC_ARM_REG_R0) == 0
            self.storage_calls.append(('retire',0,280))
            if not self.fail_retire: self.spi[:4096] = b'\xff'*4096
            self.finish(int(not self.fail_retire))
        else:
            super().hook(cpu,address,size,user)


def run_stage(image,name,payload,signature):
    with patch.multiple(native,IMAGE=image,NAME=name.encode(),SIG=name[:-4].encode()+b'.sig',PAYLOAD=payload):
        vm = SDKStageVM(signature)
        vm.run(0x0819E552,30_000_000)
        return vm


class SDKTests(unittest.TestCase):
    def test_real_sdk_accepts_exact_ascii196_owner_signature_and_commits_header_last(self):
        for mode in ('diagnostic','restore'):
            image = bundle.assets(mode)['before']
            self.assertEqual(struct.unpack_from('<HHI',image,0x2503C),(4842,1,0x0819E553))
            vm = run_stage(image,native.NAME.decode(),native.PAYLOAD,native.SIGNATURE)
            self.assertEqual(vm.replies,[(REQUEST,0,0,0)])
            self.assertEqual(vm.storage_calls[-1],('write',0,24))
            self.assertEqual(vm.spi[24:24+len(native.PAYLOAD)],native.PAYLOAD)
            self.assertFalse(vm.open_files)

    def test_changed_signature_rejected_by_real_sdk_before_storage(self):
        wrong = bytearray(native.SIGNATURE); wrong[0] ^= 1
        vm = run_stage(bundle.assets('diagnostic')['before'],native.NAME.decode(),native.PAYLOAD,bytes(wrong))
        self.assertEqual(vm.replies,[(REQUEST,1,0,0)])
        self.assertFalse(vm.storage_calls or vm.settings or vm.open_files)

    def test_real_sdk_retirement_propagates_native_erase_failure_and_success(self):
        for fail in (False,True):
            with patch.object(native,'IMAGE',bundle.assets('diagnostic')['before']):
                vm = SDKStageVM(native.SIGNATURE,fail_retire=fail)
                vm.run(0x0819E598)
            self.assertEqual(vm.replies,[(REQUEST,int(fail),0,0)])
            self.assertEqual(vm.storage_calls,[('retire',0,280)])
            self.assertFalse(vm.settings)

    @unittest.skipUnless(os.environ.get('NATIVE_DELIVERY_SIGNED_CHECK') == '1','Post-signing exact-package check only')
    def test_both_actual_signed_release_packages_pass_native_sdk_rsa_and_full_stage(self):
        for mode in ('diagnostic','restore'):
            item = bundle.bundle(mode)
            vm = run_stage(item['before'],item['name'],item['payload'],item['files'][item['name'][:-4]+'.sig'])
            self.assertEqual(vm.replies,[(REQUEST,0,0,0)])
            self.assertEqual(vm.spi[24:24+len(item['payload'])],item['payload'])
            self.assertEqual(vm.storage_calls[-1],('write',0,24))
            self.assertFalse(vm.open_files)


if __name__ == '__main__':
    unittest.main()
