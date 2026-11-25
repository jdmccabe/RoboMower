"""Execute the standalone ARM core, not the mower firmware or its peripherals."""
import argparse
from collections import deque
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import random
import struct
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'tools/firmware-analysis-deps'))
sys.path.insert(0,str(ROOT.parents[1]))
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE,UC_HOOK_MEM_WRITE,UC_PROT_READ,UC_PROT_WRITE,UC_PROT_EXEC
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_CPU_ARM_CORTEX_M4
from app.server.onboard_protocol import parse_record,encode_record,SCHEMA
from app.server.onboard_journal import recover_segment,SEGMENT_HEADER,SEGMENT_FOOTER

FLASH=0x081e0000;RETURN=0x081ff000;RAM=0x20000000;STACK=RAM+0xf000
STATE=RAM+0x100;SLOTS=RAM+0x200;OUT=RAM+0x2000;SAMPLE=RAM+0x6000;SESSION=RAM+0x6100
SCAN=RAM+0x6200;HEADER=RAM+0x6300;FOOTER=RAM+0x6400;DEVICE=RAM+0x6500;SCHEMA_PTR=RAM+0x6600


class ArmCore:
    def __init__(self,build):
        self.symbols=json.loads((build/'symbols.json').read_text())
        self.text=(build/'core-flash.bin').read_bytes();self.cpu=None
        self.allowed=[];self.returned=False;self.calls=0;self.stack_low=STACK;self.trace=deque(maxlen=12)
        self.fresh_cpu()

    def fresh_cpu(self):
        # Each function test starts in a fresh emulator, retaining only test RAM.
        # The earlier reused-CPU campaign failed and remains separate evidence.
        ram=bytes(self.cpu.mem_read(RAM,0x10000)) if self.cpu is not None else bytes(0x10000)
        self.cpu=c=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        c.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        text=self.text
        c.mem_map(FLASH,(len(text)+4095)//4096*4096,UC_PROT_READ|UC_PROT_EXEC);c.mem_write(FLASH,text)
        c.mem_map(RETURN,4096,UC_PROT_READ|UC_PROT_EXEC)
        c.mem_map(RAM,0x10000,UC_PROT_READ|UC_PROT_WRITE)
        c.mem_write(RAM,ram)
        c.hook_add(UC_HOOK_CODE,self.code,begin=RETURN,end=RETURN)
        c.hook_add(UC_HOOK_MEM_WRITE,self.write)

    def mem_read(self,address,size):return self.cpu.mem_read(address,size)
    def mem_write(self,address,data):self.cpu.mem_write(address,data)

    def code(self,c,address,size,data):
        self.trace.append((hex(address),c.reg_read(UC_ARM_REG_R0),c.reg_read(UC_ARM_REG_R7)))
        if address==RETURN:self.returned=True;c.emu_stop()

    def write(self,c,access,address,size,value,data):
        if STACK-4096<=address and address+size<=STACK:
            self.stack_low=min(self.stack_low,address);return
        assert any(start<=address and address+size<=end for start,end in self.allowed),f'Unexpected ARM store {address:08x}/{size}'

    def call(self,name,*args,writes=(),instructions=250000,timeout_us=500000):
        self.fresh_cpu()
        self.allowed=writes;self.returned=False;self.calls+=1
        c=self.cpu;registers=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
        preserved=(UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11)
        for i,reg in enumerate(preserved):c.reg_write(reg,0xaabb0000+i)
        for reg,value in zip(registers,(*args,0,0,0,0)):c.reg_write(reg,value)
        c.reg_write(UC_ARM_REG_SP,STACK);c.reg_write(UC_ARM_REG_LR,RETURN|1)
        c.emu_start(self.symbols[name]|1,RETURN+2,timeout=timeout_us,count=instructions)
        assert self.returned,'ARM call exceeded its bound: '+name
        assert c.reg_read(UC_ARM_REG_SP)==STACK,'Stack did not balance'
        assert all(c.reg_read(reg)==0xaabb0000+i for i,reg in enumerate(preserved)),'AAPCS register was clobbered'
        return c.reg_read(UC_ARM_REG_R0)


def campaign(build):
    manifest=json.loads((build/'manifest.json').read_text())
    for name,digest in manifest['source_sha256'].items():
        path=ROOT/name if name!='onboard_protocol.py' else ROOT.parents[1]/'app/server/onboard_protocol.py'
        assert hashlib.sha256(path.read_bytes()).hexdigest()==digest,'Stale build: '+name
    arm=ArmCore(build);c=arm
    state_bytes=arm.call('rml_state_bytes');assert state_bytes==72
    assert arm.call('rml_record_bytes')==96
    scan_bytes=arm.call('rml_segment_scan_bytes');assert scan_bytes==120
    c.mem_write(SESSION,bytes(range(17,33)))
    state_range=(STATE,STATE+state_bytes);slot_range=(SLOTS,SLOTS+7*96);out_range=(OUT,OUT+128*96)
    assert arm.call('rml_init',STATE,SLOTS,7,SESSION,writes=(state_range,))==0
    queue=[];sequence=0;clock=0;lost=0;offered=0;rng=random.Random(440)
    for step in range(600):
        choice=rng.randrange(5)
        if choice<3:
            clock+=rng.randrange(500)
            sample=encode_record(monotonic_ms=clock,x_mm=rng.randrange(-100000,100000),roll_tenths=-123,blade_rpm=0)
            c.mem_write(SAMPLE,sample)
            assert arm.call('rml_push',STATE,SAMPLE,writes=(state_range,slot_range))==0
            if len(queue)==7:queue.pop(0);lost+=1
            queue.append(encode_record(**{**parse_record(sample),'sequence':sequence}));sequence+=1
        elif choice==3:
            maximum=rng.randrange(1,9);count=arm.call('rml_copy_batch',STATE,OUT,maximum,writes=(state_range,out_range))
            expected=queue[:maximum]
            assert count==len(expected),f'copy step={step} count={count} expected={len(expected)} trace={list(arm.trace)} state={bytes(c.mem_read(STATE,state_bytes)).hex()}'
            assert bytes(c.mem_read(OUT,count*96))==b''.join(expected)
            if count:offered=max(offered,parse_record(expected[-1])['sequence']+1)
        else:
            end=rng.randrange(offered+1)
            assert arm.call('rml_retire',STATE,SESSION,end,0,writes=(state_range,))==0
            queue=[r for r in queue if parse_record(r)['sequence']>=end]
        state=struct.unpack('<IIIIQQQQ16sB7x',bytes(c.mem_read(STATE,state_bytes)))
        assert (state[3],state[4],state[5],state[6])==(len(queue),sequence,lost,offered)
    c.mem_write(SAMPLE,encode_record(monotonic_ms=0))
    assert arm.call('rml_push',STATE,SAMPLE,writes=(state_range,slot_range))==2
    # Independently decode C host-generated bytes with the Python implementation.
    golden=parse_record((build/'golden-record.bin').read_bytes())
    assert (golden['sequence'],golden['roll_tenths'],golden['wheel_right_mm_s'],golden['blade_rpm'])==(8,-123,-200,0)
    raw=(build/'golden-segment.bin').read_bytes();header=raw[:96]
    device=SEGMENT_HEADER.unpack(header)[4];recovered=recover_segment(raw,device)
    assert recovered.sealed and len(recovered.records)==8
    c.mem_write(HEADER,header);c.mem_write(DEVICE,device);c.mem_write(SCHEMA_PTR,SCHEMA)
    scan_range=(SCAN,SCAN+scan_bytes)
    status=arm.call('rml_segment_begin',SCAN,HEADER,DEVICE,SCHEMA_PTR,writes=(scan_range,))
    assert status==0,f'journal begin status={status} header={header.hex()}'
    for row in recovered.records:
        c.mem_write(SAMPLE,row)
        assert arm.call('rml_segment_feed',SCAN,SAMPLE,writes=(scan_range,))==0
    c.mem_write(FOOTER,raw[-48:])
    assert arm.call('rml_segment_verify_footer',SCAN,FOOTER,writes=(scan_range,))==0
    assert arm.call('rml_segment_feed',SCAN,SAMPLE,writes=(scan_range,))==2
    # A bad CRC cannot advance a recovered prefix.
    assert arm.call('rml_segment_begin',SCAN,HEADER,DEVICE,SCHEMA_PTR,writes=(scan_range,))==0
    bad=bytearray(recovered.records[0]);bad[33]^=1;c.mem_write(SAMPLE,bytes(bad))
    assert arm.call('rml_segment_feed',SCAN,SAMPLE,writes=(scan_range,))==2
    return {'status':'STANDALONE_ARM_CORE_CHECKED_NOT_DEVICE_QUALIFIED','operations':600,'arm_calls':arm.calls,
        'arm_ring_state_bytes':state_bytes,'arm_segment_scan_bytes':scan_bytes,'observed_stack_bytes':STACK-arm.stack_low,
        'ring_slots_used_in_model':7,'cross_language_record_and_segment_match':True,
        'code_sha256':hashlib.sha256((build/'core-flash.bin').read_bytes()).hexdigest(),
        'checker_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'emulator_isolation':'Fresh Cortex-M4 instance per function call; test RAM retained. The earlier reused-instance campaign is failed/unresolved.',
        'limits':'Only the standalone C code runs. No native mower code, scheduler, file system, TLS, sockets, peripherals or physical mower is exercised.'}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--build',type=Path,required=True);args=parser.parse_args()
    build=args.build.resolve();private=(ROOT.parent/'private/onboard-logging-20261103').resolve()
    assert build.is_relative_to(private),'Keep generated evidence in the private onboard workspace'
    output=build/('arm-check-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    try:result=campaign(build)
    except BaseException as error:
        output.write_text(json.dumps({'status':'FAILED','error':str(error)},indent=2)+'\n');raise
    output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({**result,'output':str(output)}))


if __name__=='__main__':main()
