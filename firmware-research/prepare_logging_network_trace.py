"""Offline retry-trace diagnostic. Existing network logic and security stay exact."""
from hashlib import sha256
import argparse
import json
from pathlib import Path
import struct

import prepare_logging_network_status as base
from onboard_logger.build_checks import run
from record_json import save

ROOT,BASELINE,BASE_SHA,FLASH=base.ROOT,base.BASELINE,base.BASE_SHA,base.FLASH
PRIVATE=ROOT/'private/logging-network-trace-20261124'
SOURCE=ROOT/'onboard_logger/native_network_trace.c'
LOW,HIGH,SHIM,SHIM_END=0x081f2000,0x081f3000,0x081ea700,0x081ea800
require=base.require
TOOLCHAIN=ROOT/'private/native-delivery-20261121/dependencies/arm-gnu-14.3/bin'

def build(output,toolchain=TOOLCHAIN):
    output=Path(output).resolve()
    toolchain=Path(toolchain).resolve()
    gcc,size,nm,objcopy=(toolchain/(name+'.exe') for name in ('arm-none-eabi-gcc','arm-none-eabi-size','arm-none-eabi-nm','arm-none-eabi-objcopy'))
    require(all(p.is_file() for p in (gcc,size,nm,objcopy)),'Existing ARM toolchain required.')
    require(output.is_relative_to(PRIVATE.resolve()),'Fresh private trace build required.')
    output.mkdir(parents=True,exist_ok=False)
    flags=['-mcpu=cortex-m4','-mthumb','-mfloat-abi=soft']
    obj,elf,raw=(output/name for name in ('trace.o','trace.elf','trace.bin'))
    run([gcc,*flags,'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-Wshadow',
         '-Os','-ffreestanding','-fno-builtin','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
         '-fstack-usage','-c',str(SOURCE),'-o',str(obj)])
    run([gcc,*flags,'-nostdlib',f'-Wl,-Ttext={LOW:#x},-e,rmn_retry_trace,--no-undefined',
         '-o',str(elf),str(obj)])
    sections={}
    for line in run([size,'-A',str(elf)]).splitlines():
        words=line.split()
        if len(words)==3 and words[0].startswith('.'):
            sections[words[0]]=dict(bytes=int(words[1]),address=int(words[2]))
    require(all(not sections.get(n,{}).get('bytes') for n in ('.bss','.data','.noinit')),'No writable static storage.')
    run([objcopy,'-O','binary','--only-section=.text','--only-section=.rodata',str(elf),str(raw)])
    symbols={}
    for line in run([nm,'--defined-only',str(elf)]).splitlines():
        words=line.split()
        if len(words)==3 and words[1].lower() in ('t','r'):symbols[words[2]]=int(words[0],16)
    require(0<raw.stat().st_size<=HIGH-LOW and LOW<=symbols['rmn_retry_trace']<LOW+raw.stat().st_size,'Trace annex overflow.')
    record=dict(status='UNINSTALLED_NETWORK_RETRY_TRACE_OFFLINE_BUILD',hardware_contacted=False,encryption_added=False,
        flash=LOW,limit=HIGH,bytes=raw.stat().st_size,sha256=sha256(raw.read_bytes()).hexdigest(),sections=sections,
        symbols=symbols,compiler=run([gcc,'--version']).splitlines()[0],stack_usage=(output/'trace.su').read_text(),source_sha256={
            p.relative_to(ROOT.parent).as_posix():sha256(p.read_bytes()).hexdigest()
            for p in (SOURCE,base.SOURCE,Path(__file__))})
    save(output/'manifest.json',record);return record

def artifact(output):
    output=Path(output);record=json.loads((output/'manifest.json').read_bytes());raw=(output/'trace.bin').read_bytes()
    require(record['status']=='UNINSTALLED_NETWORK_RETRY_TRACE_OFFLINE_BUILD' and record['encryption_added'] is False
        and (record['flash'],record['limit'])==(LOW,HIGH) and record['bytes']==len(raw)
        and record['sha256']==sha256(raw).hexdigest(),'Trace build changed.')
    for name,digest in record['source_sha256'].items():
        require(sha256((ROOT.parent/name).read_bytes()).hexdigest()==digest,'Trace source changed: '+name)
    return raw,record

def candidate(before,output):
    require(len(before)==0x200000 and sha256(before).hexdigest()==BASE_SHA,'Exact installed logging baseline required.')
    raw,record=artifact(output)
    native=base.workers.isolated_builder()
    # Reuse the existing assembler and footer checks, without executing a worker.
    from onboard_logger import inspect_bindings as bindings
    from keystone import Ks,KS_ARCH_ARM,KS_MODE_THUMB,KS_MODE_LITTLE_ENDIAN
    asm=Ks(KS_ARCH_ARM,KS_MODE_THUMB|KS_MODE_LITTLE_ENDIAN)
    encode=lambda text:bytes(asm.asm(text,addr=SHIM)[0])
    owner=json.loads((ROOT/'private/logging-network-owner-20261119/build-v2/symbols.json').read_bytes())
    tick=owner['mlog_network_tick'];counter=0x08080342
    old=encode(f'''stmdb sp!, {{r0-r3,r6,r7,ip,lr}}
        ubfx r0,r6,#8,#8
        cmp r0,#3
        bne original
        mov r0,r7
        bl {tick}
    original:
        ldmia sp!, {{r0-r3,r6,r7,ip,lr}}
        movw ip,#{(counter|1)&65535}
        movt ip,#{counter>>16}
        bx ip''')
    require(before[SHIM-FLASH:SHIM-FLASH+len(old)]==old,'Installed maintenance shim differs.')
    entry=record['symbols']['rmn_retry_trace']
    new=encode(f'''stmdb sp!, {{r0-r3,r6,r7,ip,lr}}
        ubfx r0,r6,#8,#8
        cmp r0,#3
        bne original
        mov r0,r7
        movs r1,#0
        bl {entry}
        mov r0,r7
        bl {tick}
        mov r0,r7
        movs r1,#1
        bl {entry}
    original:
        ldmia sp!, {{r0-r3,r6,r7,ip,lr}}
        movw ip,#{(counter|1)&65535}
        movt ip,#{counter>>16}
        bx ip''')
    require(len(new)<=SHIM_END-SHIM and before[SHIM-FLASH+len(old):SHIM-FLASH+len(new)]==b'\xff'*(len(new)-len(old)),
        'Trace shim would overwrite occupied bytes.')
    require(before[LOW-FLASH:LOW-FLASH+len(raw)]==b'\xff'*len(raw),'Trace annex occupied.')
    result=bytearray(before);result[SHIM-FLASH:SHIM-FLASH+len(new)]=new;result[LOW-FLASH:LOW-FLASH+len(raw)]=raw
    length=max(struct.unpack_from('<I',result,0x1fff04)[0],LOW-FLASH+len(raw)-0x20000)
    require(0x20000+length<=0x1fff00,'Trace must end before native footer.')
    struct.pack_into('<I',result,0x1fff04,length)
    struct.pack_into('<I',result,0x1fff08,sum(result[0x20000:0x20000+length])&0xffffffff)
    struct.pack_into('<I',result,0x1fff0c,sum(result[0x1fff00:0x1fff0c]))
    native.check_footer(result)
    allowed=set(range(SHIM-FLASH,SHIM-FLASH+len(new)))|set(range(LOW-FLASH,LOW-FLASH+len(raw)))|set(range(0x1fff04,0x1fff10))
    require(all(n in allowed for n,(a,b) in enumerate(zip(before,result)) if a!=b),'Trace delta escaped shim/annex/footer.')
    return bytes(result)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--toolchain',type=Path,default=TOOLCHAIN);a=p.parse_args()
    record=build(a.output,a.toolchain);image=candidate(BASELINE.read_bytes(),a.output);(a.output/'target-full.bin').write_bytes(image)
    print(json.dumps(dict(status=record['status'],bytes=record['bytes'],target_sha256=sha256(image).hexdigest(),hardware_contacted=False)))
