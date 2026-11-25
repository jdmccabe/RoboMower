"""Offline prototype for this owner's fixed sector6/23 diagnostic update.

No key, mower, signing, staging or execution access. Physical programming and
recovery are unqualified. The worker keeps its reload flag until both complete
sector images verify, then requests a normal-app reset. Cold power-loss
recovery must not be inferred from the retained-RAM boot policy.

Register/sector references: ST stm32f469xx.h, STM32F4 HAL FLASH/FLASHEx;
OpenOCD v0.12.0 stm32f2x driver. This is an independent fixed-scope worker,
not a call into vendor drivers whose SRAM globals have been overwritten.
"""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import struct
from prepare_owner_installer import Ks,KS_ARCH_ARM,KS_MODE_THUMB,KS_MODE_LITTLE_ENDIAN
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB,CS_MODE_MCLASS
from owner_update_key import private_path

ROOT=Path(__file__).resolve().parent
BASE_SHA='e596b2418cf3bd6f458d2107cbbbcae581d1b81496c8f17a1fcba136d85c7d29'
BASELINE=ROOT/'private/owner-updater-20261024/auth-artifacts/candidate-full.bin'
RAM,STACK,STATUS,FAULT,RESET,DATA=0x20000000,0x2004F000,0x20000800,0x20000700,0x20000780,0x20001000
SECTOR_BYTES,SIZE=0x20000,0x41000
SECTORS=((6,0x40000),(23,0x1E0000))

def sha(data):return hashlib.sha256(data).hexdigest()

def crc_table():
    table=[]
    for n in range(256):
        c=n<<24
        for _ in range(8):c=((c<<1)^(0x04C11DB7 if c&0x80000000 else 0))&0xFFFFFFFF
        table.append(c)
    return tuple(table)

CRC_TABLE=crc_table()

def crc_word(crc,word):
    for shift in (24,16,8,0):crc=((crc<<8)&0xFFFFFFFF)^CRC_TABLE[((crc>>24)^(word>>shift))&255]
    return crc

def crc_words(data):
    if len(data)%4:raise ValueError('Whole little-endian32-bit words required')
    c=0xFFFFFFFF
    for word, in struct.iter_unpack('<I',data):c=crc_word(c,word)
    return c

def check_footer(data):
    if len(data)!=0x200000:raise ValueError('Exact2MiB image required')
    version,length,body,footer=struct.unpack_from('<4I',data,0x1FFF00)
    if version!=1 or not 0<length<=0x1DFF00 or sum(data[0x20000:0x20000+length])&0xFFFFFFFF!=body or sum(data[0x1FFF00:0x1FFF0C])!=footer:
        raise ValueError('Native application footer/checksums differ')

def diagnostic(baseline):
    if sha(baseline)!=BASE_SHA:raise ValueError('Exact current owner-auth image required')
    check_footer(baseline)
    if baseline[0x40150:0x40159]!=b'Random.c\0':raise ValueError('Reviewed diagnostic string differs')
    data=bytearray(baseline);data[0x40157]=ord('C')
    length=struct.unpack_from('<I',data,0x1FFF04)[0]
    struct.pack_into('<I',data,0x1FFF08,sum(data[0x20000:0x20000+length])&0xFFFFFFFF)
    struct.pack_into('<I',data,0x1FFF0C,sum(data[0x1FFF00:0x1FFF0C]))
    result=bytes(data);check_footer(result)
    allowed={0x40157,*range(0x1FFF08,0x1FFF10)}
    if any(a!=b and n not in allowed for n,(a,b) in enumerate(zip(baseline,result))):raise ValueError('Unexpected diagnostic changes')
    return result

# Half-word parallelism matches the proven OpenOCD loader. Hardware guards and
# full outside-sector CRC run before unlock. Only fixed erase encodings6/27
# and fixed destination addresses exist. No option/protection/mass-erase write.
CODE=r'''
    cpsid i
    ldr r9, =0x40023c00
    ldr r10, =0x20000800
    ldr r11, =0x40003000
    movs r0, #1
    str r0, [r10]
    movs r0, #0
    str r0, [r10, #4]
    str r0, [r10, #8]
    str r0, [r10, #12]
    ldr r0, =0xe0042000
    ldr r0, [r0]
    ldr r1, =0x10006434
    cmp r0, r1
    mov.w r0, #1
    bne fail
    ldr r0, =0x1fff7a22
    ldrh r0, [r0]
    cmp r0, #2048
    mov.w r0, #2
    bne fail
    ldr r0, [r9, #20]
    ldr r1, =0x0fffaaed
    cmp r0, r1
    mov.w r0, #3
    bne fail
    ldr r0, [r9, #24]
    ldr r1, =0x0fff0000
    cmp r0, r1
    mov.w r0, #4
    bne fail
    bl wait_flash
    ldr r8, [r9]
    bic r0, r8, #0x600
    str r0, [r9]
    orr r1, r0, #0x1800
    str r1, [r9]
    str r0, [r9]
    dsb
    isb
    ldr r0, =0x40023830
    ldr r1, [r0]
    orr r1, r1, #0x1000
    str r1, [r0]
    ldr r1, [r0]
    bl crc_reset
    ldr r0, =0x08000000
    ldr r1, =0x40000
    bl crc_feed
    ldr r0, =0x08060000
    ldr r1, =0x180000
    bl crc_feed
    ldr r1, =@OUTSIDE_CRC@
    cmp r0, r1
    mov.w r0, #5
    bne fail
    bl crc_reset
    ldr r0, =0x20001000
    ldr r1, =0x40000
    bl crc_feed
    ldr r1, =@SOURCE_CRC@
    cmp r0, r1
    mov.w r0, #6
    bne fail
    movs r0, #2
    str r0, [r10]
    ldr r0, [r9, #16]
    tst r0, #0x80000000
    beq unlocked
    ldr r0, =0x45670123
    str r0, [r9, #4]
    ldr r0, =0xcdef89ab
    str r0, [r9, #4]
unlocked:
    ldr r0, [r9, #16]
    tst r0, #0x80000000
    mov.w r0, #7
    bne fail
    movs r0, #6
    str r0, [r10, #8]
    ldr r0, =0x08040000
    ldr r1, =0x20001000
    ldr r2, =0x10132
    bl program_sector
    movs r0, #23
    str r0, [r10, #8]
    ldr r0, =0x081e0000
    ldr r1, =0x20021000
    ldr r2, =0x101da
    bl program_sector
    ldr r0, =0x80000000
    str r0, [r9, #16]
    movs r0, #10
    str r0, [r10]
    bic r0, r8, #0x600
    str r0, [r9]
    orr r1, r0, #0x1800
    str r1, [r9]
    str r0, [r9]
    str r8, [r9]
    dsb
    isb
    ldr r0, =0x20000000
    movw r1, #0xb6b6
    strh r1, [r0]
    .word 0xd15ea5e1

program_sector:
    push {r4-r7, lr}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    ldr r3, =0x08040000
    cmp r4, r3
    bne check_last
    ldr r3, =0x10132
    cmp r6, r3
    bne bad_target
    b target_ok
check_last:
    ldr r3, =0x081e0000
    cmp r4, r3
    bne bad_target
    ldr r3, =0x101da
    cmp r6, r3
    beq target_ok
bad_target:
    movs r0, #11
    b fail
target_ok:
    bl matches
    cmp r0, #1
    beq sector_done
    movs r0, #3
    str r0, [r10]
    ldr r0, =0x1f3
    str r0, [r9, #12]
    str r6, [r9, #16]
    dsb
    bl wait_flash
    movs r0, #0
    str r0, [r9, #16]
    movs r0, #4
    str r0, [r10]
    movs r7, #0
halfword_loop:
    str r7, [r10, #12]
    ldrh r3, [r5, r7]
    movw r0, #0xffff
    cmp r3, r0
    beq next_halfword
    movw r0, #0x101
    str r0, [r9, #16]
    strh r3, [r4, r7]
    dsb
    bl wait_flash
next_halfword:
    adds r7, #2
    cmp r7, #0x20000
    blo halfword_loop
    movs r0, #0
    str r0, [r9, #16]
    movs r0, #5
    str r0, [r10]
    mov r0, r4
    mov r1, r5
    bl matches
    cmp r0, #1
    mov.w r0, #10
    bne fail
sector_done:
    pop {r4-r7, pc}

matches:
    ldr r2, =0x20000
compare_loop:
    ldrh r3, [r0], #2
    ldrh r12, [r1], #2
    cmp r3, r12
    bne differs
    subs r2, #2
    bne compare_loop
    movs r0, #1
    bx lr
differs:
    movs r0, #0
    bx lr

wait_flash:
    push {r1-r3, lr}
    ldr r12, =0x10000000
busy_loop:
    bl pet_watchdogs
    ldr r0, [r9, #12]
    tst r0, #0x10000
    beq ready
    subs r12, #1
    bne busy_loop
    movs r0, #9
    b fail
ready:
    ldr r1, =0x1f2
    tst r0, r1
    mov.w r0, #8
    bne fail
    pop {r1-r3, pc}

crc_reset:
    ldr r0, =0x40023008
    movs r1, #1
    str r1, [r0]
    bx lr
crc_feed:
    push {r4, lr}
    ldr r4, =0x40023000
crc_loop:
    ldr r2, [r0], #4
    str r2, [r4]
    subs r1, #4
    beq crc_done
    tst r1, #0xff
    bne crc_loop
    bl pet_watchdogs
    b crc_loop
crc_done:
    ldr r0, [r4]
    pop {r4, pc}

pet_watchdogs:
    push {r0-r3, lr}
    movw r0, #0xaaaa
    str r0, [r11]
    ldr r0, =0x40002c00
    ldr r1, [r0]
    tst r1, #0x80
    beq pet_done
    and r2, r1, #0x7f
    cmp r2, #0x40
    bls pet_done
    ldr r3, [r0, #4]
    and r3, r3, #0x7f
    cmp r2, r3
    bhs pet_done
    movs r1, #0xff
    str r1, [r0]
pet_done:
    pop {r0-r3, pc}

fail:
    orr r0, r0, #0x80000000
    str r0, [r10]
    ldr r0, [r9, #12]
    str r0, [r10, #4]
    .word 0xd15ea5e2
    .align 2
    .ltorg
'''

FAULT_CODE=r'''
fault_loop:
    movw r0, #0xaaaa
    str r0, [r11]
    ldr r0, =0x40002c00
    ldr r1, [r0]
    tst r1, #0x80
    beq fault_loop
    and r2, r1, #0x7f
    cmp r2, #0x40
    bls fault_loop
    ldr r3, [r0, #4]
    and r3, r3, #0x7f
    cmp r2, r3
    bhs fault_loop
    movs r1, #0xff
    str r1, [r0]
    b fault_loop
    .align 2
    .ltorg
'''
RESET_CODE=r'''
    ldr r0, =0xe000ed0c
    ldr r1, =0x05fa0004
    ldr r2, [r0]
    and r2, r2, #0x700
    orr r1, r1, r2
    dsb
    str r1, [r0]
    dsb
reset_wait:
    b reset_wait
    .align 2
    .ltorg
'''

def build(baseline,target):
    candidate=diagnostic(baseline)
    if target not in (baseline,candidate):raise ValueError('Only fixed diagnostic/restore images allowed')
    check_footer(target)
    body=b''.join(target[o:o+SECTOR_BYTES] for _,o in SECTORS)
    outside=baseline[:0x40000]+baseline[0x60000:0x1E0000]
    source_crc,outside_crc=crc_words(body),crc_words(outside)
    source=CODE.replace('@OUTSIDE_CRC@',hex(outside_crc)).replace('@SOURCE_CRC@',hex(source_crc))
    assembler=Ks(KS_ARCH_ARM,KS_MODE_THUMB|KS_MODE_LITTLE_ENDIAN)
    code,_=assembler.asm(source,addr=RAM+8)
    if code is None or len(code)>FAULT-RAM-8:raise ValueError('Worker exceeds its fixed code region')
    # Explicit external-branch relocations: Keystone's relaxation shifted
    # numeric absolute B.W targets in the initial prototype. Assemble internal
    # labels first, then resolve the two unique four-byte slots at their final
    # addresses using single-instruction assembly and independent decoding.
    code=bytearray(code);fixups=[]
    decoded=Cs(CS_ARCH_ARM,CS_MODE_THUMB|CS_MODE_MCLASS)
    for tag,target_address in ((0xD15EA5E1,RESET),(0xD15EA5E2,FAULT)):
        marker=struct.pack('<I',tag)
        if code.count(marker)!=1:raise ValueError('Unique external-branch relocation missing')
        offset=code.index(marker);address=RAM+8+offset
        branch,_=assembler.asm('b.w '+hex(target_address),addr=address)
        instructions=list(decoded.disasm(bytes(branch),address))
        if len(branch)!=4 or len(instructions)!=1 or instructions[0].mnemonic!='b.w' or int(instructions[0].op_str.lstrip('#'),0)!=target_address:
            raise ValueError('External branch encoding failed independent verification')
        code[offset:offset+4]=bytes(branch);fixups.append({'address':hex(address),'target':hex(target_address),'bytes':bytes(branch).hex()})
    payload=bytearray(b'\xff'*SIZE);struct.pack_into('<2I',payload,0,STACK,RAM+9)
    payload[8:8+len(code)]=bytes(code)
    for address,asm,limit in ((FAULT,FAULT_CODE,RESET-FAULT),(RESET,RESET_CODE,STATUS-RESET)):
        data,_=assembler.asm(asm,addr=address)
        if data is None or len(data)>limit:raise ValueError('Fixed support block overflow')
        payload[address-RAM:address-RAM+len(data)]=bytes(data)
    payload[STATUS-RAM:STATUS-RAM+16]=bytes(16);payload[DATA-RAM:]=body
    meta={'status':'OFFLINE_UNQUALIFIED_FLASH_WORKER_PROTOTYPE','mode':'restore' if target==baseline else 'diagnostic',
          'bytes':len(payload),'sha256':sha(payload),'code_bytes':len(code),'baseline_sha256':BASE_SHA,
          'target_sha256':sha(target),'outside_crc':outside_crc,'source_crc':source_crc,
          'verified_external_branch_fixups':fixups,
          'sectors':[{'sector':n,'address':hex(0x08000000+o),'bytes':SECTOR_BYTES} for n,o in SECTORS],
          'status_address':STATUS,'fault_park':FAULT,'reset_entry':RESET,
          'limits':'No signature, staging or physical execution. MMIO/error/warm-reset modeling and a separate recovery controller are required. No cold power-loss claim.'}
    return bytes(payload),meta

def prepare(output,mode):
    baseline=BASELINE.read_bytes();target=diagnostic(baseline) if mode=='diagnostic' else baseline
    payload,meta=build(baseline,target);output=private_path(output);output.mkdir(parents=True,exist_ok=False)
    name='cxu-'+secrets.token_hex(8)+'.bin';(output/name).write_bytes(payload)
    (output/'baseline-full.bin').write_bytes(baseline);(output/'target-full.bin').write_bytes(target)
    meta['payload_filename']=name;(output/'manifest.json').write_text(json.dumps(meta,indent=2))
    return meta

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic');a=p.parse_args()
    print(json.dumps(prepare(a.output,a.mode),indent=2))
