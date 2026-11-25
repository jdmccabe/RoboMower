"""One signed channel 8 settings durability trial with exact firmware restore."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import collector_capacity_trial as capacity
import collector_record_transaction as transaction
import collector_settings_snapshot_trial as snapshot
import prepare_collector_record_trial as patch


ROOT, PRIVATE = patch.ROOT, patch.PRIVATE
PLAN = PRIVATE / 'trial-plan.json'
DIAG_SHA = '1407805cd8e2cec7deb141f5e90c7740e051c5715932775f75f75ad8d88435b7'
SPECS = {
    'diagnostic': ('cxu-5289173a6c851c5b.bin', '518d820e5e20b33ba68e1280057643d0918e268eeb4860e89ff7d5c9d4d295cb',
                   patch.original.BASE_SHA, DIAG_SHA),
    'restore': ('cxu-5e3e38fc6e314f97.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb',
                DIAG_SHA, patch.original.BASE_SHA),
}
PHASES = {'apply': patch.cas.APPLY, 'rollback': patch.cas.RESTORE}
SOURCES = tuple(sorted(set(capacity.SOURCES) | {
    'continue_collector_capacity_trial.py', 'finish_collector_read_trial.py',
    'prepare_collector_record_cas.py', 'test_collector_record_cas.py', 'prepare_collector_record_trial.py',
    'test_collector_record_trial.py', 'collector_record_trial.py', 'collector_record_transaction.py',
    'test_collector_record_transaction.py',
}))
require, sha, save = snapshot.require, snapshot.sha, snapshot.save
isolated = snapshot.prior.old.isolated
SUCCESS = 'CHANNEL8_EXACT_RECORD_PERSISTED_AFTER_ORDINARY_RESTART'


def adapter():
    reuse = isolated('collector_settings_snapshot_trial.py', 'record_trial_adapter')
    reuse.PRIVATE, reuse.PLAN, reuse.DIAG_SHA, reuse.SPECS = PRIVATE, PLAN, DIAG_SHA, SPECS
    reuse.snapshot, reuse.preparation = patch, preparation
    # Reuse the now live-verified local-operator policy while preserving
    # separate claims, exact image bytes and power checks for this candidate.
    policy = isolated('continue_collector_capacity_trial.py', 'record_trial_local_operator_policy')
    policy.trial = SimpleNamespace(reuse_trial=lambda: reuse, isolated=isolated, sha=sha)
    policy.PLAN = PLAN
    return policy.adapter()


def previous_restore():
    capacity.preparation()
    prior = capacity.reuse_trial().adapter()
    run = Path(json.loads(prior.claim('restore').read_text())['run'])
    raw = (run / 'result.json').read_bytes()
    public = json.loads((ROOT.parent / 'docs/verification/native-collector-capacity-2026-11-05.json').read_text())
    require(sha(raw) == public['live']['restore']['result_sha256'], 'Last physical restore receipt differs')
    r = json.loads(raw)
    spec = prior.make_kernel(r).owned(run, r)
    require(spec['after_sha'] == patch.original.BASE_SHA and r['final_login_level'] == '00'
            and r['stage_retirement_acknowledged'] and r['full_image_verified_by_block_fingerprints'],
            'Last physical baseline restore is incomplete')
    return sha(raw)


def seal():
    last_restore = previous_restore()
    evidence = {}
    for name, tests in (('native.txt', 16), ('transaction-host.txt', 6)):
        raw = (PRIVATE / name).read_bytes()
        text = raw.decode().replace('\r\n', '\n')
        require(f'Ran {tests} tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Passing test evidence required')
        evidence[name] = sha(raw)
    path = PRIVATE / 'recovery'
    result = json.loads((path / 'result.json').read_text())
    prep = json.loads((path / 'preparation.json').read_text())
    require(result['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED' and result['cases'] == 15
            and result['hardware_access'] is False and result['native_exit_code'] == 0
            and result['preparation_sha256'] == sha((path / 'preparation.json').read_bytes())
            and result['log_sha256'] == sha((path / 'openocd.log').read_bytes()), 'Recovery result differs')
    for directory, artifacts in ((ROOT, prep['sources']), (path, prep['generated'])):
        for name, digest in artifacts.items():
            require(sha((directory / name).read_bytes()) == digest, 'Recovery artifact differs: ' + name)
    require(sha((path / 'fixtures/candidate-candidate.bin').read_bytes()) == DIAG_SHA
            and sha((path / 'baseline-full.bin').read_bytes()) == patch.original.BASE_SHA, 'Recovery image differs')
    for name in ('recovery/result.json', 'recovery/preparation.json', 'recovery/openocd.log', 'packages/manifest.json'):
        evidence[name] = sha((PRIVATE / name).read_bytes())
    runner = adapter()
    for mode in SPECS:
        runner.bundle(mode)
    return dict(status='FIXED_CHANNEL8_DURABILITY_TRIAL_OFFLINE_QUALIFIED', prior_restore_sha256=last_restore,
                baseline_sha256=patch.original.BASE_SHA, diagnostic_sha256=DIAG_SHA, minimum_battery_percent=25,
                proof_sha256=evidence, sources={name: sha((ROOT / name).read_bytes()) for name in SOURCES},
                scope='One fixed channel 8 cache apply and rollback, both verified after ordinary restart. Exact firmware restore. No command file or acquisition.')


def preparation():
    require(json.loads(PLAN.read_text()) == seal(), 'Record trial source or proof seal differs')


def claim_path(phase):
    return PRIVATE / (phase + '-record-attempt.json')


def phase_receipt(phase):
    claim = json.loads(claim_path(phase).read_text())
    run = Path(claim['run']).resolve(strict=True)
    require(run.is_relative_to(PRIVATE.resolve()), 'Owned settings phase required')
    r = json.loads((run / 'result.json').read_text())
    require(r['phase'] == phase and r['plan_sha256'] == sha(PLAN.read_bytes()), 'Settings phase witness differs')
    return r


def verify_phase(phase, records):
    r = phase_receipt(phase)
    before, after = transaction.phase_records(records, PHASES[phase])
    already_original = (phase == 'rollback' and r.get('recovery') is True
                        and r.get('already_original_before_recovery') is True and not r.get('mutation_transmission_begun'))
    require(r['status'] == SUCCESS and (r.get('mutation_acknowledged') is True or already_original)
            and r['restart_frame_transmitted'] is True
            and r['final_login_level'] == 0 and r['operator_pin_requests_sent'] == 0
            and r['runtime_after']['used'] is (phase == 'apply'), 'Durable settings phase is incomplete')
    if already_original:
        before = after
    for field, expected in (('before_records', before), ('cache_after_records', after), ('durable_after_records', after)):
        require(r[field] == [dict(index=index, sha256=sha(value), matches=True) for index, value in enumerate(expected)],
                'Exact 12-record phase proof differs')
    runner = adapter()
    spec = runner.bundle('diagnostic', signed=True)
    kernel = runner.make_kernel({})
    for field in ('before_blocks', 'after_blocks'):
        kernel.verifier.check_blocks(r[field], spec['target'])
    return r


def admit_firmware_restore(records):
    if claim_path('apply').exists() and phase_receipt('apply').get('mutation_transmission_begun') is True:
        verify_phase('rollback', records)


def run_phase(phase, runner):
    records = patch.prior_records()
    recovery = False
    if phase == 'rollback':
        apply = phase_receipt('apply')
        require(apply.get('mutation_transmission_begun') is True, 'No channel 8 apply reached transmission')
        recovery = apply['status'] != SUCCESS
        if not recovery:
            verify_phase('apply', records)
    require(not runner.claim('restore').exists(), 'A firmware restore has already been attempted')
    require(not claim_path(phase).exists(), 'Prior record phase requires review')
    runner.make_kernel({}).require_diagnostic('detached')
    runner.old.accepted.no_debugger()
    runner.old.accepted.startup.pico_absent()
    run = PRIVATE / (phase + '-record-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    with claim_path(phase).open('x') as out:
        json.dump(dict(run=str(run), scope='One cache mutation and one ordinary restart; never replay'), out)
    record = dict(status='FIXED_CHANNEL8_RECORD_PHASE_PREPARED', phase=phase,
                  plan_sha256=sha(PLAN.read_bytes()), operator_pin_requests_sent=0, recovery=recovery)
    save(run / 'result.json', record)
    print('RUN_DIRECTORY=' + str(run), flush=True)
    try:
        asyncio.run(transaction.execute(run, record, runner, records, PHASES[phase], recovery=recovery))
        code = 0
    except Exception as error:
        record.update(status='CHANNEL8_DURABILITY_PHASE_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
        code = 1
    save(run / 'result.json', record)
    print(record['status'], flush=True)
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    for name in ('seal', 'sign', 'upload'):
        action.add_argument('--' + name, action='store_true')
    action.add_argument('--image', choices=tuple(SPECS))
    action.add_argument('--record', choices=tuple(PHASES))
    for flag in ('owner-ready', 'assembled-safe-space', 'pico-detached'):
        parser.add_argument('--' + flag, action='store_true')
    args = parser.parse_args(argv)
    if args.seal:
        evidence = seal()
        with PLAN.open('x') as out:
            json.dump(evidence, out, indent=2)
        print(evidence['status'])
    elif args.sign:
        adapter().sign()
    elif args.upload or args.image or args.record:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Current owner STOP, safe-space and detached Pico required for the settings test')
        preparation()
        runner = adapter()
        if args.record:
            return run_phase(args.record, runner)
        if args.image == 'restore':
            admit_firmware_restore(patch.prior_records())
        command = ['--upload'] if args.upload else ['--execute', '--mode', args.image]
        return runner.main(command + ['--owner-ready', '--assembled-safe-space', '--pico-detached'])
    else:
        print('OFFLINE_CHANNEL8_SETTINGS_TRIAL_NO_HARDWARE_ACCESS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
