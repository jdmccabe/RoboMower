"""One signed finite recording and exact restore. Offline by default."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
from types import SimpleNamespace

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

import collector_acquisition as capture
import collector_record_recovery_trial as prior
import prepare_collector_recording_workers as workers


patch = workers.patch
ROOT, PRIVATE = workers.ROOT, patch.PRIVATE
PLAN = PRIVATE / 'trial-plan.json'
BASE = patch.original.BASE_SHA
IMAGE = 'dd903149a6a2b224ffa136bfe5df94d358aadaaa8dced367b5ad264e875e7c73'
SPECS = {
    'diagnostic': ('cxu-3e906c259b50a90e.bin', '9e7964e9d0327a00afae41533f977f2a7eb83dcaef667fcab5314b40e574b0b5', BASE, IMAGE),
    'restore': ('cxu-f0d60cbd9a6ca45d.bin', '792d5795bdf6bf075c172477070eea37380d8aad2e0cfeaa0969841f8f08a8ad', IMAGE, BASE),
}
SOURCES = tuple(sorted(set(prior.SOURCES) | {
    'collector_acquisition.py', 'collector_recording_trial.py', 'collector_recording_recovery.py',
    'collector_read_recovery.py', 'prepare_collector_recording.py', 'prepare_collector_recording_workers.py',
    'test_collector_recording.py', 'test_collector_acquisition_route.py', 'test_collector_recording_workers.py',
    'test_collector_recording_host.py', 'test_collector_command_file.py', 'test_ram_flash_worker.py',
    'test_native_staged_loader.py',
    'test_verified_worker_recovery.tcl', 'test_440iq_first_write.tcl', 'verified_worker_recovery.tcl',
    'prepare_collector_channel8_native.py', '440iq_first_write_test.tcl', '440iq_owner_auth.tcl',
}))
require, sha, isolated = prior.require, prior.sha, prior.isolated
save = prior.second.first.save
stock = prior.second.first.snapshot.prior


def bundle(mode, signed=False):
    require(mode in SPECS, 'Only the exact recording and restore packages are admitted')
    name, payload_sha, before_sha, after_sha = SPECS[mode]
    folder = workers.OUTPUT / mode
    payload = (folder / name).read_bytes()
    before = (folder / 'expected-before.bin').read_bytes()
    target = (folder / 'target-full.bin').read_bytes()
    require(len(payload) == workers.SIZE and sha(payload) == payload_sha, 'Exact worker differs')
    require(sha(before) == before_sha and sha(target) == after_sha and workers.outside(before) == workers.outside(target)
            and payload[0x1000:] == workers.compact_body(target), 'Exact image pair or sparse sector bytes differ')
    files = {name: payload}
    if signed:
        public = (stock.KEY_DIRECTORY / 'owner-public-key.der').read_bytes()
        require(sha(public) == stock.old.package.PUBLIC_SHA, 'Installed owner key identity differs')
        signature_path = (folder / name).with_suffix('.sig')
        signature = signature_path.read_bytes()
        require(len(signature) == 256, 'Exact RSA2048 signature required')
        serialization.load_der_public_key(public).verify(signature, payload, padding.PKCS1v15(), hashes.SHA256())
        files[signature_path.name] = signature
    first = struct.pack('<5I', 1, len(payload), sum(payload) & 0xFFFFFFFF, 0, 24)
    return dict(mode=mode, name=name, payload=payload, files=files, before=before, target=target,
                before_sha=before_sha, after_sha=after_sha, header=first + struct.pack('<I', sum(first)))


def previous_restore():
    trial = prior.make_trial()
    trial.preparation()
    trial.verify_phase('rollback', patch.recovery.prior_records())
    runner = trial.adapter()
    run = Path(json.loads(runner.claim('restore').read_text())['run'])
    raw = (run / 'result.json').read_bytes()
    public = json.loads((ROOT.parent / 'docs/verification/native-collector-channel8-durability-2026-11-05.json').read_text())
    require(sha(raw) == public['corrected_live']['recovery_live']['restore']['result_sha256'], 'Last restore differs')
    result = json.loads(raw)
    spec = runner.make_kernel(result).owned(run, result)
    require(spec['after_sha'] == BASE and result['final_login_level'] == '00'
            and result['stage_retirement_acknowledged'] and result['full_image_verified_by_block_fingerprints'],
            'Exact baseline restore witness required')
    return sha(raw)


def seal():
    proofs = {}
    for name, tests in (('native.txt', 10), ('host.txt', 6)):
        raw = (PRIVATE / name).read_bytes()
        contents = raw.decode().replace('\r\n', '\n')
        require(f'Ran {tests} tests' in contents and '\nOK\n' in contents and 'FAILED' not in contents,
                'Passing recording proof required')
        proofs[name] = sha(raw)
    recovery = PRIVATE / 'recovery'
    raw = (recovery / 'result.json').read_bytes()
    proof = json.loads(raw)
    require(proof['status'] == 'THREE_SECTOR_RECOVERY_VERIFIED_OFFLINE' and proof['cases'] == 15
            and not proof['hardware_access'] and proof['baseline_sha256'] == BASE and proof['candidate_sha256'] == IMAGE
            and proof['log_sha256'] == sha((recovery / 'openocd.log').read_bytes()), 'Matching offline recovery required')
    for name, digest in proof['fixture_sha256'].items():
        require(sha((recovery / name).read_bytes()) == digest, 'Recovery fixture differs')
    proofs['recovery/result.json'] = sha(raw)
    proofs['packages/manifest.json'] = sha((workers.OUTPUT / 'manifest.json').read_bytes())
    for mode in SPECS:
        bundle(mode)
    return dict(status='FIXED_FINITE_CHANNEL8_RECORDING_OFFLINE_QUALIFIED', prior_restore_sha256=previous_restore(),
                sources={name: sha((ROOT / name).read_bytes()) for name in SOURCES}, proofs=proofs,
                sectors=[n for n, _ in workers.SECTORS], baseline_sha256=BASE, recording_image_sha256=IMAGE,
                profile_sha256=patch.PROFILE_SHA, minimum_battery_percent=25,
                scope='One fixed 12-cycle stationary recording, own marker, verified rollback and exact restore.')


def preparation():
    require(json.loads(PLAN.read_text()) == seal(), 'Recording source or proof seal differs')


def adapter():
    reuse = isolated('collector_settings_snapshot_trial.py', 'finite_recording_snapshot_adapter')
    reuse.PRIVATE, reuse.PLAN, reuse.DIAG_SHA, reuse.SPECS = PRIVATE, PLAN, IMAGE, SPECS
    reuse.snapshot, reuse.preparation = SimpleNamespace(OUTPUT=workers.OUTPUT), preparation
    policy = isolated('continue_collector_capacity_trial.py', 'finite_recording_local_operator')
    policy.trial = SimpleNamespace(reuse_trial=lambda: reuse, isolated=isolated, sha=sha)
    policy.PLAN = PLAN
    runner = policy.adapter()
    runner.bundle = bundle
    previous = runner.make_kernel

    def make_kernel(record):
        if record.get('mode') in SPECS:
            record['scope'] = 'Fixed sectors 5/7/23 image, full image checks and owned stage retirement.'
            record['sectors'] = [n for n, _ in workers.SECTORS]
        return previous(record)

    runner.make_kernel = make_kernel
    return runner


def settings_trial(runner):
    trial = isolated('collector_record_trial.py', 'finite_recording_settings_adapter')
    trial.PRIVATE, trial.PLAN, trial.DIAG_SHA, trial.SPECS = PRIVATE, PLAN, IMAGE, SPECS
    trial.patch, trial.preparation, trial.transaction = patch.recovery, preparation, capture.transaction()
    trial.adapter = lambda: runner
    verification = isolated('collector_record_v2_trial.py', 'finite_recording_settings_verification')
    verification.patch = patch.recovery
    trial.verify_phase = lambda phase, records: verification.verify_phase(trial, phase, records)
    return trial


def run_acquisition(runner, settings, records):
    settings.verify_phase('apply', records)
    runner.make_kernel({}).require_diagnostic('detached')
    run = PRIVATE / ('capture-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    with (PRIVATE / 'capture-attempt.json').open('x') as stream:
        json.dump(dict(run=str(run), scope='One Start for channel 8 and one observed active Stop if needed'), stream)
    record = dict(status='STATIONARY_RECORDING_PREPARED', operator_pin_requests_sent=0,
                  plan_sha256=sha(PLAN.read_bytes()), marker_verified=False, start_transmission_begun=False)
    save(run / 'result.json', record)
    print('RUN_DIRECTORY=' + str(run), flush=True)
    try:
        asyncio.run(capture.execute(run, record, runner))
    except Exception as error:
        record.update(status='RECORDING_STOPPED_NO_REPLAY', error=type(error).__name__ + ': ' + str(error))
    save(run / 'result.json', record)
    print(record['status'], flush=True)
    return record


def ready_for_cleanup(record):
    marker_clear = (record.get('marker_removed') is True or not record.get('marker_create_transmission_begun'))
    return (marker_clear and record.get('final_login_level') == 0
            and not record.get('connection_cleanup') and not record.get('logout_error')
            and (not record['start_transmission_begun'] or record.get('collector_idle_after_start') is True))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_mutually_exclusive_group()
    for action in ('seal', 'sign', 'run'):
        actions.add_argument('--' + action, action='store_true')
    ready = ('owner-ready', 'assembled-safe-space', 'pico-detached')
    for flag in ready:
        cli.add_argument('--' + flag, action='store_true')
    args = cli.parse_args()
    if args.seal:
        data = seal()
        with PLAN.open('x') as stream:
            json.dump(data, stream, indent=2)
        print(data['status'])
    elif args.sign:
        adapter().sign()
        print('BOTH_RECORDING_WORKERS_SIGNED_NOT_UPLOADED')
    elif args.run:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Current owner-confirmed physical STOP, safe space and detached Pico required')
        preparation()
        runner = adapter()
        settings = settings_trial(runner)
        flags = ['--' + flag for flag in ready]
        for step in (['--upload'], ['--execute', '--mode', 'diagnostic']):
            if runner.main(step + flags):
                return 1
        if settings.run_phase('apply', runner):
            return 1
        records = patch.recovery.prior_records()
        result = run_acquisition(runner, settings, records)
        require(ready_for_cleanup(result), 'Capture outcome needs review before rollback')
        if settings.run_phase('rollback', runner):
            return 1
        settings.verify_phase('rollback', records)
        if runner.main(['--execute', '--mode', 'restore'] + flags):
            return 1
        return 0 if result['status'] == 'TWELVE_CHANNEL8_SAMPLES_AND_MARKER_REMOVAL_VERIFIED' else 2
    else:
        for mode in SPECS:
            bundle(mode)
        print('OFFLINE_RECORDING_PAIR_VALIDATED_NO_MOWER_ACCESS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
