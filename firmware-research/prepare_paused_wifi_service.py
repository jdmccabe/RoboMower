"""Separate offline Service-Wi-Fi candidate admitting quiescent Paused or Stopped.

Only the state predicate differs from the frozen Stopped-only candidate.
No signing, hardware, authentication, network or motion entrypoint.
"""
import argparse
import importlib.util
import json
from pathlib import Path

import prepare_stock_wifi_service as frozen

original = frozen.original
FLASH, HOOK, HELPER, TRAMPOLINE = frozen.FLASH, frozen.HOOK, frozen.HELPER, frozen.TRAMPOLINE
OPERATION, SCALARS = frozen.OPERATION, frozen.SCALARS
PARAM_READ, GET_HOST, BATTERY, PARAMETERS = frozen.PARAM_READ, frozen.GET_HOST, frozen.BATTERY, frozen.PARAMETERS
LAN_SOURCE, LAN_SHA = frozen.LAN_SOURCE, frozen.LAN_SHA
UPSTREAM_SHA = '8b7272bd05d816d9d85cc68334037b8b78259a8eba373477f7c570d9fbe31031'


def source():
    if original.digest(Path(frozen.__file__).read_bytes()) != UPSTREAM_SHA:
        raise ValueError('Frozen Stopped-only guard source changed')
    code, calls = frozen.source()
    address = SCALARS[0][1]
    if SCALARS[0][0] != 'mower_state' or SCALARS[0][2] != 2:
        raise ValueError('Frozen native state declaration changed')
    anchor = f'    bl {address}\n    cmp r0, #2\n    bne.w done\n'
    if code.count(anchor) != 1:
        raise ValueError('Exact native state predicate required')
    replacement = f'''    bl {address}
    cmp r0, #2
    beq.w quiescent_state
    cmp r0, #5
    bne.w done
quiescent_state:
'''
    return code.replace(anchor, replacement), calls


def build(baseline):
    spec = importlib.util.spec_from_file_location('_paused_wifi_guard', frozen.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.source = source
    return module.build(baseline)


def prepare(output):
    output = output.resolve()
    if not output.is_relative_to((original.ROOT/'private').resolve()):
        raise ValueError('Private artifact directory required')
    baseline = original.BASELINE.read_bytes()
    candidate = build(baseline)
    output.mkdir(parents=True, exist_ok=False)
    (output/'candidate-full.bin').write_bytes(candidate)
    (output/'restore-full.bin').write_bytes(baseline)
    result = {'status':'UNSIGNED_PAUSED_OR_STOPPED_SERVICE_GUARD_OFFLINE_ONLY',
              'candidate_sha256':original.digest(candidate), 'baseline_sha256':original.BASE_SHA,
              'native_states':[2,5], 'driver_owner':0, 'minimum_battery_percent':25,
              'sectors':[5,23], 'mower_contacted':False, 'signed':False,
              'source_sha256':{p.name:original.digest(p.read_bytes()) for p in
                               (Path(__file__),Path(frozen.__file__),LAN_SOURCE)},
              'scope':'Only denied Service5296/8 admission state predicate changes. All other guard checks and original native decisions remain.'}
    (output/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', type=Path)
    args = parser.parse_args()
    if args.prepare:
        print(json.dumps(prepare(args.prepare)))
    else:
        print('OFFLINE_PAUSED_WIFI_GUARD_SHA256='+original.digest(build(original.BASELINE.read_bytes())))
