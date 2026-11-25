"""Offline-only Main admission candidate for a stopped private-LAN FOTA check.

This changes one denied Service RPC decision, not login state or the FOTA
handler. No signing, package, Bluetooth, network, restart or motion entrypoint.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

import prepare_collector_diagnostics as original


FLASH, HOOK, HELPER = original.FLASH, original.HOOK, original.HELPER
TRAMPOLINE = 0x081f0000
GET_LOGIN = original.GET_LOGIN
PARAM_READ, GET_HOST = 0x08037fb0, 0x081040ae
OPERATION = (5296, 8)
LAN_SOURCE = original.ROOT / '440iq_private_lan_tls.S'
LAN_SHA = 'e4f93ff0788bf8238fc45bcc3aac729ecd35102dbfc211a1c58c5066736b98ad'
SCALARS = (
    ('mower_state', 0x08082208, 2), ('active_error', 0x0808227a, 0),
    ('driver_owner', 0x080a9126, 0), ('power_mode', 0x0803eb66, 1),
    ('fota_state', 0x08103f2a, 1), ('fota_connection', 0x08103f32, 0),
    ('apply_when_suitable_runtime', 0x08104342, 0),
)
BATTERY = 0x0809f266
PARAMETERS = ((0, 1), (1, 1), (12, 0), (14, 0))


def audit_model():
    raw = original.MODEL.read_bytes()
    if original.digest(raw) != original.MODEL_SHA:
        raise ValueError('Exact Main metadata required')
    methods = {}
    wanted = {OPERATION: 'CheckForUpdate', (5296, 5): 'GetHost',
              (5296, 31): 'GetAutoFotaEnabled', (5296, 38): 'GetApplyUpdateWhenSuitable'}
    for row in json.loads(raw)['body']['methods']:
        protocol = {x['key']: int(x['value']) for x in row['protocol']}
        operation = protocol['msgType'], protocol['subCmd']
        if operation not in wanted:
            continue
        if operation in methods or row['family'] != 'Fota' or row['command'] != wanted[operation] or row['inParams']:
            raise ValueError('Fixed FOTA metadata differs')
        methods[operation] = row
    if set(methods) != set(wanted) or methods[OPERATION]['outParams']:
        raise ValueError('Incomplete fixed FOTA metadata')
    if set(methods[OPERATION]['loginLevels']) != {'IAUTHENTICATION_LEVEL_OPERATOR', 'IAUTHENTICATION_LEVEL_ADVANCED'}:
        raise ValueError('Native connection-request access differs')


def source():
    raw = LAN_SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != LAN_SHA:
        raise ValueError('Accepted canonical private-LAN parser changed')
    # Reuse the exact existing parser body. Its release/admit destinations are
    # local to this candidate; the installed TLS helper is never modified.
    text = raw.decode()
    begin, end = '    mov r0, sp\n', 'allow_lan:\n'
    if text.count(begin) != 1 or text.count(end) != 1:
        raise ValueError('Fixed native LAN parser anchors differ')
    parser = begin + text.split(begin, 1)[1].split(end, 1)[0]
    calls = [TRAMPOLINE, GET_LOGIN]
    code = f'''
    push.w {{r0-r7, lr}}
    sub sp, #12
    bl {TRAMPOLINE}
    str r0, [sp]
    cmp r0, #5
    bne.w done
    ldr r4, [sp, #12]
    ldrh r0, [r4, #4]
    movw r1, #{OPERATION[0]}
    cmp r0, r1
    bne.w done
    ldrh r0, [r4, #6]
    cmp r0, #{OPERATION[1]}
    bne.w done
    ldrh r0, [r4, #10]
    cmp r0, #0
    bne.w done
    ldr r0, [r4]
    bl {GET_LOGIN}
    cmp r0, #2
    bne.w done
'''
    # A successful native read, and the exact boolean value, are both required.
    # Scratch bytes at sp+4 are separate from the original decision at sp.
    for key, value in PARAMETERS:
        code += f'''
    mov.w r0, #0x258
    movs r1, #{key}
    movs r2, #1
    add r3, sp, #4
    bl {PARAM_READ}
    cmp r0, #1
    bne.w done
    ldrb.w r0, [sp, #4]
    cmp r0, #{value}
    bne.w done
'''
        calls.append(PARAM_READ)
    for _, address, value in SCALARS:
        code += f'    bl {address}\n    cmp r0, #{value}\n    bne.w done\n'
        calls.append(address)
    code += f'''
    bl {BATTERY}
    cmp r0, #25
    blo.w done
    cmp r0, #100
    bhi.w done
    sub sp, #104
    movs r0, #100
    mov r1, sp
    add r2, sp, #100
    bl {GET_HOST}
    cmp r0, #1
    bne.w release
    ldrh.w r0, [sp, #100]
    movw r1, #1024
    cmp r0, r1
    blo.w release
'''
    calls.extend((BATTERY, GET_HOST))
    code += parser
    code += '''
allow_lan:
    // The fixed host RPC is a100-byte zero-padded field. Require canonical
    // padding as well, rather than accepting hidden bytes after its NUL.
    cmp.w r12, #100
    bhs.w admit
    ldrb r5, [r0], #1
    cmp r5, #0
    bne.w release
    add.w r12, r12, #1
    b allow_lan
admit:
    movs r0, #0
    str r0, [sp, #104]
release:
    add sp, #104
done:
    ldr r0, [sp]
    add sp, #16
    pop.w {r1-r7, lr}
    bx lr
'''
    return code, calls


def build(baseline):
    if original.digest(baseline) != original.BASE_SHA:
        raise ValueError('Exact accepted owner-enabled baseline required')
    original.check_footer(baseline)
    audit_model()
    asm = original.Ks(original.KS_ARCH_ARM, original.KS_MODE_THUMB | original.KS_MODE_LITTLE_ENDIAN)
    assemble = lambda code, address: bytes(asm.asm(code, addr=address)[0])
    prologue = assemble('push.w {r4, r5, r6, r7, r8, lr}', HOOK)
    if baseline[HOOK-FLASH:HOOK-FLASH+4] != prologue:
        raise ValueError('Original access-policy entry differs')
    code, calls = source()
    helper = assemble(code, HELPER)
    trampoline = assemble(f'push.w {{r4, r5, r6, r7, r8, lr}}; b.w {HOOK+4}', TRAMPOLINE)
    dis = original.Cs(original.CS_ARCH_ARM, original.CS_MODE_THUMB)
    if [int(i.op_str[1:], 16) for i in dis.disasm(helper, HELPER) if i.mnemonic == 'bl'] != calls:
        raise ValueError('Fixed guard call relocation differs')
    jump = list(dis.disasm(trampoline, TRAMPOLINE))[-1]
    if jump.mnemonic != 'b.w' or int(jump.op_str[1:], 16) != HOOK+4 or len(trampoline) != 8:
        raise ValueError('Original policy trampoline differs')
    if not 0 < len(helper) <= TRAMPOLINE-HELPER:
        raise ValueError('Guard exceeds its reserved code slot')
    if baseline[HELPER-FLASH:TRAMPOLINE-FLASH+8] != b'\xff'*(TRAMPOLINE-HELPER+8):
        raise ValueError('Guard or trampoline annex is occupied')
    image = bytearray(baseline)
    allowed = set()

    def place(address, data):
        offset = address-FLASH
        positions = set(range(offset, offset+len(data)))
        if allowed & positions:
            raise ValueError('Overlapping fixed patch slots')
        allowed.update(positions)
        image[offset:offset+len(data)] = data

    place(HOOK, assemble(f'b.w {HELPER}', HOOK))
    place(HELPER, helper)
    place(TRAMPOLINE, trampoline)
    end = TRAMPOLINE-FLASH+len(trampoline)
    place(0x081fff04, struct.pack('<I', end-0x20000))
    place(0x081fff08, struct.pack('<I', sum(image[0x20000:end]) & 0xffffffff))
    place(0x081fff0c, struct.pack('<I', sum(image[0x1fff00:0x1fff0c])))
    result = bytes(image)
    original.check_footer(result)
    changes = {i for i, (a, b) in enumerate(zip(baseline, result)) if a != b}
    if not changes <= allowed or not all(0x20000 <= i < 0x40000 or 0x1e0000 <= i < 0x200000 for i in changes):
        raise ValueError('Candidate escaped fixed sectors5/23')
    return result


def prepare(output):
    output = output.resolve()
    if not output.is_relative_to((original.ROOT/'private').resolve()):
        raise ValueError('Candidate artifacts must remain in excluded private storage')
    baseline = original.BASELINE.read_bytes()
    candidate = build(baseline)
    output.mkdir(parents=True, exist_ok=False)
    (output/'candidate-full.bin').write_bytes(candidate)
    (output/'restore-full.bin').write_bytes(baseline)
    report = {
        'status': 'UNSIGNED_MAIN_SERVICE_WIFI_ADMISSION_CANDIDATE_NOT_INSTALLABLE',
        'baseline_sha256': original.digest(baseline), 'candidate_sha256': original.digest(candidate),
        'bytes': len(candidate), 'hook': hex(HOOK), 'helper': hex(HELPER),
        'trampoline': hex(TRAMPOLINE), 'sectors': [5, 23],
        'source_sha256': {p.name: original.digest(p.read_bytes()) for p in
                          (Path(__file__), Path(original.__file__), LAN_SOURCE)},
        'operation': list(OPERATION), 'login_level': 2,
        'hardware_contacted': False, 'installer_package_prepared': False,
        'limits': 'Admission predicate only. Native status/parameter/host getters, actual FOTA request, connection, restore and data-only export require separate live qualification.',
    }
    (output/'manifest.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', type=Path, required=True, help='New private output directory; unsigned images only')
    arguments = parser.parse_args()
    result = prepare(arguments.prepare)
    print(json.dumps({key: result[key] for key in ('status', 'candidate_sha256', 'hardware_contacted', 'installer_package_prepared')}))
