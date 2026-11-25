"""Offline build of native-file delivery; no cipher or TLS library is linked.

The fixed context holds one unchanged gzip file and its authentication receipt.
This tool never reads credentials, signs, patches an image or contacts a mower.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parent
FLASH,LIMIT=0x081F0800,0x081FE000
SOURCES=('native_delivery.c','native_file.c','native_memory.c','sha256.c','logger.c','native_delivery_bridge.c')
HEADERS=('native_delivery.h','native_file.h','upload.h','logger.h')
EXPORTS=('rmld_context_bytes','rmld_init','rmld_poll','rmld_copy','rmld_acknowledge','rmld_retry','rmld_status','rmln_prepare','rmln_acknowledged','rmld_rpc_get','rmld_rpc_ack')


def run(args):
    result=subprocess.run([str(x) for x in args],cwd=ROOT,capture_output=True,text=True,timeout=30)
    if result.returncode:raise RuntimeError(result.stdout+result.stderr)
    return result.stdout


def build(output,toolchain):
    output,toolchain=output.resolve(),toolchain.resolve()
    if not output.is_relative_to((ROOT.parent/'private').resolve()):raise ValueError('Keep uninstalled artifacts private.')
    output.mkdir(parents=True,exist_ok=False)
    gcc,nm,size,objcopy=(toolchain/(name+'.exe') for name in ('arm-none-eabi-gcc','arm-none-eabi-nm','arm-none-eabi-size','arm-none-eabi-objcopy'))
    target=['-mcpu=cortex-m4','-mthumb','-mfloat-abi=soft']
    flags=['-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-Wshadow','-Os','-ffreestanding','-fno-builtin',
           '-fno-tree-loop-distribute-patterns','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
           '-ffunction-sections','-fdata-sections','-fstack-usage','-DRML_SHA256_INPUT_LIMIT=32916']
    objects=[]
    for source in SOURCES:
        obj=output/(Path(source).stem+'.o')
        run([gcc,*target,*flags,'-c',ROOT/source,'-o',obj]);objects.append(obj)
    elf=output/'delivery.elf'
    run([gcc,*target,'-nostdlib',f'-Wl,-Ttext={FLASH:#x},--gc-sections,--no-undefined',
         *[f'-Wl,--undefined={name}' for name in EXPORTS],'-o',elf,*objects,'-lgcc'])
    sections={parts[0]:dict(bytes=int(parts[1]),address=int(parts[2])) for line in run([size,'-A',elf]).splitlines()
              if len(parts:=line.split())==3 and parts[0].startswith('.')}
    if any(sections.get(name,{}).get('bytes',0) for name in ('.bss','.data','.noinit')):
        raise RuntimeError('No writable static memory is permitted.')
    raw=output/'delivery.bin'
    run([objcopy,'-O','binary','--only-section=.text','--only-section=.rodata',elf,raw])
    if not 0<raw.stat().st_size<=LIMIT-FLASH:raise RuntimeError('Delivery exceeds its uninstalled annex.')
    symbols={parts[2]:int(parts[0],16) for line in run([nm,'--defined-only',elf]).splitlines() if len(parts:=line.split())==3}
    if any(name not in symbols for name in EXPORTS):raise RuntimeError('Missing native entry.')
    result=dict(status='UNINSTALLED_NATIVE_FILE_DELIVERY_BUILD',hardware_contacted=False,encryption_added=False,
                flash=FLASH,limit=LIMIT,sections=sections,symbols=symbols,bytes=raw.stat().st_size,
                sha256=sha256(raw.read_bytes()).hexdigest(),compiler=run([gcc,'--version']).splitlines()[0],
                source_sha256={name:sha256((ROOT/name).read_bytes()).hexdigest() for name in (*SOURCES,*HEADERS,Path(__file__).name)},
                limits='Offline compile only. Native source/RPC adapters, resource ownership, installation and field behavior remain unqualified.')
    (output/'manifest.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--toolchain',type=Path,required=True)
    args=parser.parse_args();result=build(args.output,args.toolchain)
    print(json.dumps({key:result[key] for key in ('status','bytes','sha256','encryption_added')}))
