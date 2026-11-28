"""Reuse the qualified read-only trace layout; all socket roles, no controls."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import logging_retry_probe_package as package

template=package.isolated('prepare_logging_network_trace')
template.PRIVATE=template.ROOT/'private/logging-socket-inventory-20261125'
template.SOURCE=template.ROOT/'onboard_logger/native_network_slots.c'
template.__file__=__file__
ROOT,PRIVATE,BASELINE,BASE_SHA=template.ROOT,template.PRIVATE,template.BASELINE,template.BASE_SHA
LOW,HIGH,SHIM,SHIM_END=template.LOW,template.HIGH,template.SHIM,template.SHIM_END
build,artifact=template.build,template.artifact
require=template.require
sys.path.insert(0,str(ROOT/'tools/firmware-analysis-deps'))

def run(args):
    # Scope the longer offline-tool deadline to this new builder. Preserve
    # all archived builders, source seals and hardware-operation deadlines.
    print('OFFLINE_TOOL_START '+Path(args[0]).name,flush=True)
    result=subprocess.run(args,capture_output=True,text=True,timeout=120,cwd=ROOT/'onboard_logger')
    if result.returncode:raise RuntimeError(str(args[0])+' failed: '+result.stdout+result.stderr)
    return result.stdout

template.run=run

def candidate(before,output):
    from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
    decoder=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    # Pin the reported and requested bytes independently. The diagnostic
    # reads these existing fields; it never calls their setters.
    for address,ending in ((0x08087596,'#0xd9]'),(0x0808761a,'#0xda]'),(0x080874fc,'#0xdb]'),
                           (0x080875b4,'#0x9e]')):
        instruction,=decoder.disasm(before[address-0x08000000:address-0x08000000+4],address)
        template.require(instruction.mnemonic in ('ldrb.w','strb.w') and instruction.op_str.endswith(ending),
                         'Socket field ABI changed.')
    return template.candidate(before,output)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--toolchain',type=Path,default=template.TOOLCHAIN)
    a=p.parse_args();record=build(a.output,a.toolchain)
    image=candidate(BASELINE.read_bytes(),a.output)
    (a.output/'target-full.bin').write_bytes(image)
    print(dict(status='SOCKET_INVENTORY_OFFLINE_BUILT_NOT_INSTALLED',bytes=record['bytes'],
        target_sha256=sha256(image).hexdigest(),hardware_contacted=False))
