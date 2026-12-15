"""Fixed survey logger candidate from the accepted owner firmware, offline only."""
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools/firmware-analysis-deps'))
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_LITTLE_ENDIAN
from survey_cadence import SURVEY

CURRENT_SHA = '7ce267b0b471e5920c56162b127301aba34d421bc5bd6a5c901d44a7d168d122'
CURRENT = ROOT.parent / 'app/private/onboard' / ('native-framed-image-' + CURRENT_SHA + '.bin')
MATCH, TICK, SETTINGS, ACQUIRE = 0x1e9600, 0x1e9800, 0x1e9200, 0x1e9400
DATA, DATA_END = 0x1ea200, 0x1ea700
CONTEXT, PATH = 0xc068cdf8, 0x081e9980
FLASH = 0x08000000


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def snapshots():
    root = ROOT / 'private/logging-collector-20261119'
    saved = json.loads((root / 'record-transaction-v2/result.json').read_bytes())['records_after']
    restarted = json.loads((root / 'first-saved-data/result.json').read_bytes())['durable_records']
    a, b = ([bytes.fromhex(row) for row in rows] for rows in (saved, restarted))
    SURVEY.settings_pair(a, b)
    return b


def build(current, records):
    require(len(current) == 0x200000 and digest(current) == CURRENT_SHA, 'Exact working firmware required')
    require(len(records) == 12, 'Complete historical logger snapshot required')
    SURVEY.candidate(records[8])
    asm = Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_LITTLE_ENDIAN)
    def encode(source, offset):
        return bytes(asm.asm(source, addr=FLASH + offset)[0])
    def load(reg, value):
        return f'movw {reg}, #{value & 65535}\nmovt {reg}, #{value >> 16}'
    match = '''
        LOAD_CONTEXT
        ldr r1, [r0, #0x340]
        ldrb r2, [r0, #0x344]
        lsrs r1, r1, #8
        movw r3, #0x0101
        movt r3, #1
        cmp r1, r3
        bne invalid
        cmp r2, #1
        bne invalid
        ldr r1, [r0, #0x348]
        movw r2, #5000
        cmp r1, r2
        INTERVAL_CHECK
        ldr r1, [r0, #0x34c]
        cbnz r1, invalid
        ldr r1, [r0, #0x350]
        cmp r1, #64
        bne invalid
        ldrb r1, [r0, #4]
        cmp r1, #1
        bne invalid
        ldr r1, [r0]
        cbnz r1, invalid
        ldrb r1, [r0, #0xd4]
        cbnz r1, invalid
        ldrb r1, [r0, #0x1a4]
        cbnz r1, invalid
        ldrb r1, [r0, #0x274]
        cbnz r1, invalid
        add.w r0, r0, #0x88
        LOAD_PATH
        movs r2, #64
    compare:
        ldrb r3, [r0], #1
        ldrb ip, [r1], #1
        cmp r3, ip
        bne invalid
        subs r2, #1
        bne compare
        SURVEY_PERIOD
        movs r0, #1
        bx lr
    invalid:
        movs r0, #0
        bx lr
    '''.replace('LOAD_CONTEXT', load('r0', CONTEXT)).replace('LOAD_PATH', load('r1', PATH))
    old = encode(match.replace('INTERVAL_CHECK', 'bne invalid').replace('SURVEY_PERIOD',''), MATCH)
    new = encode(match.replace('INTERVAL_CHECK', 'beq interval_ok\nmovw r2, #2500\ncmp r1, r2\nbne invalid\ninterval_ok:').replace('SURVEY_PERIOD',load('r0', CONTEXT)+'\nmovw r1, #2500\nstr.w r1, [r0, #0x348]'), MATCH)
    require(current[MATCH:MATCH + len(old)] == old, 'Owned timing check anchor differs')
    require(len(new) < TICK - MATCH and current[MATCH + len(old):MATCH + len(new)] == bytes([255]) * (len(new)-len(old)), 'Timing routine has no room')
    image = bytearray(current)
    image[MATCH:MATCH + len(new)] = new
    # This context is a runtime copy, distinct from the persistent settings
    # table. The native repeat scheduler loads it immediately before scheduling.
    require(current[0xb79a0:0xb79a4] == encode('ldr.w r1, [r5, #0x348]',0xb79a0), 'Native repeat scheduler differs')
    length = struct.unpack_from('<I', current, 0x1fff04)[0]
    struct.pack_into('<I', image, 0x1fff08, sum(image[0x20000:0x20000+length]) & 0xffffffff)
    struct.pack_into('<I', image, 0x1fff0c, sum(image[0x1fff00:0x1fff0c]))
    changed = [i for i,(a,b) in enumerate(zip(current,image)) if a!=b]
    require(all(MATCH <= i < MATCH+len(new) or 0x1fff08 <= i < 0x1fff10 for i in changed), 'Unexpected firmware byte changed')
    return bytes(image), dict(before_sha256=CURRENT_SHA, after_sha256=digest(image), changed_bytes=len(changed),
                             hardware_contacted=False, protections_changed=False, firmware_signed=False)


def prepare_pair(output):
    """Use the existing fixed 7/23 flash worker for exact forward/restore images."""
    import http_native_workers
    current = CURRENT.read_bytes()
    target, proof = build(current, snapshots())
    output = Path(output).resolve()
    require(output.is_relative_to((ROOT/'private').resolve()), 'Private artifacts required')
    require(not output.exists(), 'Immutable pair already exists')
    builder = http_native_workers.isolated_builder(current, target)
    output.mkdir(parents=True)
    manifest = dict(status='UNSIGNED_SURVEY_PAIR_REQUIRES_QUALIFICATION', packages={}, image=proof,
                    signed=False, installed=False, hardware_contacted=False, encryption_added=False,
                    source_sha256={})
    for mode, before, after in [('diagnostic', current, target), ('restore', target, current)]:
        payload, metadata = builder.build(current, after)
        require(len(payload)==266240 and payload[4096:]==after[0x60000:0x80000]+after[0x1e0000:], 'Worker payload differs')
        folder = output/mode
        folder.mkdir()
        name = 'cxu-' + digest(payload)[:16] + '.bin'
        metadata.update(payload_filename=name, expected_before_sha256=digest(before))
        (folder/name).write_bytes(payload)
        (folder/'expected-before.bin').write_bytes(before)
        (folder/'target-full.bin').write_bytes(after)
        (folder/'manifest.json').write_text(json.dumps(metadata,indent=2)+'\n')
        manifest['packages'][mode]=metadata
    for name in ('prepare_survey_logger.py','survey_cadence.py','http_native_workers.py','prepare_ram_flash_worker.py'):
        path=ROOT/name
        manifest['source_sha256'][path.relative_to(ROOT.parent).as_posix()]=digest(path.read_bytes())
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pair',type=Path)
    args=parser.parse_args()
    if args.pair:
        report=prepare_pair(args.pair)
    else:
        image, report = build(CURRENT.read_bytes(), snapshots())
    print(json.dumps(report, indent=2))
