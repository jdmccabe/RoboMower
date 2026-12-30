"""Offline provenance and Cortex-M4 replay. Does not open a radio or write to a device."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile

from check_wheel_sync import FRAME, OUT, ROOT, SAMPLE, STACK, build

START = '169ce00d92ee8838ee1a5370460102c41723808f2046846e245e711f7d8625f4'
NATIVE = 'ec94f821f22655486646fea398dafb1627bc122f1624316e3c1be5479fc6d175'
GATES = ['StopButton.IsActivated'] + ['SafetySupervisor.Get'+name for name in
         ('SafeGates', 'WheelGateStatus', 'BladeGateStatus', 'WheelTwoSeparateActionsStatus',
          'BladeTwoSeparateActionsStatus')]
MOTION = ('wheel_left_speed', 'imu_orientation', 'wheel_right_speed', 'odometry_pose')
PRIVATE = ROOT.parent/'private'
APP = ROOT.parents[1]/'app/private'


def schema(name, digest):
    raw = (ROOT.parent/name).read_bytes()
    assert sha256(raw).hexdigest() == digest
    data = json.loads(raw)
    assert data['version'] == '40.16_Main-App-P21NA_112.3'
    return data


def audit(specs, digest):
    model = (PRIVATE/'main-p21na-112-3-model.json').read_bytes()
    assert sha256(model).hexdigest() == digest
    methods = json.loads(model)['body']['methods']
    for spec in specs:
        method, = [m for m in methods if m['family']+'.'+m['command'] == spec['name']]
        assert 'IAUTHENTICAITON_LEVEL_NONE' in method['loginLevels']
        codes = {item['key']: item['value'] for item in method['protocol']}
        assert spec['operation'] == [int(codes['msgType']), int(codes['subCmd'])]
        assert [f['name'] for f in method['outParams']] == [f[0] for f in spec['outputs']]


def observe(arm, data):
    arm.mem_write(SAMPLE, bytes(data))
    return arm.call('rml_gate_observation', SAMPLE, len(data))


def synthetic(arm, specs):
    names = [f[0] for spec in specs for f in spec['outputs']]
    assert len(names) == 45 and all(f[1:3] == ['bool', 1] for spec in specs for f in spec['outputs'])
    clean = [0]+[1]*4+[0]*40
    assert observe(arm, clean) == 1  # no independent clearance, even here
    assert observe(arm, clean[:-1]) == observe(arm, clean+[0]) == 3
    assert arm.call('rml_gate_observation', 0, 45) == 3
    for i, name in enumerate(names):
        flags = clean.copy()
        flags[i] = 2
        assert observe(arm, flags) == 3
        flags[i] = 1-clean[i]
        result = observe(arm, flags)
        assert result & 1
        if i == 1 or 5 <= i < 19:
            assert result & 256
        if i == 2 or 19 <= i < 37:
            assert result & 512
        if i >= 37 and name != 'active':
            assert result == 4097
        else:
            bit = {'isActivated':4, 'stopButtonActive':4, 'twoSeparateActionsNeeded':8,
                   'active':8, 'lifted':16, 'upsideDown':32, 'tilted':32, 'collision':64,
                   'outsideBoundary':128, 'tiltSensorFailure':1024, 'collisionSensorFailure':1024}.get(name)
            if bit:
                assert result & bit, name
    assert observe(arm, clean) == 1


def fields(query, spec):
    assert query['name'] == spec['name'] and query['operation'] == spec['operation']
    assert query['result'] == 0
    names = [f[0] for f in spec['outputs']]
    assert set(query['values']) == set(names)
    return [query['values'][key]['value'] for key in names]


def gates(arm, specs, serial, version):
    for tag, expected in [('original', 781), ('after-pin', 781), ('success', 513)]:
        path = PRIVATE/'manual-lockup-20261124-01'/('start-state-'+tag+'.json')
        doc = json.loads(path.read_bytes())
        assert doc['status'] == 'PUBLIC_START_REQUIREMENTS_CAPTURED' and doc['identity_verified'] is True
        assert doc['identity']['serial_number'] == serial and doc['identity']['version'] == version
        assert doc['schema_sha256'] == START
        values = []
        for spec in specs:
            query, = [q for q in doc['queries'] if q['name'] == spec['name']]
            values.extend(fields(query, spec))
        assert all(type(v) is bool for v in values)
        mask = observe(arm, values)
        assert mask == expected, (tag, mask)
        print(tag, mask)


def motion(arm, specs, serial):
    # Check only the historical sessions. Never combine them with gate reports.
    count = Counter()
    for path in (APP/'telemetry').glob('wheel-sync-*.json'):
        doc = json.loads(path.read_bytes())
        if doc['status'] != 'captured' or not doc['started'].startswith('2026-12-28'):
            continue
        assert doc['closed'] is True and doc['identity_verified'] is True and doc['serial'] == serial
        rows = []
        previous = None
        for frame, queries in zip(doc['frames'], doc['queries'], strict=True):
            assert set(queries) == set(MOTION)
            for key, spec in specs.items():
                q = queries[key]
                assert q['key'] == key and q['arguments_hex'] == spec['arguments_hex']
                fields(q, spec)
            def value(key, field):
                return queries[key]['values'][field]['value']
            assert frame['pose_ticks'] == value('odometry_pose','time')
            assert frame['imu_ms'] == value('imu_orientation','time')
            assert frame['yaw_tenths'] == value('imu_orientation','yaw')
            assert frame['left'] == value('wheel_left_speed','speed') == 0
            assert frame['right'] == value('wheel_right_speed','speed') == 0
            if frame['session'] != previous:
                rows.clear()
            elif previous is not None:
                assert frame['index'] == prior_index+1
                assert frame['pose_ticks'] > prior_pose
                assert 0 < (frame['imu_ms']-prior_imu) % 65536 < 32768
                count['clock_pairs'] += 1
                if frame['imu_ms'] < prior_imu:
                    count['imu_wraps'] += 1
            prior_pose, prior_imu, prior_index = frame['pose_ticks'], frame['imu_ms'], frame['index']
            previous = frame['session']
            count['frames'] += 1
            # No wheel acquisition clocks. Even granting valid sensor data
            # (bits 1 and 2), bit 0 must remain absent. Do not use receipt_ms.
            rows.append(FRAME.pack(1,frame['index'],frame['imu_ms'],0,0,6,
                                   frame['yaw_tenths'],frame['left'],frame['right'],frame['imu_ms']))
            if len(rows) >= 3:
                arm.mem_write(SAMPLE, b''.join(rows[-3:]))
                assert arm.call('rml_align_motion', SAMPLE, OUT) == 1
                count['unsynchronized'] += 1
    assert count == {'frames':272, 'unsynchronized':256, 'clock_pairs':264, 'imu_wraps':1}, count
    print(dict(count))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain', type=Path, required=True)
    parser.add_argument('--saved', action='store_true', help='Check matching local model and private captures')
    args = parser.parse_args()
    start = schema('start_requirements_schema.json', START)
    native = schema('native_telemetry_schema.json', NATIVE)
    assert start['metadata_sha256'] == native['metadata_sha256']
    gs = [next(s for s in start['methods'] if s['name'] == name) for name in GATES]
    ms = {s['key']:s for s in native['sample'] if s['key'] in MOTION}
    assert [ms[k]['arguments_hex'] for k in MOTION] == ['01','00','00','']
    with tempfile.TemporaryDirectory(dir=PRIVATE if PRIVATE.is_dir() else None) as tmp:
        tools = args.toolchain.resolve()
        arm = build(Path(tmp), tools, source='fix_watch.c', entry='rml_fix_issues')
        synthetic(arm, gs)
        print(dict(cases=arm.calls, code_bytes=len(arm.text), stack_bytes=STACK-arm.stack_low,
                   text_sha256=sha256(arm.text).hexdigest()))
        if args.saved:
            audit(gs+list(ms.values()), start['metadata_sha256'])
            with closing(sqlite3.connect((APP/'onboard/received.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
                (serial,), = db.execute('SELECT serial FROM collector_devices')
            gates(arm, gs, serial, start['version'])
            motion(build(Path(tmp), tools), ms, serial)
