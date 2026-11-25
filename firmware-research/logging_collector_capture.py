"""Decode the fixed logger's saved bytes without inventing missing samples.

Transport must separately verify mower identity, the installed image and the
closed file's bytes. Source clocks stay raw until a live calibration qualifies
their absolute time. This decoder never assigns terrain or cutting credit.
"""
from hashlib import sha256
import struct

import decode_collector_capture as native
import logging_collector_profile as profile

EXPECTED = {(int(c['msgType']), int(c['subCmd'])): len(bytes.fromhex(c['expectedRsp']))
            for c in profile.commands()}


def decode(raw):
    decoded = native.log_records(raw, native.model())
    nodes = decoded['nodes']
    native.require(len(nodes) == 1 and (nodes[0]['name'], nodes[0]['type'], nodes[0]['swVersionString'])
                   == ('Main', 40, native.VERSION), 'One exact Main logger node required')
    rows, issues = [], []
    for record in decoded['recordings']:
        found, values, problems, receipt = set(), {}, [], None
        for response in record['responses']:
            op = tuple(response['operation'])
            if op not in EXPECTED:
                problems.append(dict(kind='unexpected_command', operation=list(op)))
                continue
            if op in found:
                problems.append(dict(kind='duplicate_command', operation=list(op)))
                continue
            found.add(op)
            data = bytes.fromhex(response['raw_hex'])
            if len(data) != EXPECTED[op]:
                problems.append(dict(kind='response_width', operation=list(op), bytes=len(data)))
                continue
            if op == profile.CONTROL:
                try:
                    receipt = profile.receipt(data)
                except ValueError as error:
                    problems.append(dict(kind='maintenance_decode', detail=str(error)))
                continue
            fields = response.get('fields')
            if fields is None:
                problems.append(dict(kind='sensor_decode', operation=list(op), detail=response.get('decode_limit')))
                continue
            if op[0] == 5318 and fields.get('motor', {}).get('raw') != 0:
                problems.append(dict(kind='unexpected_blade_motor', operation=list(op)))
                continue
            values[response['method']] = fields
        missing = sorted(set(EXPECTED) - found)
        problems.extend(dict(kind='missing_command', operation=list(op)) for op in missing)
        row = dict(index=record['record_index'], source_st_raw=record['st_raw'], source_ms_raw=record['ms_raw'],
                   native_sc_raw=record['sc_raw'], values=values, maintenance=receipt,
                   complete=not problems, problems=problems)
        if receipt is not None:
            row['boot_identity'] = [receipt['application_restarts'], receipt['counter_reset_time_raw']]
            row['cycle'] = receipt['collector_cycle']
        else:
            row['boot_identity'] = row['cycle'] = None
            if not any(p['operation'] == list(profile.CONTROL) for p in problems if 'operation' in p):
                row['problems'].append(dict(kind='missing_boot_cycle_identity'))
                row['complete'] = False
        rows.append(row)
        issues.extend(dict(sample=row['index'], **problem) for problem in row['problems'])
    gaps, steps = [], []
    for left, right in zip(rows, rows[1:]):
        at = right['index']
        if left['boot_identity'] is None or right['boot_identity'] is None:
            gaps.append(dict(sample=at, kind='continuity_unknown_without_boot_identity'))
            continue
        if left['boot_identity'] != right['boot_identity']:
            gaps.append(dict(sample=at, kind='boot_changed'))
            continue
        step, cycles = right['source_ms_raw'] - left['source_ms_raw'], right['cycle'] - left['cycle']
        if step > 0:
            steps.append(step)
        if cycles != 1:
            gaps.append(dict(sample=at, kind='native_cycle_gap_or_repeat', cycle_step=cycles))
        if step <= 0 or step > 7500:
            gaps.append(dict(sample=at, kind='native_clock_gap_or_reset', raw_ms_step=step))
    return dict(schema='robomower-native-collector-v1', compressed_bytes=len(raw), sha256=sha256(raw).hexdigest(),
                samples=rows, problems=issues, gaps=gaps,
                summary=dict(samples=len(rows), complete_samples=sum(r['complete'] for r in rows),
                             continuity_verified=bool(rows) and not issues and not gaps,
                             minimum_raw_ms_step=min(steps, default=None), maximum_raw_ms_step=max(steps, default=None),
                             absolute_time_qualified=False, field_mowing_verified=False,
                             terrain_qualified=False, cutting_credit=False))


def join(segments):
    """Report cross-file continuity, including duplicate delivery and gaps.

    A conflicting native sample identity is retained as an explicit problem.
    No source record or missing interval is filled in.
    """
    by_id, unknown, conflicts = {}, [], []
    for segment in segments:
        for row in segment['samples']:
            if row['boot_identity'] is None:
                unknown.append(row)
                continue
            key = (*row['boot_identity'], row['cycle'])
            if key in by_id and {k: v for k, v in by_id[key].items() if k != 'index'} != {k: v for k, v in row.items() if k != 'index'}:
                conflicts.append(dict(boot_identity=row['boot_identity'], cycle=row['cycle']))
            by_id.setdefault(key, row)
    return dict(unique_identified_samples=len(by_id), samples_without_identity=len(unknown),
                conflicting_sample_identities=conflicts, segment_count=len(segments),
                complete=False, reason='Cross-file clock and cadence reconciliation is required before run acceptance.')
