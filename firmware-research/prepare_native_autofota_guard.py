"""Offline guard fix: use the native automatic-update getter's semantics.

The native getter returns off for an unset optional byte. The other three
raw validity/value checks and all state/error/power/endpoint gates are retained.
No package, signature, device connection, setting or install is performed.
"""
import json
from pathlib import Path

import prepare_paused_wifi_service as prior

original = prior.original
FLASH,HOOK,HELPER,TRAMPOLINE = prior.FLASH,prior.HOOK,prior.HELPER,prior.TRAMPOLINE
OPERATION,PARAM_READ,GET_HOST,BATTERY = prior.OPERATION,prior.PARAM_READ,prior.GET_HOST,prior.BATTERY
AUTO_GETTER = 0x0810420A
PARAMETERS = ((0,1),(1,1),(14,0))
SCALARS = prior.SCALARS+(('auto_fota_runtime',AUTO_GETTER,0),)
LAN_SOURCE,LAN_SHA = prior.LAN_SOURCE,prior.LAN_SHA


def source():
    if prior.PARAMETERS != ((0,1),(1,1),(12,0),(14,0)):
        raise ValueError('Frozen raw FOTA parameter list differs')
    code,calls = prior.source()
    anchor = f'''
    mov.w r0, #0x258
    movs r1, #12
    movs r2, #1
    add r3, sp, #4
    bl {PARAM_READ}
    cmp r0, #1
    bne.w done
    ldrb.w r0, [sp, #4]
    cmp r0, #0
    bne.w done
'''
    if code.count(anchor)!=1 or calls[2:6] != [PARAM_READ]*4:
        raise ValueError('Exact raw auto-FOTA check required')
    code = code.replace(anchor,f'''
    bl {AUTO_GETTER}
    cmp r0, #0
    bne.w done
''')
    calls = list(calls)
    calls[4] = AUTO_GETTER
    return code,calls


def build(baseline):
    module = original.ROOT/'prepare_stock_wifi_service.py'
    import importlib.util
    spec=importlib.util.spec_from_file_location('_native_auto_fota_guard',module)
    isolated=importlib.util.module_from_spec(spec);spec.loader.exec_module(isolated)
    isolated.source=source
    return isolated.build(baseline)


if __name__=='__main__':
    image=build(original.BASELINE.read_bytes())
    print(json.dumps({'status':'OFFLINE_UNSIGNED_NATIVE_AUTO_FOTA_GUARD',
                      'candidate_sha256':original.digest(image),'hardware_contacted':False,
                      'scope':'Use native automatic-update getter; retain the other guards and original decisions.'}))
