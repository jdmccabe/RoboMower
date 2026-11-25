"""Native signed-file verification and staging; storage/settings I/O mocked.

This checks that rejection cannot erase staging, and acceptance commits its
header last. It is not physical SPI, power-loss or installer execution proof.
"""
from pathlib import Path
import struct
import unittest
from test_owner_file_verifier import NativeFileVM
from test_owner_installer_policy import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from unicorn.arm_const import UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / 'private/owner-updater-20261024'
NAME = b'cxu-2e1aa1ca0be4fbf2.bin'
SIG = b'cxu-2e1aa1ca0be4fbf2.sig'
PAYLOAD = (PRIVATE / 'inert-package' / NAME.decode()).read_bytes()
SIGNATURE = (PRIVATE / 'inert-package' / SIG.decode()).read_bytes()
IMAGE = (PRIVATE / 'auth-artifacts/candidate-full.bin').read_bytes()


class ExtractionVM(NativeFileVM):
    def __init__(self, signature=SIGNATURE, fail_stage_write=None):
        self.spi = bytearray(b'\xff' * 0x50000)
        self.storage_calls = []
        self.settings = []
        self.fail_stage_write = fail_stage_write
        super().__init__(IMAGE, {NAME: PAYLOAD, SIG: signature})
        self.cpu.reg_write(UC_ARM_REG_C1_C0_2, 0xF00000)
        self.cpu.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        self.cpu.mem_write(0x20008C68,b'\1')
        self.cpu.mem_write(0x20030134,b'\1')
        self.cpu.mem_write(0x20001000,NAME+b'\0')
        self.cpu.reg_write(UC_ARM_REG_R0,0x20001000)

    def hook(self,cpu,address,size,user):
        r0,r1,r2,r3=(cpu.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3))
        if address==0x0803FD60:
            self.finish(len(self.string(r0)))
        elif address==0x08062964:
            text=self.string(r0);index=text.rfind(bytes([r1]))
            self.finish(0 if index<0 else r0+index)
        elif address==0x0806411C:
            index=self.string(r0).find(self.string(r1))  # Native strstr returns a pointer.
            self.finish(0 if index<0 else r0+index)
        elif address==0x080423DC:
            assert 0 <= r2 <= 196
            cpu.mem_write(r0,bytes(cpu.mem_read(r1,r2)));self.finish(r0)
        elif address==0x080646FC:
            assert r0==0 and r1==len(PAYLOAD)+24
            self.storage_calls.append(('erase',r0,r1));self.spi[:r1]=b'\xff'*r1
            self.finish(1)
        elif address==0x080645D8:
            assert 0 <= r1 < len(PAYLOAD)+24 and 0 < r2 <= 64 and r1+r2 <= len(PAYLOAD)+24
            self.storage_calls.append(('write',r1,r2))
            if self.fail_stage_write==r1:self.finish(0)
            else:self.spi[r1:r1+r2]=cpu.mem_read(r0,r2);self.finish(1)
        elif address==0x08037FCC:
            self.settings.append((r0,r1,r2,bytes(cpu.mem_read(r3,r2))))
            assert (r0,r1,r2)==(0x175,0,1)
            self.finish(0)  # Settings resultSuccess, not a reset/event dispatch.
        elif (0x0805E706 <= address < 0x0805E732 or 0x0805E790 <= address < 0x0805E796
              or 0x0805E95A <= address < 0x0805EAAA or 0x080677CC <= address < 0x08067910):
            pass
        else:super().hook(cpu,address,size,user)


class NativeOwnerStagingTests(unittest.TestCase):
    def test_changed_signature_rejected_without_touching_stage(self):
        sig=bytearray(SIGNATURE);sig[0]^=1
        vm=ExtractionVM(bytes(sig));self.assertEqual(vm.run(0x0805E706,20_000_000),0)
        self.assertEqual(vm.storage_calls,[]);self.assertEqual(vm.settings,[])
        self.assertEqual(vm.open_files,{})

    def test_exact_signed_file_stages_body_then_commits_header_last(self):
        vm=ExtractionVM();self.assertEqual(vm.run(0x0805E706,20_000_000),1)
        h=struct.pack('<5I',1,len(PAYLOAD),sum(PAYLOAD),0,24)
        expected=h+struct.pack('<I',sum(h))+PAYLOAD
        self.assertEqual(vm.spi[:len(expected)],expected)
        self.assertEqual(vm.storage_calls[0],('erase',0,len(expected)))
        self.assertEqual(vm.storage_calls[-1],('write',0,24))
        self.assertEqual(vm.settings,[(0x175,0,1,b'\1')])
        self.assertEqual(vm.open_files,{})

    def test_body_write_failure_does_not_commit_header(self):
        vm=ExtractionVM(fail_stage_write=24);self.assertEqual(vm.run(0x0805E706,20_000_000),0)
        self.assertEqual(vm.spi[:24],b'\xff'*24)
        self.assertEqual(vm.settings,[]);self.assertEqual(vm.open_files,{})


if __name__=='__main__':unittest.main(verbosity=2)
