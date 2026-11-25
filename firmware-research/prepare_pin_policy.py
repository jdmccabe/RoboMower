"""Offline local-PIN policy candidate. No signing, transport or mower access.

The original image remains the default. A toggle candidate is experimental and
requires separate package/recovery qualification before any physical install.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
from prepare_owner_installer import Ks, KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_LITTLE_ENDIAN

ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / 'private/wireless-image-verification-20261030/artifacts/candidate-full.bin'
BASE_SHA = '0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'
FLASH = 0x08000000
LOCAL = 0x080315FE
VERIFY = 0x08032448
CAVE = 0x081EF000
POLICY = CAVE
LOCAL_WRAPPER = CAVE + 0x100
VERIFY_WRAPPER = CAVE + 0x200
LOCAL_TRAMPOLINE = CAVE + 0x300
FLAG = CAVE + 0x3FC
MAGIC = 0x50494E30
HMI = 0xA0000000
SENTINEL = 65535  # Outside the four-digit keyboard PIN domain; never guessed.
HMI_CALLERS = (0x0815F48F, 0x0815F637, 0x0815F9B7)


POLICY_ASM = f'''
    push {{r4,lr}}
    sub sp, #8
    ldr r0, ={FLAG}
    ldr r0, [r0]
    ldr r1, ={MAGIC}
    cmp r0, r1
    bne policy_required
    movs r0, #1
    str r0, [sp]
    mov r0, sp
    bl 0x080dcdaa
    cmp r0, #1
    bne policy_required
    ldrb r0, [sp]
    cmp r0, #0
    bne policy_required
    movs r0, #1
    b policy_return
policy_required:
    movs r0, #0
policy_return:
    add sp, #8
    pop {{r4,pc}}
'''

LOCAL_ASM = f'''
    push {{r4,r5,r6,lr}}
    mov r4, lr
    bl {LOCAL_TRAMPOLINE}
    movs r5, r0
    bne local_return
    ldr r0, ={HMI_CALLERS[0]}
    cmp r4, r0
    beq local_policy
    ldr r0, ={HMI_CALLERS[1]}
    cmp r4, r0
    beq local_policy
    ldr r0, ={HMI_CALLERS[2]}
    cmp r4, r0
    bne local_return
local_policy:
    bl {POLICY}
    cmp r0, #1
    bne local_return
    ldr r0, ={HMI}
    movw r1, #{SENTINEL}
    bl 0x08031788
    bl {LOCAL_TRAMPOLINE}
    mov r5, r0
local_return:
    mov r0, r5
    pop {{r4,r5,r6,pc}}
'''

VERIFY_ASM = f'''
    push {{r0,r1,r2,r3,r4,lr}}
    ldr r2, [sp]
    ldr r3, ={HMI}
    cmp r2, r3
    bne verify_original
    ldr r2, [sp, #4]
    movw r3, #{SENTINEL}
    cmp r2, r3
    bne verify_original
    ldr r2, [sp, #20]
    ldr r3, =0x080317f9
    cmp r2, r3
    bne verify_original
    bl {POLICY}
    str r0, [sp]
    pop {{r0,r1,r2,r3,r4,lr}}
    bx lr
verify_original:
    pop {{r0,r1,r2,r3,r4,lr}}
    push.w {{r4,r5,r6,r7,r8,r9,r10,r11,lr}}
    b.w {VERIFY+4}
'''

TRAMPOLINE_ASM = f'''
    push.w {{r4,r5,r6,r7,r8,lr}}
    ldr r0, =0x20046921
    b.w {LOCAL+8}
'''


def sha(content):
    return hashlib.sha256(content).hexdigest()


def assemble(source, address):
    return bytes(Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_LITTLE_ENDIAN).asm(source,addr=address)[0])


def footer_ok(image):
    if len(image) != 0x200000:
        raise ValueError('Exact 2 MiB image required')
    fmt,length,body,header = struct.unpack_from('<4I',image,0x1FFF00)
    if (fmt != 1 or not 0 < length <= 0x1DFF00
            or sum(image[0x20000:0x20000+length]) & 0xFFFFFFFF != body
            or sum(image[0x1FFF00:0x1FFF0C]) != header):
        raise ValueError('Native application footer mismatch')


def changes(baseline,candidate):
    return [n for n,(a,b) in enumerate(zip(baseline,candidate)) if a != b]


def build(baseline, *, enable_local_toggle=False):
    if sha(baseline) != BASE_SHA:
        raise ValueError('Exact accepted owner-enabled baseline required')
    footer_ok(baseline)
    if not enable_local_toggle:
        return baseline  # PIN protection is the default; byte-identical image.
    if baseline[LOCAL-FLASH:LOCAL-FLASH+8] != bytes.fromhex('2de9f041dff8a407'):
        raise ValueError('Native local-operator preimage differs')
    if baseline[VERIFY-FLASH:VERIFY-FLASH+4] != bytes.fromhex('2de9f04f'):
        raise ValueError('Native PIN verifier preimage differs')
    if baseline[CAVE-FLASH:CAVE-FLASH+0x400] != b'\xff'*0x400:
        raise ValueError('Reserved sector-23 area is not erased')
    image=bytearray(baseline); allowed=set()
    def put(address,content):
        off=address-FLASH
        if off < 0 or off+len(content) > len(image):raise ValueError('Patch outside flash')
        if allowed.intersection(range(off,off+len(content))):raise ValueError('Patch overlap')
        allowed.update(range(off,off+len(content)));image[off:off+len(content)]=content
    for address,source,limit in ((POLICY,POLICY_ASM,0x100),(LOCAL_WRAPPER,LOCAL_ASM,0x100),
                                 (VERIFY_WRAPPER,VERIFY_ASM,0x100),(LOCAL_TRAMPOLINE,TRAMPOLINE_ASM,0xFC)):
        content=assemble(source,address)
        if not 0 < len(content) <= limit:raise ValueError('Code exceeds reserved slot')
        put(address,content)
    put(FLAG,struct.pack('<I',MAGIC))
    put(LOCAL,assemble(f'b.w {LOCAL_WRAPPER}; nop; nop',LOCAL))
    put(VERIFY,assemble(f'b.w {VERIFY_WRAPPER}',VERIFY))
    length=struct.unpack_from('<I',image,0x1FFF04)[0]
    put(0x081FFF08,struct.pack('<I',sum(image[0x20000:0x20000+length])&0xFFFFFFFF))
    put(0x081FFF0C,struct.pack('<I',sum(image[0x1FFF00:0x1FFF0C])))
    candidate=bytes(image);footer_ok(candidate)
    if not set(changes(baseline,candidate)) <= allowed:raise ValueError('Unexpected changes')
    if any(not (0x20000 <= n < 0x40000 or 0x1E0000 <= n < 0x200000)
           for n in changes(baseline,candidate)):raise ValueError('Patch escaped sectors 5/23')
    return candidate


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--enable-local-toggle',action='store_true',
                        help='Experimental capability: native Require PIN setting controls local auto-login')
    args=parser.parse_args();baseline=BASELINE.read_bytes()
    candidate=build(baseline,enable_local_toggle=args.enable_local_toggle)
    report=dict(status='OFFLINE_CANDIDATE_ONLY_NO_PACKAGE_OR_INSTALL',baseline_sha256=BASE_SHA,
                candidate_sha256=sha(candidate),local_toggle_capability=args.enable_local_toggle,
                default='Original PIN policy; toggle build also requires native Require PIN explicitly off',
                changed_bytes=len(changes(baseline,candidate)),sectors=[5,23] if args.enable_local_toggle else [],
                limits=['No signed worker/recovery package for sectors 5/23 is qualified.',
                        'No physical PIN, cold-start, wake, alarm, app or safety test has run.',
                        'Remote link PIN authentication, startup setup and forced security prompts remain native.'])
    if args.prepare:
        run=ROOT/'private/pin-policy-20261030'/('candidate-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir(parents=True,exist_ok=False);(run/'candidate-full.bin').write_bytes(candidate)
        (run/'result.json').write_text(json.dumps(report,indent=2)+'\n');report['private_artifact']=str(run)
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()
