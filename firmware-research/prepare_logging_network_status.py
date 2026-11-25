"""Build a fixed read-only connection-status extension; offline only.

The installed logging code, owner key, telemetry profile and network helper
remain byte exact. No encryption, signing, radio or installation entrypoint.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct

from onboard_logger.build_checks import run
import prepare_collector_read_workers as workers
from record_json import save

ROOT=Path(__file__).resolve().parent
BASELINE=ROOT/'private/native-delivery-20261121/pair-03/diagnostic/target-full.bin'
BASE_SHA='1ba82722d7534a691c034c39b50e4f2cc3e44383ccc849b3702bedff79de088c'
FLASH,LOW,HIGH=0x08000000,0x081f2000,0x081f3000
OLD_GET=0x081f15ed
SOURCE=ROOT/'onboard_logger/native_network_status.c'
PRIVATE=ROOT/'private/logging-network-status-20261122'


def require(value,message):
    if not value:raise ValueError(message)


def build(output):
    output=Path(output).resolve()
    require(output.is_relative_to(PRIVATE.resolve()),'A new private status build is required.')
    output.mkdir(parents=True,exist_ok=False)
    flags=['-mcpu=cortex-m4','-mthumb','-mfloat-abi=soft']
    obj,elf,raw=(output/name for name in ('status.o','status.elf','status.bin'))
    run(['arm-none-eabi-gcc',*flags,'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-Wshadow',
         '-Os','-ffreestanding','-fno-builtin','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
         '-fstack-usage','-c',str(SOURCE),'-o',str(obj)])
    run(['arm-none-eabi-gcc',*flags,'-nostdlib',f'-Wl,-Ttext={LOW:#x},-e,rmn_status_get,--no-undefined',
         '-o',str(elf),str(obj)])
    sections={}
    for line in run(['arm-none-eabi-size','-A',str(elf)]).splitlines():
        fields=line.split()
        if len(fields)==3 and fields[0].startswith('.'):
            sections[fields[0]]=dict(bytes=int(fields[1]),address=int(fields[2]))
    require(all(not sections.get(n,{}).get('bytes') for n in ('.bss','.data','.noinit')),
            'The status extension must have no writable static storage.')
    run(['arm-none-eabi-objcopy','-O','binary','--only-section=.text','--only-section=.rodata',str(elf),str(raw)])
    symbols={}
    for line in run(['arm-none-eabi-nm','--defined-only',str(elf)]).splitlines():
        fields=line.split()
        if len(fields)==3 and fields[1].lower() in ('t','r'):symbols[fields[2]]=int(fields[0],16)
    require(0<len(raw.read_bytes())<=HIGH-LOW and LOW<=symbols['rmn_status_get']<LOW+len(raw.read_bytes()),
            'Fixed status annex bounds exceeded.')
    record=dict(status='READ_ONLY_OWNER_NETWORK_STATUS_OFFLINE_BUILD',hardware_contacted=False,
        encryption_added=False,flash=LOW,limit=HIGH,bytes=raw.stat().st_size,sha256=sha256(raw.read_bytes()).hexdigest(),
        sections=sections,symbols=symbols,stack_usage=(output/'status.su').read_text(),
        source_sha256={str(p.relative_to(ROOT.parent)).replace('\\','/'):sha256(p.read_bytes()).hexdigest()
                       for p in (SOURCE,Path(__file__),ROOT/'onboard_logger/build_checks.py')})
    save(output/'manifest.json',record)
    return record


def artifact(build):
    build=Path(build);record=json.loads((build/'manifest.json').read_bytes());raw=(build/'status.bin').read_bytes()
    require(record['status']=='READ_ONLY_OWNER_NETWORK_STATUS_OFFLINE_BUILD' and record['encryption_added'] is False
            and record['flash']==LOW and record['limit']==HIGH and record['bytes']==len(raw)
            and record['sha256']==sha256(raw).hexdigest(),'Status artifact differs.')
    for name,digest in record['source_sha256'].items():
        require(sha256((ROOT.parent/name).read_bytes()).hexdigest()==digest,'Status source changed: '+name)
    return raw,record


def candidate(before,build):
    require(len(before)==0x200000 and sha256(before).hexdigest()==BASE_SHA,'Exact installed logging image required.')
    raw,record=artifact(build);check=workers.isolated_builder().check_footer;check(before)
    require(before[0x24eb0:0x24eb4]==struct.pack('<HH',4826,4)
            and struct.unpack_from('<I',before,0x24eb4)[0]==OLD_GET,'Installed public read dispatch differs.')
    offset=LOW-FLASH
    require(before[offset:offset+len(raw)]==b'\xff'*len(raw),'Status annex is occupied.')
    image=bytearray(before);image[offset:offset+len(raw)]=raw
    struct.pack_into('<I',image,0x24eb4,record['symbols']['rmn_status_get']|1)
    length=max(struct.unpack_from('<I',before,0x1fff04)[0],((offset+len(raw)+3)&~3)-0x20000)
    require(length<=0x1dff00,'Status code overlaps the native footer.')
    struct.pack_into('<I',image,0x1fff04,length)
    struct.pack_into('<I',image,0x1fff08,sum(image[0x20000:0x20000+length])&0xffffffff)
    struct.pack_into('<I',image,0x1fff0c,sum(image[0x1fff00:0x1fff0c]))
    allowed=set(range(offset,offset+len(raw)))|set(range(0x24eb4,0x24eb8))|set(range(0x1fff04,0x1fff10))
    require(all(n in allowed for n,(a,b) in enumerate(zip(before,image)) if a!=b),'Status delta escaped its scope.')
    check(image);return bytes(image)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();record=build(args.output)
    image=candidate(BASELINE.read_bytes(),args.output);(args.output/'target-full.bin').write_bytes(image)
    print(json.dumps(dict(status=record['status'],bytes=record['bytes'],target_sha256=sha256(image).hexdigest(),
                          hardware_contacted=False,encryption_added=False)))
