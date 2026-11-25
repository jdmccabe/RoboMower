"""A bounded, read-only view of previously witnessed recovery captures."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile

from .map_locations import VERSION
from .validation import fingerprint


ROOT = Path(__file__).resolve().parents[2]
FORMAT = 'robomower-recovery-reference-v1'
MAX_CAPTURE_BYTES = 128 * 1024
MAX_REFERENCE_BYTES = 32 * 1024
FIELDS = {
    'application_state': ('Status', 'Application state', 'MowerApp.GetState', 'mowerState', 'state'),
    'internal_state': ('Status', 'Internal state', 'MowerApp.GetInternalState', 'state', 'internal'),
    'activity': ('Status', 'Reported activity', 'MowerApp.GetActivity', 'mowerActivity', 'activity'),
    'inactive_reason': ('Status', 'Inactive reason', 'MowerApp.GetInactiveReason', 'inactiveReason', 'reason'),
    'error': ('Status', 'Error code', 'MowerApp.GetError', 'errorCode', 'error'),
    'driver_owner': ('Status', 'Driver owner', 'Driver.GetDriverOwner', 'owner', 'owner'),
    'physical_stop': ('STOP', 'Physical STOP input', 'StopButton.GetStatus', 'status', 'button'),
    'software_stop': ('STOP', 'Software STOP', 'StopButton.IsActivated', 'isActivated', 'active'),
    'release_block': ('STOP', 'STOP release blocking', 'StopButton.IsDeactivationBlocked', 'isDeactivationBlocked', 'active'),
    'wheel_latch': ('Start gates', 'Wheel two-action latch', 'SafetySupervisor.GetWheelTwoSeparateActionsStatus', 'active', 'active'),
    'blade_latch': ('Start gates', 'Blade two-action latch', 'SafetySupervisor.GetBladeTwoSeparateActionsStatus', 'active', 'active'),
    'wheel_gate': ('Start gates', 'Wheel start gate', 'SafetySupervisor.GetSafeGates', 'wheelsOkToStart', 'gate'),
    'blade_gate': ('Start gates', 'Blade start gate', 'SafetySupervisor.GetSafeGates', 'bladeOkToStart', 'gate'),
    'height_gate': ('Start gates', 'Height start gate', 'SafetySupervisor.GetSafeGates', 'heightOkToStart', 'gate'),
    'lift': ('Safety inputs', 'Lift input', 'SafetySupervisor.GetBladeGateStatus', 'lifted', 'active'),
    'tilt': ('Safety inputs', 'Tilt input', 'SafetySupervisor.GetBladeGateStatus', 'tilted', 'active'),
    'collision': ('Safety inputs', 'Collision input', 'SafetySupervisor.GetBladeGateStatus', 'collision', 'active'),
    'upside_down': ('Safety inputs', 'Upside-down input', 'SafetySupervisor.GetBladeGateStatus', 'upsideDown', 'active'),
}
BOOLEAN_LABELS = {'button': {False: 'Released', True: 'Pressed'}, 'gate': {False: 'Closed', True: 'Open'},
                  'active': {False: 'Inactive', True: 'Active'}}
ENUM_LABELS = {'state': {2: 'Stopped', 6: 'In operation'}, 'internal': {2: 'Stopped', 7: 'Running a mode'},
               'activity': {0: 'None'}, 'reason': {0: 'None', 1: 'Planning'}, 'error': {0: '0 · No message'},
               'owner': {0: 'None', 1: 'Mower application'}}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_bounded(path, limit):
    with path.open('rb') as file:
        raw = file.read(limit + 1)
    require(len(raw) <= limit, 'The recovery file exceeds its size limit.')
    return raw


def capture_times(capture):
    def utc(value):
        require(isinstance(value, str) and len(value) <= 40, 'The recovery capture time is invalid.')
        result = datetime.fromisoformat(value)
        require(result.utcoffset() == timedelta(0), 'The recovery capture must have UTC timestamps.')
        return result
    start, finish = utc(capture.get('started_utc')), utc(capture.get('finished_utc'))
    require(timedelta(0) <= finish - start <= timedelta(minutes=2), 'The recovery capture window is invalid.')
    return start, finish


def valid_value(value, kind):
    if kind in BOOLEAN_LABELS:
        return type(value) is bool
    return type(value) is int and 0 <= value <= 0xffffffff


def display_value(value, kind):
    if value is None:
        return None
    labels = BOOLEAN_LABELS[kind] if kind in BOOLEAN_LABELS else ENUM_LABELS[kind]
    return labels.get(value, f'Code {value}')


def summarize_capture(raw, expected_sha256, model_sha256):
    digest = sha256(raw).hexdigest()
    require(len(raw) <= MAX_CAPTURE_BYTES and digest == expected_sha256, 'The recovery capture checksum differs from its witness.')
    capture = json.loads(raw)
    require(isinstance(capture, dict) and capture.get('status') == 'READ_ONLY_TYPED_RECOVERY_GATES_CAPTURED'
            and capture.get('identity_verified') is True and capture.get('model_sha256') == model_sha256,
            'The recovery capture identity, model, or completed read is unverified.')
    capture_times(capture)
    queries = capture.get('queries')
    require(isinstance(queries, list) and len(queries) <= 64, 'The recovery capture query list is invalid.')
    wanted = {field[2] for field in FIELDS.values()}
    saved = {}
    for query in queries:
        require(isinstance(query, dict), 'The recovery capture query is invalid.')
        name = f"{query.get('family')}.{query.get('command')}"
        if name not in wanted:
            continue
        require(name not in saved, 'The recovery capture repeats a selected reading.')
        values = query.get('values')
        saved[name] = values if type(query.get('result')) is int and query['result'] == 0 and isinstance(values, dict) else {}
    values = {}
    for key, (_, _, name, field, kind) in FIELDS.items():
        response = saved.get(name, {}).get(field)
        value = response.get('value') if isinstance(response, dict) else None
        values[key] = value if valid_value(value, kind) else None
    return {'started_utc': capture['started_utc'], 'finished_utc': capture['finished_utc'], 'source_sha256': digest,
            'values': values}


def validate_reference(reference, mower_id):
    require(isinstance(reference, dict) and set(reference) == {'mower_id', 'main_version', 'captures'}
            and reference['mower_id'] == mower_id and isinstance(mower_id, str) and 0 < len(mower_id) <= 200
            and reference['main_version'] == VERSION, 'The recovery reference does not match the selected mower or model.')
    captures = reference['captures']
    require(isinstance(captures, list) and len(captures) == 2, 'The recovery reference needs two captures.')
    for capture in captures:
        require(isinstance(capture, dict) and set(capture) == {'started_utc', 'finished_utc', 'source_sha256', 'values'}
                and isinstance(capture['source_sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', capture['source_sha256']),
                'The recovery reference capture metadata is invalid.')
        values = capture['values']
        require(isinstance(values, dict) and set(values) == set(FIELDS) and all(
            value is None or valid_value(value, FIELDS[key][4]) for key, value in values.items()),
            'The recovery reference values are invalid.')
    before, after = captures
    require(capture_times(before)[1] < capture_times(after)[0] and before['source_sha256'] != after['source_sha256'],
            'The recovery captures must be distinct and in capture order.')


def build_reference(mower_id, captures, model_sha256):
    reference = {'mower_id': mower_id, 'main_version': VERSION,
                 'captures': [summarize_capture(raw, digest, model_sha256) for raw, digest in captures]}
    validate_reference(reference, mower_id)
    return reference


def reference_path(data_root, mower_id):
    return data_root / 'recovery-references' / (sha256(mower_id.encode()).hexdigest() + '.json')


def save_reference(data_root, reference):
    mower_id = reference['mower_id']
    validate_reference(reference, mower_id)
    path = reference_path(data_root, mower_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps({'format': FORMAT, 'sha256': fingerprint(reference), 'payload': reference}, indent=2) + '\n').encode()
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='recovery-reference-', suffix='.tmp', delete=False) as stream:
            temp = Path(stream.name)
            stream.write(raw)
        try:
            if os.name == 'nt':
                temp.rename(path)
            else:
                os.link(temp, path)
        except FileExistsError:
            require(read_bounded(path, MAX_REFERENCE_BYTES) == raw, 'A different recovery reference already exists for this mower.')
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return path


def read_reference(data_root, mower_id):
    try:
        envelope = json.loads(read_bounded(reference_path(data_root, mower_id), MAX_REFERENCE_BYTES))
    except FileNotFoundError:
        return {'status': 'needs_import', 'mower_id': mower_id}
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError('The saved recovery reference could not be read.') from error
    require(isinstance(envelope, dict) and set(envelope) == {'format', 'sha256', 'payload'} and envelope['format'] == FORMAT,
            'The saved recovery reference format is unsupported.')
    reference = envelope['payload']
    require(envelope['sha256'] == fingerprint(reference), 'The saved recovery reference checksum differs.')
    validate_reference(reference, mower_id)
    before, after = reference['captures']
    rows = []
    for key, (group, label, _, _, kind) in FIELDS.items():
        a, b = before['values'][key], after['values'][key]
        comparison = 'unknown' if a is None or b is None else 'same' if a == b else 'changed'
        rows.append({'id': key, 'group': group, 'label': label, 'before': display_value(a, kind),
                     'after': display_value(b, kind), 'comparison': comparison})
    return {'status': 'ready', 'mower_id': mower_id, 'main_version': VERSION,
            'captures': [{k: v for k, v in capture.items() if k != 'values'} for capture in reference['captures']], 'rows': rows}


def main():
    import argparse

    parser = argparse.ArgumentParser(description='Import the witnessed stopped and working-start comparison.')
    parser.add_argument('--capture-root', type=Path, required=True)
    parser.add_argument('--site-map', type=Path, required=True, help='Saved app map used to associate the historical reference with this mower.')
    parser.add_argument('--app-data', type=Path, default=ROOT / 'app/private')
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    proof_root = ROOT / 'docs/verification'
    witnesses = json.loads((proof_root / 'recovery-start-comparison-2026-11-01.json').read_text(encoding='utf-8'))['witnesses']
    model = json.loads((proof_root / 'recovery-gates-2026-11-01.json').read_text(encoding='utf-8'))['model_sha256']
    paths = ('recovery-gates-20261102T043314504587Z/result.json', 'recovery-gates-20261102T044908406808Z/result.json')
    captures = [(read_bounded(args.capture_root / name, MAX_CAPTURE_BYTES), witnesses[name.replace('/', '\\')]) for name in paths]
    mower_id = json.loads(read_bounded(args.site_map, 4 * 1024 * 1024))['mower_id']
    reference = build_reference(mower_id, captures, model)
    if args.save:
        save_reference(args.app_data, reference)
    print('Two witnessed recovery captures verified. Saved to the local reference archive.' if args.save else
          'Two witnessed recovery captures verified.')


if __name__ == '__main__':
    main()
