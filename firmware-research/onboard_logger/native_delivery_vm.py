"""Offline Cortex-M4 file-delivery fixture. No vendor firmware or mower I/O."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'tools/firmware-analysis-deps'))
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE,UC_HOOK_MEM_WRITE,UC_PROT_READ,UC_PROT_EXEC
from unicorn import arm_const as arm

RAM,CONTEXT,CONFIG,SOURCE,DEVICE,KEY,OUTPUT,REPLY,STATUS,STACK = (
    0x20000000,0x20001000,0x20000100,0x20000120,0x20000200,0x20000220,
    0x20020000,0x20029000,0x20029400,0x2003F000)
RETURN,SELECT,READ,CLOSE=(0x081FF000+i*4 for i in range(4))


class DeliveryVM:
    def __init__(self,build,files):
        build=Path(build);self.manifest=json.loads((build/'manifest.json').read_text())
        self.text=(build/'delivery.bin').read_bytes();assert sha256(self.text).hexdigest()==self.manifest['sha256']
        assert self.manifest['encryption_added'] is False
        self.symbols=self.manifest['symbols'];self.files=dict(files)
        self.ram=bytearray(0x40000);self.context_size=34000;self.cpu=None;self.done=False
        self.closes=0;self.reads=0;self.read_fail=False;self.stack_low=STACK;self.calls=0

    def seed(self,address,data):
        assert RAM<=address and address+len(data)<=RAM+len(self.ram)
        self.ram[address-RAM:address-RAM+len(data)]=data

    def read(self,address,size):return bytes(self.ram[address-RAM:address-RAM+size])

    def write(self,cpu,access,address,size,value,user):
        stack=STACK-8192<=address and address+size<=STACK
        if stack:self.stack_low=min(self.stack_low,address)
        assert (stack or CONTEXT<=address and address+size<=CONTEXT+self.context_size or
                OUTPUT<=address and address+size<=OUTPUT+32916 or
                STATUS<=address and address+size<=STATUS+32),hex(address)

    def callback(self,cpu,address,size,user):
        r=[cpu.reg_read(reg) for reg in (arm.UC_ARM_REG_R0,arm.UC_ARM_REG_R1,arm.UC_ARM_REG_R2,arm.UC_ARM_REG_R3)]
        if address==RETURN:self.done=True;cpu.emu_stop();return
        if address==SELECT:
            _,after,number,length=r
            candidates=sorted(n for n in self.files if after==0xFFFFFFFF or n>after)
            if candidates:
                chosen=candidates[0];cpu.mem_write(number,struct.pack('<I',chosen))
                cpu.mem_write(length,struct.pack('<I',len(self.files[chosen])));result=1
            else:result=0
        elif address==READ:
            _,number,offset,out=r
            capacity,copied=struct.unpack('<II',bytes(cpu.mem_read(cpu.reg_read(arm.UC_ARM_REG_SP),8)))
            assert 0<capacity<=512 and CONTEXT<=out and out+capacity<=CONTEXT+self.context_size
            assert STACK-8192<=copied<STACK
            data=b'' if self.read_fail else self.files[number][offset:offset+capacity]
            if data:cpu.mem_write(out,data)
            cpu.mem_write(copied,struct.pack('<I',len(data)));self.reads+=1;result=int(bool(data))
        elif address==CLOSE:self.closes+=1;result=0
        else:raise AssertionError(hex(address))
        cpu.reg_write(arm.UC_ARM_REG_R0,result)
        cpu.reg_write(arm.UC_ARM_REG_PC,cpu.reg_read(arm.UC_ARM_REG_LR))

    def call(self,name,*args):
        cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS);cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
        flash=self.manifest['flash'];start=flash&~4095
        cpu.mem_map(start,(flash-start+len(self.text)+4095)&~4095,UC_PROT_READ|UC_PROT_EXEC);cpu.mem_write(flash,self.text)
        cpu.mem_map(RETURN,4096,UC_PROT_READ|UC_PROT_EXEC);cpu.mem_map(RAM,len(self.ram));cpu.mem_write(RAM,bytes(self.ram))
        cpu.hook_add(UC_HOOK_CODE,self.callback,begin=RETURN,end=CLOSE);cpu.hook_add(UC_HOOK_MEM_WRITE,self.write)
        for reg,value in zip((arm.UC_ARM_REG_R0,arm.UC_ARM_REG_R1,arm.UC_ARM_REG_R2,arm.UC_ARM_REG_R3),(*args,0,0,0,0)):
            cpu.reg_write(reg,value)
        cpu.reg_write(arm.UC_ARM_REG_SP,STACK);cpu.reg_write(arm.UC_ARM_REG_LR,RETURN|1)
        self.done=False;self.cpu=cpu
        cpu.emu_start(self.symbols[name]|1,RETURN+20,count=20000000,timeout=5000000)
        assert self.done,(name,hex(cpu.reg_read(arm.UC_ARM_REG_PC)))
        assert cpu.reg_read(arm.UC_ARM_REG_SP)==STACK
        self.ram[:]=cpu.mem_read(RAM,len(self.ram));self.calls+=1
        return cpu.reg_read(arm.UC_ARM_REG_R0)

    def initialize(self,device,key,serial):
        self.context_size=self.call('rmld_context_bytes');assert self.context_size<34000
        self.seed(DEVICE,device);self.seed(KEY,key);self.seed(CONFIG,struct.pack('<3I',DEVICE,KEY,serial))
        self.seed(SOURCE,struct.pack('<4I',SELECT|1,READ|1,CLOSE|1,0))
        assert self.call('rmld_init',CONTEXT,CONFIG,SOURCE)==1

    def status(self):
        self.call('rmld_status',CONTEXT,STATUS);return struct.unpack('<8I',self.read(STATUS,32))

    def packet(self):
        for _ in range(70):
            phase=self.call('rmld_poll',CONTEXT)
            if phase in (3,4,5):break
        assert phase==3,self.status()
        size=self.status()[6];parts=[]
        for offset in range(0,size,173):
            count=self.call('rmld_copy',CONTEXT,offset,OUTPUT,173)
            assert count==min(173,size-offset);parts.append(self.read(OUTPUT,count))
        return b''.join(parts)

    def acknowledge(self,ack):
        self.seed(REPLY,ack);return self.call('rmld_acknowledge',CONTEXT,REPLY,len(ack))
