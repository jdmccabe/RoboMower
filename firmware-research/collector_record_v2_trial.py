"""Guarded durability trial for the corrected native cache layout."""
from contextlib import asynccontextmanager
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

import collector_record_trial as first
import prepare_collector_record_v2 as patch
import restore_collector_record_preflight as restored


ROOT, PRIVATE = patch.ROOT, patch.PRIVATE
PLAN = PRIVATE / 'trial-plan.json'
DIAG_SHA = '05e3c096845a882ae920b1e63abdd1531071fdbfb78fa4e6a44f92820fcb3865'
SPECS = {
    'diagnostic': ('cxu-3a19b0eb9fb93d5e.bin', '4349f90b123640c376b2ba74ab76ea5aea29479a420cc72a4229c47d0dcabdac',
                   patch.original.BASE_SHA, DIAG_SHA),
    'restore': ('cxu-9a8b42c38b4a8a05.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb',
                DIAG_SHA, patch.original.BASE_SHA),
}
SOURCES = tuple(sorted(set(first.SOURCES) | {
    'prepare_collector_record_v2.py', 'test_collector_record_v2.py', 'collector_record_v2_trial.py',
    'test_collector_record_v2_host.py', 'restore_collector_record_preflight.py',
}))
require, sha, isolated = first.require, first.sha, first.isolated


async def read_exact(session, expected, record, field, persist, *, alternate=None):
    snapshot = first.snapshot.snapshot
    evidence = record[field] = []
    observed = []
    wanted = [patch.fields(value) for value in expected]
    for index, chunks in enumerate(snapshot.RECORD_CHUNKS):
        parts = []
        for offset, width in chunks:
            result, raw = await session.get(snapshot.SETTINGS_READ, struct.pack('<III', patch.cas.profile.GROUP, offset, width))
            parts.append(first.snapshot.slice_bytes(result, raw, width))
        value = b''.join(parts)
        decoded = patch.fields(value)
        observed.append(decoded)
        evidence.append(dict(index=index, sha256=sha(decoded), raw_sha256=sha(value),
                             padding_sha256=sha(value[1:4]), matches=decoded == wanted[index]))
        persist()
        if alternate is None:
            require(decoded == wanted[index], 'Cached record differs at index ' + str(index))
    matched_alternate = alternate is not None and observed == [patch.fields(value) for value in alternate]
    if matched_alternate:
        for item in evidence:
            item['matches'] = True
    else:
        require(observed == wanted, 'Cached settings match neither approved state')
    if field == 'cache_after_records':
        require([item['padding_sha256'] for item in evidence]
                == [item['padding_sha256'] for item in record['before_records']], 'Padding changed during the cache operation')
    persist()
    return matched_alternate


def observe_mutation_reply(session, record, persist):
    previous = session.get

    async def get(operation, payload=b''):
        result, raw = await previous(operation, payload)
        if operation == patch.OP:
            record['mutation_reply'] = dict(result=result, body_bytes=len(raw), body_sha256=sha(raw))
            persist()
        return result, raw

    session.get = get


def transaction():
    instance = isolated('collector_record_transaction.py', 'corrected_record_transaction')
    link = instance.link

    @asynccontextmanager
    async def observed_link(record, persist):
        async with link(record, persist) as session:
            observe_mutation_reply(session, record, persist)
            yield session

    instance.link, instance.read_exact = observed_link, read_exact
    return instance


def previous_restore():
    require(json.loads(restored.REVIEW.read_bytes()) == restored.reviewed(), 'Prior record recovery review differs')
    runner = first.adapter()
    run = Path(json.loads(runner.claim('restore').read_text())['run']).resolve(strict=True)
    raw = (run / 'result.json').read_bytes()
    proof = json.loads((ROOT.parent / 'docs/verification/native-collector-channel8-durability-2026-11-05.json').read_text())
    require(sha(raw) == proof['first_live']['restore']['result_sha256'], 'Latest exact restore witness differs')
    r = json.loads(raw)
    spec = runner.make_kernel(r).owned(run, r)
    require(spec['after_sha'] == patch.original.BASE_SHA and r['final_login_level'] == '00'
            and r['stage_retirement_acknowledged'] and r['full_image_verified_by_block_fingerprints'],
            'Latest baseline restore proof is incomplete')
    return sha(raw)


def verify_phase(trial, phase, records):
    r = trial.phase_receipt(phase)
    before, after = trial.transaction.phase_records(records, trial.PHASES[phase])
    already_original = (phase == 'rollback' and r.get('recovery') is True
                        and r.get('already_original_before_recovery') is True and not r.get('mutation_transmission_begun'))
    acknowledged = r.get('mutation_acknowledged') is True and r.get('mutation_reply') == dict(
        result=0, body_bytes=0, body_sha256=sha(b''))
    require(r['status'] == trial.SUCCESS and (acknowledged or already_original)
            and r['restart_frame_transmitted'] is True and r['final_login_level'] == 0
            and r['operator_pin_requests_sent'] == 0 and r['runtime_after']['used'] is (phase == 'apply'),
            'Durable settings phase is incomplete')
    if already_original:
        before = after
    for field, expected in (('before_records', before), ('cache_after_records', after), ('durable_after_records', after)):
        require(len(r[field]) == 12 and all(item['index'] == index and item['matches'] is True
                    and item['sha256'] == sha(patch.fields(value)) for index, (item, value) in enumerate(zip(r[field], expected))),
                'Exact 12-record settings field proof differs')
    require([item['padding_sha256'] for item in r['cache_after_records']]
            == [item['padding_sha256'] for item in r['before_records']], 'Padding changed during the cache operation')
    runner = trial.adapter()
    spec = runner.bundle('diagnostic', signed=True)
    for field in ('before_blocks', 'after_blocks'):
        runner.make_kernel({}).verifier.check_blocks(r[field], spec['target'])
    return r


def make_trial():
    trial = isolated('collector_record_trial.py', 'corrected_record_trial')
    trial.PRIVATE, trial.PLAN, trial.DIAG_SHA, trial.SPECS, trial.SOURCES = PRIVATE, PLAN, DIAG_SHA, SPECS, SOURCES
    trial.patch, trial.previous_restore, trial.transaction = patch, previous_restore, transaction()
    trial.verify_phase = lambda phase, records: verify_phase(trial, phase, records)
    sealed_data = trial.seal

    def seal():
        data = sealed_data()
        proof = (PRIVATE / 'corrected-host.txt').read_bytes()
        text = proof.decode().replace('\r\n', '\n')
        require('Ran 3 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Corrected host checks incomplete')
        data['proof_sha256']['corrected-host.txt'] = sha(proof)
        data['prior_padding_recovery_sha256'] = sha(restored.REVIEW.read_bytes())
        data['record_padding_preserved'] = [1, 2, 3]
        data['native_cache_extent'] = patch.cache_extent(patch.original.BASELINE.read_bytes())
        return data

    trial.seal = seal
    return trial


def recover_offline():
    worker = isolated('collector_settings_snapshot_trial.py', 'corrected_record_recovery')
    records = patch.prior_records()
    worker.PRIVATE = PRIVATE
    worker.snapshot = SimpleNamespace(original=patch.original, build=lambda baseline: patch.build(baseline, records))
    worker.recover_offline()
    print('CORRECTED_RECORD_PAIR_RECOVERY_PASSED_OFFLINE')


if __name__ == '__main__':
    if sys.argv[1:] == ['--recovery']:
        recover_offline()
    else:
        raise SystemExit(make_trial().main())
