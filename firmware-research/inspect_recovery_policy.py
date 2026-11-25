"""Offline catalogue of the exact app message and native error lookup policies.

No hardware, firmware writes or recovery actions. Native verification executes
the unchanged fatal/confirmable lookup functions with one SafeBool fixture.
The shared message enum is not a list of faults fitted to this mower.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parent
IMAGE = ROOT / 'private/wireless-image-verification-20261030/artifacts/candidate-full.bin'
MODEL = ROOT / 'private/main-p21na-112-3-model.json'
APP = ROOT / 'private/android-decompiled/sources'
BASE_SHA = '0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'
TABLE, ROWS = 0x0809EDD8, 89
FATAL, CONFIRM = 0x0809ECEC, 0x0809ED3A


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inputs():
    image = IMAGE.read_bytes()
    if len(image) != 0x200000 or sha(image) != BASE_SHA:
        raise RuntimeError('Exact accepted Main baseline required')
    model = json.loads(MODEL.read_text())['body']
    messages = next(t['enums'] for t in model['types'] if t['name'] == 'tIMessages_MessageCode')
    policies = {}
    for i in range(ROWS):
        code, fatal, confirm, pad0, pad1 = struct.unpack_from('<I4B', image, TABLE - 0x08000000 + 8 * i)
        if code in policies or fatal not in (0, 1) or confirm not in (0, 1) or pad0 or pad1:
            raise RuntimeError('Native error table differs')
        policies[code] = dict(fatal=bool(fatal), confirmable=bool(confirm))
    if len(messages) != 170 or not set(policies) <= {int(m['value'], 0) for m in messages}:
        raise RuntimeError('Expected complete message enum/table relationship differs')
    return image, model, messages, policies


def expected(code, override, policies):
    p = policies.get(code, dict(fatal=True, confirmable=False))
    return (False if override else p['fatal'], p['confirmable'] or (override and p['fatal']))


def native_check(image, messages, policies):
    sys.path.insert(0, str(ROOT / 'tools/firmware-analysis-deps'))
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x08000000, 0x200000)
    cpu.mem_write(0x08000000, image)
    cpu.mem_map(0x20000000, 0x80000)
    fixture = dict(override=False, calls=0)

    def hook(uc, address, size, data):
        if address == 0x0803FD98:
            if uc.reg_read(UC_ARM_REG_R0) != 0x20047118:
                raise RuntimeError('Unexpected SafeBool input')
            fixture['calls'] += 1
            uc.reg_write(UC_ARM_REG_R0, int(fixture['override']))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    cpu.hook_add(UC_HOOK_CODE, hook)
    executions = 0
    codes = [int(m['value'], 0) for m in messages] + [0x7FFFFFFE, 0xFFFFFFFF]
    for override in (False, True):
        fixture['override'] = override
        for code in codes:
            for address, want in zip((FATAL, CONFIRM), expected(code, override, policies)):
                cpu.reg_write(UC_ARM_REG_SP, 0x2004FFF0)
                cpu.reg_write(UC_ARM_REG_LR, 0x081FFFF1)
                cpu.reg_write(UC_ARM_REG_R0, code)
                cpu.emu_start(address | 1, 0x081FFFF0, count=3000, timeout=100000)
                if cpu.reg_read(UC_ARM_REG_PC) != 0x081FFFF0 or cpu.reg_read(UC_ARM_REG_R0) != int(want):
                    raise RuntimeError('Native lookup differs: ' + str((hex(address), code, override)))
                executions += 1
    return dict(status='EXACT_NATIVE_ERROR_POLICY_688_EXECUTIONS_PASSED', executions=executions,
                message_values=len(codes), all_errors_override_values=[False, True],
                fixture='Only SafeBool_Get at0x0803fd98 returns the selected override value.',
                limits='Lookup functions only. No whole-mower recovery, sensor, timing or field-fix proof.')


def catalogue(check_native=False):
    image, model, messages, policies = inputs()
    paths = ('yo/b.java', 'qo/e.java', 'com/husqvarna/automowerconnect/R.java')
    mapper, resources, r_class = [(APP / p).read_text() for p in paths]
    if mapper.count('j(qo.e.f57986t2)') != 2 or 'f57986t2 = 2131953016' not in resources or \
            'mower_state_secondary_manual_action_required = 0x7f130578' not in r_class:
        raise RuntimeError('Inspected Android message mapping differs')
    arms = {int(n): state for state, n in re.findall(r'iArr\[MowerApp\$State\.(\w+)\.ordinal\(\)\] = (\d+);', mapper)}
    if [arms[n] for n in range(4, 9)] != ['OFF', 'WAIT_FOR_SAFETY_PIN', 'PENDING_START', 'STOPPED', 'UNKNOWN']:
        raise RuntimeError('Dashboard state switch differs')
    entries = []
    for m in sorted(messages, key=lambda v: int(v['value'], 0)):
        code = int(m['value'], 0)
        fatal, confirm = expected(code, False, policies)
        entries.append(dict(code=code, symbol=m['key'], label=m.get('description') or
                            m['key'].removeprefix('MSG_ID_').replace('_', ' ').capitalize(),
                            explicit_native_policy=code in policies,
                            fatal_with_override_off=fatal, confirmable_with_override_off=confirm,
                            recovery_decision='Not selected; requires fault-clear conditions and applicable hardware.'))
    hmi = image[0x1A3CCA:0x1A3CE0]
    if hmi.hex() != '10b582b00c4601218df80010 6b4601220021a04713bd'.replace(' ', ''):
        # This exact wrapper responds with one byte1, not a dynamic safety decision.
        raise RuntimeError('Native Hmi.GetRemoteControlAvailable wrapper differs')
    counts = dict(explicit_policy_rows=ROWS,
                  explicit_fatal=sum(v['fatal'] for v in policies.values()),
                  explicit_confirmable=sum(v['confirmable'] for v in policies.values()),
                  explicit_nonfatal_nonconfirmable=sum(not v['fatal'] and not v['confirmable'] for v in policies.values()),
                  enum_without_explicit_policy=sum(not v['explicit_native_policy'] for v in entries))
    return dict(status='EXACT_VERSION_MANUAL_ACTION_AND_ERROR_POLICY_CATALOGUE',
                baseline_sha256=BASE_SHA, model_sha256=sha(MODEL.read_bytes()),
                app_source_sha256={p: sha((APP / p).read_bytes()) for p in paths},
                scope='Previously captured Android APK and Main40.16/P21NA112.3. No claim about later app/firmware versions or every physical cause.',
                dashboard_manual_states=[arms[n] for n in range(4, 9)],
                dashboard_manual_activity=dict(states=['IN_OPERATION', 'RESTRICTED'], activity='STOPPED_IN_GARDEN',
                    mode_exclusion='POINT_OF_INTEREST', inactive_reason_exclusions=['PLANNING', 'SEARCHING_FOR_SATELLITES']),
                dashboard_precedence=['Forced update or installation guide suppresses secondary text.',
                    'A pending command substitutes command progress.',
                    'Disconnected substitutes disconnected text except in ERROR/ERROR_FATAL.',
                    'ERROR/ERROR_FATAL use the error-code description, not this literal secondary text.'],
                native_hmi_remote_available=dict(handler='0x081a3cca', result=True,
                    meaning='Constant capability response in this build; not a dynamic motor/start safety gate.', sha256=sha(hmi)),
                counts=counts, table_address=hex(TABLE), fatal_function=hex(FATAL), confirm_function=hex(CONFIRM),
                table_sha256=sha(image[TABLE - 0x08000000:TABLE - 0x08000000 + ROWS * 8]),
                native_verification=native_check(image, messages, policies) if check_native else dict(status='NOT_RUN'),
                messages=entries,
                limits=['No bug fix selected or installed.',
                    'No-message0 is a neutral entry, not a fault.',
                    'The shared enum includes informational and other-platform/accessory codes; not all are emitted on440iQ.',
                    'Unknown/untabled error fallback is fatal/not-confirmable with the override off, but only if actually raised as an application error.',
                    'Nonfatal/not-confirmable does not alone prove automatic recovery; HasLastErrorBeenResolved and safety checks govern it.',
                    'An active hazard or hardware defect is not removed by acknowledging its message.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-native', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = catalogue(args.check_native)
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('status', 'counts', 'native_verification')}, indent=2))


if __name__ == '__main__':
    main()
