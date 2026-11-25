"""Execute the native checksum adapter, extension and native SHA256 offline.

Only the existing access decision, response callback and ordinary-file operation
are mocked. Native memory helpers execute. Page protections prevent other RAM
or flash writes; before/after checks cover the rest of the SHA state page.
The CRC model is reused from the accepted file-verifier tests.
No hardware or key access.
"""
import hashlib
from pathlib import Path
import struct
import sys
import unittest
import prepare_wireless_verifier as patch

sys.path.insert(0,str(patch.ROOT/'tools/firmware-analysis-deps'))
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE,UC_PROT_READ,UC_PROT_WRITE,UC_PROT_EXEC
from test_owner_file_verifier import NativeFileVM
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC

REGS=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
SAVED=(UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11)
ENTRY,RETURN,CALLBACK=0x081A5A98,0x08020100,0x08020104
FRAME,INPUT,STACK=0x20001000,0x20002000,0x2004E000
# Decode the actual two native literal-pool pointers; do not infer which is
# the component state from their numeric addresses.
BASE_BYTES=patch.BASELINE.read_bytes()
INIT_FLAGS=struct.unpack_from('<I',BASE_BYTES,0x37bf8)[0]
HASH_STATE=struct.unpack_from('<I',BASE_BYTES,0x37bfc)[0]+0x1000
HASH_BUSY=HASH_STATE+4

class NativeChecksum:
    def __init__(self,image,parameters,permit=True,declared_length=None,fail_at=None):
        self.image=image;self.permit=permit;self.authorized=[];self.original=[];self.hash_calls=[];self.responses=[];self.returned=False
        self.fail_at=fail_at
        cpu=self.cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        cpu.mem_map(0x08000000,0x200000);cpu.mem_write(0x08000000,image)
        cpu.mem_protect(0x08000000,0x200000,UC_PROT_READ|UC_PROT_EXEC)
        cpu.mem_map(0x20000000,0x50000)
        cpu.mem_write(INIT_FLAGS,b'\1');cpu.mem_write(HASH_STATE,b'\1')
        self.crc=0xffffffff;cpu.mem_map(0x40023000,0x1000)
        cpu.hook_add(UC_HOOK_MEM_READ,self.crc_read,begin=0x40023000,end=0x4002300b)
        cpu.hook_add(UC_HOOK_MEM_WRITE,self.crc_write,begin=0x40023000,end=0x4002300b)
        cpu.mem_write(FRAME,struct.pack('<I',0x20003000))
        cpu.mem_write(FRAME+10,struct.pack('<H',len(parameters) if declared_length is None else declared_length))
        cpu.mem_write(FRAME+12,struct.pack('<I',INPUT));cpu.mem_write(INPUT,parameters)
        cpu.mem_protect(0x20000000,0x50000,UC_PROT_READ)
        cpu.mem_protect(0x20002000,0x1000,UC_PROT_READ|UC_PROT_WRITE)
        cpu.mem_protect(HASH_STATE&~0xfff,0x1000,UC_PROT_READ|UC_PROT_WRITE)
        cpu.mem_protect(0x20040000,STACK-0x20040000,UC_PROT_READ|UC_PROT_WRITE)
        cpu.hook_add(UC_HOOK_CODE,self.hook)
        cpu.hook_add(UC_HOOK_MEM_WRITE,self.mmio_write,begin=0x40023000,end=0x40023fff)
    def finish(self,value):
        self.cpu.reg_write(UC_ARM_REG_R0,value);self.cpu.reg_write(UC_ARM_REG_PC,self.cpu.reg_read(UC_ARM_REG_LR))
    def mmio_write(self,cpu,access,address,size,value,user):
        if size!=4 or address not in (0x40023000,0x40023008):raise AssertionError('Unexpected peripheral write '+hex(address))
    crc_read=NativeFileVM.crc_read
    crc_write=NativeFileVM.crc_write
    def string(self,pointer):return bytes(self.cpu.mem_read(pointer,196)).split(b'\0',1)[0]
    def hook(self,cpu,address,size,user):
        if address not in (RETURN,CALLBACK,0x08172FDA,0x0805950C,0x08037740,0x0803778A,0x080377CC,self.fail_at):return
        r0,r1,r2,r3=(cpu.reg_read(r) for r in REGS)
        if address==RETURN:self.returned=True;cpu.emu_stop()
        elif address==CALLBACK:
            assert r0==FRAME
            self.responses.append((r1,bytes(cpu.mem_read(r3,r2)) if r2 else b''));self.finish(0)
        elif address==0x08172FDA:
            self.authorized.append(self.string(r1));self.finish(int(self.permit))
        elif address==0x0805950C:
            args=struct.unpack('<4I',bytes(cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP),16)))
            self.original.append((r0,r1,r2,self.string(r3),args))
            if self.string(r3)==b'ordinary.bin':
                digest=hashlib.sha256(b'ordinary file content').digest()
                cpu.mem_write(args[2],digest);cpu.mem_write(args[3],struct.pack('<I',32));self.finish(1)
            else:self.finish(0)
        elif address==self.fail_at:self.finish(0xfa3)
        elif address in (0x08037740,0x0803778A,0x080377CC):self.hash_calls.append(address)
    def run(self):
        self.responses=[];self.returned=False
        page=HASH_STATE&~0xfff;before=bytes(self.cpu.mem_read(page,0x1000))
        self.cpu.reg_write(UC_ARM_REG_R0,FRAME);self.cpu.reg_write(UC_ARM_REG_R1,CALLBACK|1)
        self.cpu.reg_write(UC_ARM_REG_SP,STACK);self.cpu.reg_write(UC_ARM_REG_LR,RETURN|1)
        for n,reg in enumerate(SAVED):self.cpu.reg_write(reg,0x44000000+n)
        self.cpu.emu_start(ENTRY|1,RETURN+2,count=10_000_000)
        assert self.returned and self.cpu.reg_read(UC_ARM_REG_SP)==STACK
        assert [self.cpu.reg_read(r) for r in SAVED]==[0x44000000+n for n in range(len(SAVED))]
        assert len(self.responses)==1
        after=bytes(self.cpu.mem_read(page,0x1000))
        assert all(a==b or HASH_BUSY<=page+n<HASH_STATE+124 for n,(a,b) in enumerate(zip(before,after)))
        return self.responses[0]

def parameters(offset=0,path=None,algorithm=1,handling=1,volume=0):
    return bytes((algorithm,handling,volume))+(patch.PREFIX+f'{offset:06x}'.encode() if path is None else path)+b'\0'

class Fingerprints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.image,cls.metadata=patch.build(patch.BASELINE.read_bytes())
    def test_fixed_block_digest_matches_actual_flash_bytes(self):
        vm=NativeChecksum(self.image,parameters())
        self.assertEqual(vm.run(),(0,struct.pack('<I',32)+hashlib.sha256(self.image[:patch.BLOCK]).digest()))
        self.assertEqual(len(vm.authorized),1);self.assertEqual(vm.original,[])
        self.assertEqual(vm.hash_calls,[0x08037740,0x0803778A,0x080377CC])
    def test_middle_annex_and_final_blocks_match(self):
        for offset in (0x4000,0x100000,0x1ac000,0x1fc000):
            with self.subTest(offset=hex(offset)):
                vm=NativeChecksum(self.image,parameters(offset))
                self.assertEqual(vm.run(),(0,struct.pack('<I',32)+hashlib.sha256(self.image[offset:offset+patch.BLOCK]).digest()))
    def test_mutated_flash_changes_its_fingerprint(self):
        changed=bytearray(self.image);changed[0x100100]^=1
        result=NativeChecksum(bytes(changed),parameters(0x100000)).run()
        self.assertEqual(result,(0,struct.pack('<I',32)+hashlib.sha256(changed[0x100000:0x104000]).digest()))
        self.assertNotEqual(result[1][4:],hashlib.sha256(self.image[0x100000:0x104000]).digest())
    def test_reserved_name_requires_canonical_aligned_in_range_offset(self):
        for suffix in (b'200000',b'000001',b'1FC000',b'000000x',b'fffffff',b'000',b'zzzzzz'):
            vm=NativeChecksum(self.image,parameters(path=patch.PREFIX+suffix))
            self.assertEqual(vm.run(),(1,b''));self.assertEqual(vm.hash_calls,[]);self.assertEqual(vm.original,[])
    def test_reserved_path_rejects_other_algorithm_volume_or_handling(self):
        for options in (dict(algorithm=0),dict(algorithm=3),dict(handling=0),dict(volume=1)):
            vm=NativeChecksum(self.image,parameters(**options))
            self.assertEqual(vm.run(),(1,b''));self.assertEqual(vm.hash_calls,[]);self.assertEqual(vm.original,[])
    def test_original_file_checksum_receives_unchanged_arguments(self):
        vm=NativeChecksum(self.image,parameters(path=b'ordinary.bin'))
        self.assertEqual(vm.run(),(0,struct.pack('<I',32)+hashlib.sha256(b'ordinary file content').digest()))
        self.assertEqual(vm.hash_calls,[]);self.assertEqual(len(vm.original),1)
        algorithm,handling,volume,path,args=vm.original[0]
        self.assertEqual((algorithm,handling,volume,path),(1,1,0,b'ordinary.bin'))
        self.assertEqual(args[:2],(0,240));self.assertEqual(args[2]-args[3],4)
    def test_native_access_denial_and_input_validation_precede_hashing(self):
        cases=(NativeChecksum(self.image,parameters(),permit=False),
               NativeChecksum(self.image,parameters(),declared_length=4),
               NativeChecksum(self.image,b'\1\1\0'+patch.PREFIX+b'0'*(196-len(patch.PREFIX))))
        for vm in cases:
            self.assertEqual(vm.run(),(1,b''));self.assertEqual(vm.hash_calls,[]);self.assertEqual(vm.original,[])
    def test_busy_hash_context_is_untouched_and_not_finalized(self):
        vm=NativeChecksum(self.image,parameters());vm.cpu.mem_write(HASH_BUSY,b'\1')
        before=bytes(vm.cpu.mem_read(HASH_STATE,0x80))
        self.assertEqual(vm.run(),(1,b''));self.assertEqual(vm.hash_calls,[0x08037740])
        self.assertEqual(bytes(vm.cpu.mem_read(HASH_STATE,0x80)),before)
    def test_update_or_final_failure_releases_native_busy_context(self):
        for address in (0x0802cf4e,0x0802cf7c):
            vm=NativeChecksum(self.image,parameters(),fail_at=address)
            self.assertEqual(vm.run(),(1,b''));self.assertEqual(vm.cpu.mem_read(HASH_BUSY,1),b'\0')
            self.assertEqual(vm.hash_calls,[0x08037740,0x0803778A,0x080377CC])
    def test_repeated_calls_release_context(self):
        vm=NativeChecksum(self.image,parameters());first=vm.run()
        self.assertEqual(vm.cpu.mem_read(HASH_BUSY,1),b'\0')
        self.assertEqual(vm.run(),first);self.assertEqual(vm.cpu.mem_read(HASH_BUSY,1),b'\0')
    def test_native_boot_validator_accepts_candidate(self):
        from test_wifi_transport_patch import boot_validator
        self.assertEqual(boot_validator(self.image),1)
        self.assertEqual(self.metadata['sectors'],[21,23])

if __name__=='__main__':unittest.main(verbosity=2)
