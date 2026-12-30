"""Exercise a standalone Cortex-M4 observer. No device or network access."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import struct
import tempfile

from check_wheel_sync import ROOT, SAMPLE, STACK, build

FRAME = struct.Struct('<4I3i2I5i')
UNKNOWN, STREAM, TIME, SIGNAL, ACCURACY, MOVING, FAULT, BOUNDARY, INTERLOCK, CONFLICT, ATTITUDE = (
    1 << i for i in range(11))


def check(arm, frames):
    assert len(frames) == 3
    arm.mem_write(SAMPLE, b''.join(FRAME.pack(*f) for f in frames))
    # No writes permitted except balanced local stack use.
    return arm.call('rml_fix_issues', SAMPLE, frames[-1][2])


def synthetic(arm):
    for start in (0, 2**32 - 650):
        clean = [[1, i, (start + 500*i) % 2**32, 511, 0, 0, heading,
                  30, 20, 0, 0, 0, 0, 0] for i, heading in enumerate([3599, 0, 1])]
        assert check(arm, clean) == 0
        assert arm.call('rml_fix_issues', SAMPLE, (clean[-1][2]+251) % 2**32) == TIME
        assert arm.call('rml_fix_issues', SAMPLE, (clean[-1][2]-1) % 2**32) == TIME
        for index in range(3):
            for bit, reason in enumerate([SIGNAL]*4+[TIME, UNKNOWN, BOUNDARY, INTERLOCK, UNKNOWN]):
                rows = [f[:] for f in clean]
                rows[index][3] ^= 1 << bit
                assert check(arm, rows) == reason
            for field, value, reason in [
                (0, 2, STREAM), (1, 8, STREAM), (2, clean[(index+1)%3][2], TIME),
                (3, 1023, UNKNOWN), (4, 61, CONFLICT), (5, -61, CONFLICT),
                (6, 45, CONFLICT), (6, -3601, ACCURACY), (7, 0, ACCURACY),
                (7, 51, ACCURACY), (8, 31, ACCURACY), (9, -1, MOVING),
                (10, 1, MOVING), (11, 161, FAULT), (11, 10, FAULT), (11, 15, FAULT),
                (12, 722, ATTITUDE), (13, -301, ATTITUDE), (12, -2**31, ATTITUDE)]:
                rows = [f[:] for f in clean]
                rows[index][field] = value
                assert check(arm, rows) == reason, (index, field, value)
        for xy in [(-31, 31), (-2**31, 2**31-1)]:
            rows = [f[:] for f in clean]
            rows[0][4], rows[2][4] = xy
            assert check(arm, rows) == CONFLICT
        rows = [f[:] for f in clean]
        rows[1][4:6] = [45, 45]
        assert check(arm, rows) == CONFLICT
        # A common bias cannot be disproved by mutual agreement.
        for row in clean:
            row[4] += 170
        assert check(arm, clean) == 0
    assert arm.call('rml_fix_issues', 0, 0) == UNKNOWN


def sample(row):
    cycle, payload = row
    d = json.loads(payload)
    assert d['complete'] is True and d['cycle'] == cycle
    r = d['readings']
    p = r['position']
    flags = 256
    for bit, name in enumerate(('ready', 'reliable', 'trusted', 'sensor_ok')):
        if r[name]['value'] == 1:
            flags |= 1 << bit
    # Never assign source-time, wheel, boundary or safety flags to survey rows.
    return (1, cycle, d['ms_raw'], flags, p['x_mm'], p['y_mm'], p['heading_tenths'],
            p['accuracy_xy_mm'], p['accuracy_heading_tenths'], r['motion']['speed_mm_s'],
            r['blade']['measured_rpm'], r['error']['value'],
            r['orientation']['pitch_tenths'], r['orientation']['roll_tenths'])


def archive(arm, path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        (device,), = db.execute('SELECT device FROM collector_devices')
        for name, start, end, first, last in [
            ('border', '2026-12-28T09:00', '2026-12-28T09:04', 61, 101),
            ('lift', '2026-12-28T21:46', '2026-12-28T21:47', 6748, 6766),
            ('inverted', '2026-12-29T16:32', '2026-12-29T16:33', 1, 21),
            ('stationary', '2026-12-30T17:30', '2026-12-30T17:36', 33876, 34007)]:
            rows = db.execute('''SELECT device, boot, reset, epoch, cycle, payload
                FROM collector_samples WHERE device=? AND received_at>=? AND received_at<?
                AND cycle BETWEEN ? AND ? ORDER BY cycle LIMIT 133''',
                              (device, start, end, first, last)).fetchall()
            assert len({row[:4] for row in rows}) == 1
            assert [r[4] for r in rows] == list(range(first, last+1))
            samples = [sample(row[4:]) for row in rows]
            missing = UNKNOWN | TIME | BOUNDARY | INTERLOCK | ACCURACY
            if name == 'border':
                assert [s[9] for s in samples[1:4]] == [325, 104, 300]
                assert [s[7] for s in samples[1:4]] == [100000, 100031, 105060]
                assert samples[-1][11] == 161 and samples[-1][2]-samples[3][2] == 95202
                expected = {missing | SIGNAL | MOVING: 4, missing | SIGNAL: 34,
                            missing | SIGNAL | FAULT: 1}
            elif name == 'lift':
                assert [s[11] for s in samples[4:7]] == [15, 0, 15]
                assert samples[5][12] == 722
                expected = {missing | SIGNAL | FAULT | ATTITUDE: 10,
                            missing | SIGNAL | FAULT: 3, missing | SIGNAL: 1, missing: 3}
            elif name == 'inverted':
                assert samples[0][12] == 811 and samples[1][12] == -12
                assert [s[11] for s in samples] == [10]*15+[0]*6
                expected = {missing | SIGNAL | FAULT | ATTITUDE: 1,
                            missing | SIGNAL | FAULT: 14, missing | SIGNAL: 2, missing: 2}
            else:
                assert all(s[7:9] == (61, 90) for s in samples)
                expected = {missing: 130}
            results = [check(arm, samples[i:i+3]) for i in range(len(samples)-2)]
            for i, mask in enumerate(results):
                window = samples[i:i+3]
                assert bool(mask & FAULT) == any(s[11] for s in window)
                assert bool(mask & ATTITUDE) == any(max(abs(s[12]), abs(s[13])) > 300 for s in window)
            outcomes = Counter(results)
            assert outcomes == expected, (name, outcomes)
            print(name, dict(outcomes))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain', type=Path, required=True)
    parser.add_argument('--archive', type=Path, help='Optional local receipt database for dated replay')
    args = parser.parse_args()
    private = ROOT.parent/'private'
    with tempfile.TemporaryDirectory(dir=private if private.is_dir() else None) as tmp:
        arm = build(Path(tmp), args.toolchain.resolve(), source='fix_watch.c', entry='rml_fix_issues')
        synthetic(arm)
        print(dict(synthetic=arm.calls, code_bytes=len(arm.text), stack_bytes=STACK-arm.stack_low))
        if args.archive:
            archive(arm, args.archive)
