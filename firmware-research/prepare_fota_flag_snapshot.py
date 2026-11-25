"""Offline owner diagnostic: four exact one-byte reads from FOTA settings.

No FOTA request grant, writes, new login level or arbitrary settings read.
The existing native Settings.Get handler supplies data/validity results.
"""
import importlib.util
import json
import struct

import prepare_collector_diagnostics as original
import prepare_collector_settings_snapshot as prior

ROOT=original.ROOT
PRIVATE=ROOT/'private/fota-flag-snapshot-20261114'
OUTPUT=PRIVATE/'packages'
OPERATION=(4804,2)
GROUP=0x258
OFFSETS=(0,1,12,14)
READ_ARGUMENTS=frozenset(struct.pack('<III',GROUP,offset,1) for offset in OFFSETS)


def audit_model():
    prior.audit_model()
    raw=original.BASELINE.read_bytes()
    table=[struct.unpack_from('<II',raw,0x38a8c+i*8) for i in range(96)]
    if table.count((GROUP,16))!=1:raise ValueError('Exact native FOTA settings registration differs')


CODE=f'''
    push.w {{r0-r7, lr}}
    sub sp, #4
    bl {original.TRAMPOLINE}
    str r0, [sp]
    cmp r0, #5
    bne.w done
    ldr r4, [sp, #4]
    ldr r0, [r4]
    bl {original.GET_LOGIN}
    cmp r0, #2
    bne.w done
    ldrh r0, [r4, #4]
    movw r1, #{OPERATION[0]}
    cmp r0, r1
    bne.w done
    ldrh r0, [r4, #6]
    cmp r0, #{OPERATION[1]}
    bne.w done
    ldrh r0, [r4, #10]
    cmp r0, #12
    bne.w done
    ldr r7, [r4, #12]
    cmp r7, #0
    beq.w done
    ldr r0, [r7]
    movw r1, #{GROUP}
    cmp r0, r1
    bne.w done
    ldr r0, [r7, #8]
    cmp r0, #1
    bne.w done
    ldr r0, [r7, #4]
    cmp r0, #0
    beq admit
    cmp r0, #1
    beq admit
    cmp r0, #12
    beq admit
    cmp r0, #14
    bne done
admit:
    movs r0, #0
    str r0, [sp]
done:
    ldr r0, [sp]
    add sp, #8
    pop.w {{r1-r7, lr}}
    bx lr
'''


def build(baseline):
    spec=importlib.util.spec_from_file_location('_fixed_fota_flag_policy',original.__file__)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.CODE,module.audit_model=CODE,audit_model
    return module.build(baseline)


def package(mode):
    module=original.ROOT/'prepare_collector_settings_snapshot.py'
    spec=importlib.util.spec_from_file_location('_fixed_fota_flag_packages',module)
    adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)
    adapter.build=build
    payload,metadata,before,target=adapter.package(mode)
    metadata['payload_filename']='cxu-'+original.digest(b'fota-flag-snapshot-v1/'+mode.encode()+payload)[:16]+'.bin'
    metadata['scope']='Only Service Settings.Get module600 offsets0/1/12/14 size1; original native reader/validity checks. No FOTA request grant.'
    return payload,metadata,before,target


if __name__=='__main__':
    image=build(original.BASELINE.read_bytes())
    print(json.dumps({'status':'OFFLINE_UNSIGNED_FOTA_FLAG_READ_CANDIDATE','image_sha256':original.digest(image),'bytes':len(image),'read_arguments':len(READ_ARGUMENTS),'hardware_contacted':False}))
