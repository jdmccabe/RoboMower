"""Finish the owned channel 8 rollback from the verified active test image."""
import json
from pathlib import Path
import struct
import sys

import collector_record_v2_trial as second
import prepare_collector_record_recovery as patch


ROOT, PRIVATE = patch.ROOT, patch.PRIVATE
PLAN = PRIVATE / 'trial-plan.json'
DIAG_SHA = 'd4ce8f4c3f43c5cea21d8baddef032a044fd022f6cc31fd8aec112483279a3cf'
SPECS = {
    'diagnostic': ('cxu-cb74adb22633e8b3.bin', '5720be8a021c2df8c491671038d3dc6ff4e22df4ced391c024578dfe41f1a16e',
                   patch.SOURCE_SHA, DIAG_SHA),
    'restore': ('cxu-e1fca3aad259424d.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb',
                DIAG_SHA, patch.original.BASE_SHA),
}
SOURCES = tuple(sorted(set(second.SOURCES) | {
    'prepare_collector_record_recovery.py', 'test_collector_record_recovery.py', 'collector_record_recovery_trial.py',
    'test_collector_record_recovery_host.py',
}))
require, sha, isolated = second.require, second.sha, second.isolated
APPLY_SHA = '4d577d81e41dd5b23d847372f70fb4fad0837222e0f0885d2d55845dfbb9051a'
OBSERVATION = 'restart-observation-20261106T024555613240Z/result.json'
OBSERVATION_SHA = '08b0482a7c9cef66494f9a27b825059d53f309961f20a52d63be9db1ec3e531d'
TRAILING_SHA = '66b09d013fbd94a7d0272f398568f58ba78fd363361efb85c240c2ff9410d057'


def reviewed():
    prior = second.make_trial()
    prior.preparation()
    runner = prior.adapter()
    kernel = runner.make_kernel({})
    kernel.require_diagnostic('detached')
    claim = json.loads(prior.claim_path('apply').read_text())
    path = Path(claim['run']).resolve(strict=True) / 'result.json'
    require(path.is_relative_to(second.PRIVATE.resolve()), 'Owned apply witness required')
    apply_raw = path.read_bytes()
    observed_raw = (second.PRIVATE / OBSERVATION).read_bytes()
    trailing = (second.PRIVATE / 'record-trailing-padding-native.json').read_bytes()
    require(sha(apply_raw) == APPLY_SHA and sha(observed_raw) == OBSERVATION_SHA and sha(trailing) == TRAILING_SHA,
            'The original apply and padding witnesses differ')
    apply, observed, native = (json.loads(raw) for raw in (apply_raw, observed_raw, trailing))
    require(apply['status'] == 'CHANNEL8_DURABILITY_PHASE_STOPPED_NO_RETRY'
            and apply['error'] == 'RuntimeError: Cached record differs at index 8'
            and apply['mutation_transmission_begun'] and apply['mutation_acknowledged']
            and apply['mutation_reply'] == dict(result=0, body_bytes=0, body_sha256=sha(b''))
            and apply['restart_frame_transmitted'] and len(apply['main_startup_markers']) == 1
            and apply['stable_version_checks'] >= 12 and apply['final_login_level'] == 0,
            'Unexpected corrected apply receipt')
    require(native['padding_offset'] == 83 and native['runtime_contexts_identical'] == 10
            and native['status'] == 'NATIVE_TRAILING_BYTE_83_IGNORED_ON_LOAD_AND_COPIED_FROM_STACK',
            'Trailing-byte layout proof differs')
    require(observed['status'] == 'EXACT_TWO_SWEEPS_AND_RUNTIME_CAPTURED_AFTER_APPLY_STOP'
            and observed['failed_apply_sha256'] == APPLY_SHA and observed['settings_slices'] == 72
            and observed['final_login_level'] == 0 and len(observed['records']) == 12,
            'Complete separate restart observation required')
    original = patch.prior_records()
    intended = prior.transaction.phase_records(original, patch.cas.APPLY)[1]
    for i, item in enumerate(observed['records']):
        raw = bytes.fromhex(item['bytes_hex'])
        require(item['index'] == i and item['sha256'] == sha(raw)
                and patch.fields(raw) == patch.fields(intended[i]), 'Observed record fields differ')
    require([row['padding_sha256'] for row in apply['cache_after_records']]
            == [row['padding_sha256'] for row in apply['before_records']], 'Padding changed during apply')
    for field, expected in (('before_records', original), ('cache_after_records', intended)):
        require(len(apply[field]) == 12 and all(row['matches'] and row['index'] == i
                    and row['sha256'] == sha(second.patch.fields(value)) for i, (row, value) in enumerate(zip(apply[field], expected))),
                'Original cache witness differs')
    flags = observed['slot8_runtime']
    config = flags['5412/7']['decoded']
    profile = patch.cas.profile
    require(flags['5412/11']['decoded'] is False and flags['5412/12']['decoded'] is True
            and flags['5412/19']['decoded']['state']['raw'] == 0
            and (config['msRepeatTime'], config['repeatCycles'], config['numLogFiles']) == profile.TIMING
            and config['enabled'] is True and config['autoStart'] is False and config['removeOldestOutputFile'] is False
            and config['basepathName'] == profile.BASE_PATH.decode('ascii'), 'Active channel must match the idle test profile')
    source = runner.bundle('diagnostic', signed=True)
    require(source['after_sha'] == patch.SOURCE_SHA, 'Exact active image required')
    for blocks in (apply['after_blocks'], observed['diagnostic_blocks']):
        kernel.verifier.check_blocks(blocks, source['target'])
    return apply


async def read_exact(session, expected, record, field, persist, *, alternate=None):
    snap = second.first.snapshot
    output = record[field] = []
    expected = [patch.fields(value) for value in expected]
    observed = []
    for index, spans in enumerate(snap.snapshot.RECORD_CHUNKS):
        parts = []
        for offset, width in spans:
            status, raw = await session.get(snap.snapshot.SETTINGS_READ, struct.pack('<III', patch.cas.profile.GROUP, offset, width))
            parts.append(snap.slice_bytes(status, raw, width))
        value = b''.join(parts)
        fields = patch.fields(value)
        observed.append(fields)
        output.append(dict(index=index, sha256=sha(fields), raw_sha256=sha(value),
                           padding_sha256=sha(patch.padding(value)), matches=fields == expected[index]))
        persist()
        if alternate is None:
            require(fields == expected[index], 'Cached record differs at index ' + str(index))
    matched_alternate = alternate is not None and observed == [patch.fields(value) for value in alternate]
    if matched_alternate:
        for row in output:
            row['matches'] = True
    else:
        require(observed == expected, 'Cached settings match neither approved state')
    if field == 'cache_after_records':
        require([row['padding_sha256'] for row in output]
                == [row['padding_sha256'] for row in record['before_records']], 'Padding changed during the cache operation')
    persist()
    return matched_alternate


class ActiveImageAccess:
    def __init__(self, runner):
        self.previous = runner.access
        self.runner = runner

    def __getattr__(self, name):
        return getattr(self.previous, name)

    async def image_check(self, session, record, field, persist):
        spec = self.runner.bundle('diagnostic', signed=True)
        require(spec['before_sha'] == patch.SOURCE_SHA, 'Exact active source image required for recovery upload')
        await self.runner.make_kernel(record).fingerprint_image(session, spec['before'], record, field, persist)


def make_trial():
    reuse = isolated('collector_record_v2_trial.py', 'owned_record_recovery_adapter')
    reuse.PRIVATE, reuse.PLAN, reuse.DIAG_SHA, reuse.SPECS, reuse.SOURCES = PRIVATE, PLAN, DIAG_SHA, SPECS, SOURCES
    reuse.patch, reuse.read_exact = patch, read_exact

    def source_witness():
        reviewed()
        return OBSERVATION_SHA

    reuse.previous_restore = source_witness
    trial = reuse.make_trial()
    base_adapter, base_receipt, base_phase, base_seal = trial.adapter, trial.phase_receipt, trial.run_phase, trial.seal

    def adapter():
        runner = base_adapter()
        runner.access = ActiveImageAccess(runner)
        return runner

    def receipt(phase):
        return reviewed() if phase == 'apply' else base_receipt(phase)

    def run_phase(phase, runner):
        require(phase == 'rollback', 'This image supports only the owned rollback')
        return base_phase(phase, runner)

    def seal():
        result = base_seal()
        result['source_fingerprint_witness_sha256'] = result.pop('prior_restore_sha256')
        result['initial_apply_sha256'] = APPLY_SHA
        result['trailing_padding_proof_sha256'] = TRAILING_SHA
        result['record_padding_preserved'] = list(patch.PADDING)
        result['scope'] = 'Exact active image, one owned rollback verified after ordinary restart, exact firmware restore. No apply or acquisition.'
        return result

    trial.adapter, trial.phase_receipt, trial.run_phase, trial.seal = adapter, receipt, run_phase, seal
    trial.admit_firmware_restore = lambda records: trial.verify_phase('rollback', records)
    return trial


if __name__ == '__main__':
    if sys.argv[1:] == ['--recovery']:
        reuse = isolated('collector_record_v2_trial.py', 'record_recovery_openocd')
        reuse.PRIVATE, reuse.patch = PRIVATE, patch
        reuse.recover_offline()
    else:
        raise SystemExit(make_trial().main())
