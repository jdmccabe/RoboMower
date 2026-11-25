"""Offline prototype of bounded internal-flash fingerprints; no mower access."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from prepare_owner_installer import Ks,KS_ARCH_ARM,KS_MODE_THUMB,KS_MODE_LITTLE_ENDIAN
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB,CS_MODE_MCLASS

ROOT=Path(__file__).resolve().parent
BASELINE=ROOT/'private/owner-updater-20261024/auth-artifacts/candidate-full.bin'
BASE_SHA='e596b2418cf3bd6f458d2107cbbbcae581d1b81496c8f17a1fcba136d85c7d29'
PREFIX=b'cxu-fw-sha256-'
BLOCK=0x4000
HOOK=0x081A5ADC
HELPER=0x081AF600

# Called only after the native adapter validates the filename and performs its
# unchanged file-access check. The existing serialized SHA wrapper supplies its
# normal busy check and cleanup, including the native CRC hardware self-test.
# The original receives untouched registers/stack for every ordinary filename.
CODE=r'''
    push.w {r0-r7, lr}
    sub sp, #4
    mov r4, r3
    cmp r4, #0
    beq.w original
    ldr r5, =@PREFIX@
    movs r6, #14
prefix_loop:
    ldrb r0, [r4], #1
    ldrb r1, [r5], #1
    cmp r0, r1
    bne.w original
    subs r6, r6, #1
    bne prefix_loop
    ldr r0, [sp, #4]
    cmp r0, #1
    bne.w reject
    ldr r0, [sp, #8]
    cmp r0, #1
    bne.w reject
    ldr r0, [sp, #12]
    cmp r0, #0
    bne.w reject
    movs r6, #0
    movs r7, #6
hex_loop:
    ldrb r0, [r4], #1
    subs r0, r0, #48
    cmp r0, #9
    bls hex_digit
    subs r0, r0, #49
    cmp r0, #5
    bhi.w reject
    adds r0, r0, #10
hex_digit:
    lsls r6, r6, #4
    orrs r6, r0
    subs r7, r7, #1
    bne hex_loop
    ldrb r0, [r4]
    cmp r0, #0
    bne.w reject
    ldr r0, =0x200000
    cmp r6, r0
    bhs.w reject
    ldr r0, =0x3fff
    tst r6, r0
    bne.w reject
    add.w r7, sp, #40
    ldr r0, [r7, #4]
    cmp r0, #32
    blo.w reject
    ldr r4, [r7, #8]
    ldr r5, [r7, #12]
    cmp r4, #0
    beq.w reject
    cmp r5, #0
    beq.w reject
    bl 0x08037740
    cmp r0, #0
    beq.w reject
    mov.w r0, #0x4000
    ldr r1, =0x08000000
    add r1, r6
    bl 0x0803778a
    mov r6, r0
    movs r0, #32
    str r0, [r5]
    mov r0, r5
    mov r1, r4
    bl 0x080377cc
    ands r0, r6
    cmp r0, #0
    beq.w hash_failure
    b done
hash_failure:
    movs r0, #0
    str r0, [r5]
reject:
    movs r0, #0
done:
    add sp, #4
    add sp, #16
    pop {r4-r7, pc}
original:
    add sp, #4
    pop.w {r0-r7, lr}
    b.w 0x0805950c
'''

def build(baseline):
    if len(baseline)!=0x200000 or hashlib.sha256(baseline).hexdigest()!=BASE_SHA:
        raise ValueError('Exact verified e596 baseline required')
    assembler=Ks(KS_ARCH_ARM,KS_MODE_THUMB|KS_MODE_LITTLE_ENDIAN)
    original=bytes(assembler.asm('bl 0x0805950c',addr=HOOK)[0])
    if baseline[HOOK-0x08000000:HOOK-0x08000000+4]!=original:
        raise ValueError('Native checksum call site differs')
    prefix_address=HELPER+0x200
    source=CODE.replace('@PREFIX@',hex(prefix_address))
    encoded=bytes(assembler.asm(source,addr=HELPER)[0])
    if len(encoded)>0x200:raise ValueError('Helper exceeds its reserved code area')
    annex=encoded+b'\xff'*(0x200-len(encoded))+PREFIX
    start=HELPER-0x08000000;end=start+len(annex)
    if baseline[start:end]!=b'\xff'*len(annex):raise ValueError('Reserved annex is occupied')
    branch=bytes(assembler.asm('bl '+hex(HELPER),addr=HOOK)[0])
    decoded=list(Cs(CS_ARCH_ARM,CS_MODE_THUMB|CS_MODE_MCLASS).disasm(branch,HOOK))
    if len(branch)!=4 or len(decoded)!=1 or decoded[0].mnemonic!='bl' or int(decoded[0].op_str.lstrip('#'),16)!=HELPER:
        raise ValueError('Independent hook decoding differs')
    image=bytearray(baseline);image[HOOK-0x08000000:HOOK-0x08000000+4]=branch
    image[start:end]=annex
    footer=0x1fff00
    struct.pack_into('<3I',image,footer,1,end-0x20000,sum(image[0x20000:end])&0xffffffff)
    struct.pack_into('<I',image,footer+12,sum(image[footer:footer+12]))
    allowed={*range(HOOK-0x08000000,HOOK-0x08000000+4),*range(start,end),*range(footer+4,footer+16)}
    changed={i for i,(a,b) in enumerate(zip(baseline,image)) if a!=b}
    if not changed<=allowed:raise ValueError('Changed bytes outside read-only extension/footer')
    return bytes(image),dict(status='OFFLINE_READ_ONLY_FINGERPRINT_CANDIDATE_NOT_INSTALLED',
        baseline_sha256=BASE_SHA,candidate_sha256=hashlib.sha256(image).hexdigest(),
        hook=hex(HOOK),helper=hex(HELPER),helper_bytes=len(encoded),annex_bytes=len(annex),
        changed_bytes=len(changed),sectors=[21,23],block_bytes=BLOCK,blocks=128,
        native_sha256=[hex(x) for x in (0x08037740,0x0803778A,0x080377CC)],
        scope='5826/1 algorithm1/raw1/volume0 and exact cxu-fw-sha256-<six lowercase hex offset> virtual name. Only aligned16KiB blocks inside fixed2MiB internal flash; all ordinary names retain original handler and native access gate.')

def prepare(output):
    output=output.resolve()
    if not output.is_relative_to((ROOT/'private/wireless-image-verification-20261030').resolve()):
        raise ValueError('Private verification preparation directory required')
    baseline=BASELINE.read_bytes();image,metadata=build(baseline)
    output.mkdir(parents=True,exist_ok=False)
    for phase,data in (('original',baseline),('candidate',image)):
        (output/(phase+'-full.bin')).write_bytes(data)
        for number,offset in ((21,0x1a0000),(23,0x1e0000)):
            (output/(phase+f'-sector-{number:02d}.bin')).write_bytes(data[offset:offset+0x20000])
    metadata['files']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir()}
    metadata['builder_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (output/'manifest.json').write_text(json.dumps(metadata,indent=2))
    return metadata

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(prepare(args.output),indent=2))
