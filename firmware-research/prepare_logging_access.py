"""Read-only logging/backend inspection over the unchanged C1 access policy.

No hardware, signing, upload or installation. This does not start a collector
or change backend ownership. It supplies the missing observations needed to
choose sustained collection and a separate autonomous data connection.
"""
import hashlib
import json
from pathlib import Path
import struct

import prepare_native_autofota_guard as c1
import prepare_collector_diagnostics as native
import prepare_collector_settings_snapshot as settings

FLASH, HOOK = native.FLASH, native.HOOK
ENTRY, TABLE, LIMIT = 0x081E8000, 0x081E8800, 0x081E8A00
C1_SHA = 'c1a76b6e7f8c55b7542b2eb9c99e6808c2b27d9ccf7ae1db09c223c88fbd94bc'
# Existing read handlers, exact argument widths and bounded indices only.
READS = {op: ('empty', name) for op, name in native.GLOBAL_GETTERS.items()}
READS.update({op: ('channel', name) for op, name in native.CHANNEL_GETTERS.items()})
READS.update({
    (4804, 2): ('settings', 'Settings.Get'),
    (4512, 9): ('empty', 'Scheduler.GetHeapStats'),
    (5776, 0): ('empty', 'MemoryInfo.GetHeapEwarmStats'),
    (5090, 2): ('backend', 'Backend.GetState'),
    (5090, 4): ('backend', 'Backend.GetHost'),
    (5090, 17): ('backend', 'Backend.GetLinkId'),
    (5090, 19): ('backend', 'Backend.GetAutoConnect'),
    (5090, 22): ('backend', 'Backend.AvailableSockets'),
    (5092, 0): ('empty', 'Network.GetReady'),
    (5092, 3): ('socket', 'Network.GetState'),
    (5092, 4): ('socket', 'Network.GetLocation'),
    (5092, 8): ('socket', 'Network.GetTlsEnabled'),
})


def sha(raw): return hashlib.sha256(raw).hexdigest()


def audit_model():
    model=json.loads(native.MODEL.read_bytes())['body']
    if sha(native.MODEL.read_bytes())!=native.MODEL_SHA:raise ValueError('Exact Main metadata required')
    found={}
    for method in model['methods']:
        p={x['key']:int(x['value']) for x in method['protocol']}
        op=p['msgType'],p['subCmd']
        if op not in READS:continue
        shape,name=READS[op]
        if method['family']+'.'+method['command']!=name:raise ValueError('Logging read identity differs: '+name)
        if method['loginLevels']!=['IAUTHENTICATION_LEVEL_ADVANCED']:raise ValueError('Original read authority differs: '+name)
        expected={'empty':[], 'channel':[{'name':'channel','type':'tIGenericDataCollector_ChannelIndex'}],
                  'backend':[{'name':'backend','type':'tIBackend_Backend'}],
                  'socket':[{'name':'socket','type':'tINetwork_Socket'}],
                  'settings':[{'name':'moduleId','type':'tFileId'},{'name':'offset','type':'uint32'},{'name':'size','type':'uint32'}]}[shape]
        if method['inParams']!=expected:raise ValueError('Exact read arguments differ: '+name)
        found[op]=method
    if set(found)!=set(READS):raise ValueError('Incomplete logging-read declarations')
    return found


def source():
    lines=[f'''push.w {{r0-r7, lr}}
    sub sp, #4
    bl {c1.HELPER}
    str r0, [sp]
    cmp r0, #5
    bne.w done
    ldr r4, [sp, #4]
    ldr r0, [r4]
    bl {native.GET_LOGIN}
    cmp r0, #2
    bne.w done
    ldrh r5, [r4, #4]
    ldrh r6, [r4, #6]
    ldrh r7, [r4, #10]
    ldr r2, [r4, #12]
''']
    for n,(op,(shape,_)) in enumerate(sorted(READS.items())):
        lines.append(f'''movw r0, #{op[0]}
    cmp r5, r0
    bne next_{n}
    movw r0, #{op[1]}
    cmp r6, r0
    beq.w shape_{shape}
next_{n}:
''')
    lines.append(f'''b.w done
shape_empty:
    cmp r7, #0
    beq.w allow
    b.w done
shape_channel:
    cmp r7, #4
    bne.w done
    cmp r2, #0
    beq.w done
    ldr r0, [r2]
    cmp r0, #8
    beq.w allow
    b.w done
shape_backend:
    cmp r7, #1
    bne.w done
    cmp r2, #0
    beq.w done
    ldrb r0, [r2]
    cmp r0, #4
    bls.w allow
    b.w done
shape_socket:
    cmp r7, #4
    bne.w done
    cmp r2, #0
    beq.w done
    ldr r0, [r2]
    cmp r0, #7
    bls.w allow
    b.w done
shape_settings:
    cmp r7, #12
    bne.w done
    cmp r2, #0
    beq.w done
    movw r3, #{TABLE & 0xffff}
    movt r3, #{TABLE >> 16}
    movs r4, #{len(settings.READ_ARGUMENTS)}
compare_next:
    ldr r0, [r3], #4
    ldr r1, [r2]
    cmp r0, r1
    bne skip_8
    ldr r0, [r3], #4
    ldr r1, [r2, #4]
    cmp r0, r1
    bne skip_4
    ldr r0, [r3], #4
    ldr r1, [r2, #8]
    cmp r0, r1
    beq allow
    b compare_advance
skip_8:
    adds r3, #4
skip_4:
    adds r3, #4
compare_advance:
    subs r4, #1
    bne compare_next
    b done
allow:
    movs r0, #0
    str r0, [sp]
done:
    ldr r0, [sp]
    add sp, #8
    pop.w {{r1-r7, lr}}
    bx lr
''')
    return '\n'.join(lines)


def build(image):
    if sha(image)!=C1_SHA:raise ValueError('Exact accepted C1 image required')
    audit_model();native.check_footer(image)
    asm=native.Ks(native.KS_ARCH_ARM,native.KS_MODE_THUMB|native.KS_MODE_LITTLE_ENDIAN)
    encode=lambda code,address:bytes(asm.asm(code,addr=address)[0])
    helper=encode(source(),ENTRY);table=b''.join(sorted(settings.READ_ARGUMENTS))
    if ENTRY+len(helper)>TABLE or TABLE+len(table)>LIMIT:raise ValueError('Logging read annex exceeds fixed slots')
    if image[ENTRY-FLASH:LIMIT-FLASH]!=b'\xff'*(LIMIT-ENTRY):raise ValueError('Logging read annex occupied')
    expected=encode(f'b.w {c1.HELPER}',HOOK)
    if image[HOOK-FLASH:HOOK-FLASH+4]!=expected:raise ValueError('Accepted C1 entry differs')
    result=bytearray(image);result[HOOK-FLASH:HOOK-FLASH+4]=encode(f'b.w {ENTRY}',HOOK)
    result[ENTRY-FLASH:ENTRY-FLASH+len(helper)]=helper
    result[TABLE-FLASH:TABLE-FLASH+len(table)]=table
    # The existing C1 annex ends later; retain its application extent.
    length=struct.unpack_from('<I',result,0x1FFF04)[0]
    struct.pack_into('<I',result,0x1FFF08,sum(result[0x20000:0x20000+length])&0xffffffff)
    struct.pack_into('<I',result,0x1FFF0C,sum(result[0x1FFF00:0x1FFF0C]))
    native.check_footer(result)
    allowed=set(range(HOOK-FLASH,HOOK-FLASH+4))|set(range(ENTRY-FLASH,ENTRY-FLASH+len(helper)))|set(range(TABLE-FLASH,TABLE-FLASH+len(table)))|set(range(0x1FFF08,0x1FFF10))
    if any(i not in allowed for i,(a,b) in enumerate(zip(image,result)) if a!=b):raise ValueError('Logging access escaped exact byte scope')
    return bytes(result)


if __name__=='__main__':
    original=c1.build(native.BASELINE.read_bytes());candidate=build(original)
    print(json.dumps({'status':'OFFLINE_READ_ONLY_LOGGING_ACCESS_NOT_INSTALLED','before_sha256':sha(original),'target_sha256':sha(candidate),'read_operations':len(READS),'hardware_contacted':False}))
