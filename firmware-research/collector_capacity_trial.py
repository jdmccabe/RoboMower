"""Measure native collector capacity once, with a matched baseline restore."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import struct

import collector_settings_snapshot_trial as snapshot
import prepare_collector_capacity as capacity


ROOT, PRIVATE = capacity.ROOT, capacity.PRIVATE
PLAN = PRIVATE / 'trial-plan.json'
DIAG_SHA = '86747867d45f9efeefa705fd6ec7a3a24f8fc68be7accb261aa286da7c758005'
SPECS = {
    'diagnostic': ('cxu-9f0db5c9c08a9b80.bin', '5d87f5acf3c05615b5a781ff7e430bced2cbaa010acf3587e339c33921fc4093',
                   capacity.original.BASE_SHA, DIAG_SHA),
    'restore': ('cxu-0b005250a517f0a0.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb',
                DIAG_SHA, capacity.original.BASE_SHA),
}
SOURCES = (*snapshot.SOURCES, 'prepare_collector_capacity.py', 'test_collector_capacity.py',
           'collector_capacity_trial.py', 'test_collector_capacity_host.py')
STATUS_GETTERS = ((4586, 2), (4586, 6), (5000, 25), (4674, 1))
RESOURCE_GETTERS = (capacity.SCHEDULER, capacity.CAPACITY)
require, sha, save = snapshot.require, snapshot.sha, snapshot.save
isolated = snapshot.prior.old.isolated


def reuse_trial():
    reuse = isolated('collector_settings_snapshot_trial.py', 'collector_capacity_adapter')
    reuse.PRIVATE, reuse.PLAN, reuse.DIAG_SHA, reuse.SPECS = PRIVATE, PLAN, DIAG_SHA, SPECS
    reuse.snapshot, reuse.preparation = capacity, preparation
    return reuse


def prior_restore():
    snapshot.preparation()
    run = Path(json.loads((snapshot.PRIVATE / 'restore-attempt.json').read_text())['run'])
    raw = (run / 'result.json').read_bytes()
    public = json.loads((ROOT.parent / 'docs/verification/native-collector-settings-live-2026-11-05.json').read_text())
    require(sha(raw) == public['restore']['result_sha256'], 'Prior physical restore receipt differs')
    record = json.loads(raw)
    spec = snapshot.adapter().make_kernel(record).owned(run, record)
    require(spec['after_sha'] == capacity.original.BASE_SHA and record['final_login_level'] == '00'
            and record['stage_retirement_acknowledged'] and record['full_image_verified_by_block_fingerprints'],
            'Prior exact restore required')
    return sha(raw)


def sealed_data():
    previous = prior_restore()
    proofs = {}
    for name, count in (('native-v1.txt', 12), ('host-v1.txt', 5)):
        raw = (PRIVATE / name).read_bytes()
        text = raw.decode().replace('\r\n', '\n')
        require(f'Ran {count} tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Passing proof required')
        proofs[name] = sha(raw)
    path = PRIVATE / 'recovery'
    result = json.loads((path / 'result.json').read_text())
    prep = json.loads((path / 'preparation.json').read_text())
    require(result['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED' and result['cases'] == 15
            and result['hardware_access'] is False and result['native_exit_code'] == 0
            and result['preparation_sha256'] == sha((path / 'preparation.json').read_bytes())
            and result['log_sha256'] == sha((path / 'openocd.log').read_bytes()), 'Recovery proof differs')
    for directory, artifacts in ((ROOT, prep['sources']), (path, prep['generated'])):
        for name, digest in artifacts.items():
            require(sha((directory / name).read_bytes()) == digest, 'Recovery artifact differs: ' + name)
    require(sha((path / 'fixtures/candidate-candidate.bin').read_bytes()) == DIAG_SHA
            and sha((path / 'baseline-full.bin').read_bytes()) == capacity.original.BASE_SHA, 'Recovery image differs')
    for name in ('recovery/result.json', 'recovery/preparation.json', 'recovery/openocd.log', 'packages/manifest.json'):
        proofs[name] = sha((PRIVATE / name).read_bytes())
    runner = reuse_trial().adapter()
    for mode in SPECS:
        runner.bundle(mode)
    return dict(status='CAPACITY_DIAGNOSTIC_AND_RESTORE_OFFLINE_QUALIFIED',
                sources={name: sha((ROOT / name).read_bytes()) for name in SOURCES}, proofs=proofs,
                prior_restore_sha256=previous, diagnostic_sha256=DIAG_SHA, baseline_sha256=capacity.original.BASE_SHA,
                sectors=[5, 23], minimum_battery_percent=snapshot.prior.MIN_BATTERY,
                scope='Read scheduler heap, EWRAM heap, parser slot occupancy, collector and volume status. Exact restore. No settings or acquisition.')


def preparation():
    require(json.loads(PLAN.read_text()) == sealed_data(), 'Capacity diagnostic source or proof seal differs')


def decode(operation, raw):
    if operation == capacity.SCHEDULER:
        require(len(raw) == 12, 'Scheduler resource reply width differs')
        total, free, minimum = struct.unpack('<III', raw)
        require(0 <= minimum <= free <= total and total > 0, 'Scheduler resource counters differ')
        return dict(total=total, free=free, minimum_ever_free=minimum)
    require(operation == capacity.CAPACITY and len(raw) == capacity.REPLY.size, 'EWRAM resource reply width differs')
    total, chunks, mapped, peak, allocated, free, releasable, percent, schema, occupied = capacity.REPLY.unpack(raw)
    require(schema == 1 and occupied < 1 << capacity.SLOT_COUNT and 0 <= free <= total and total > 0
            and percent == ((100 * free + total // 2) & 0xFFFFFFFF) // total, 'Invalid EWRAM or parser-pool counters')
    return dict(ewarm_total=total, ewarm_free=free, free_chunks=chunks, mapped_bytes=mapped,
                peak_allocated=peak, allocated=allocated, releasable=releasable, free_percent=percent,
                occupied_link_mask=occupied, free_links=capacity.SLOT_COUNT - occupied.bit_count())


def reader(runner):
    probe = isolated('read_collector_management.py', 'collector_capacity_reader')
    probe.trial = runner
    old_audit, old_decode = probe.audit, probe.decode_reply

    def audit(operation, payload):
        if operation in RESOURCE_GETTERS or operation in STATUS_GETTERS:
            require(not payload, 'Read-only resource/status getter takes no arguments')
        else:
            old_audit(operation, payload)

    def decode_reply(operation, raw):
        if operation in STATUS_GETTERS:
            return snapshot.prior.access.scalar(*operation, raw)
        if operation in RESOURCE_GETTERS:
            return decode(operation, raw)
        return old_decode(operation, raw)

    probe.audit, probe.decode_reply = audit, decode_reply
    probe.GLOBALS = (*STATUS_GETTERS, *probe.GLOBALS, *RESOURCE_GETTERS, *RESOURCE_GETTERS, *STATUS_GETTERS)
    return probe


def summarize(record):
    def readings(operation):
        return [row['decoded'] for row in record['getters'] if row['operation'] == list(operation)]

    state, error, owner, power = (readings(operation) for operation in STATUS_GETTERS)
    require(len(state) == 2 and all(value in (2, 5) for value in state)
            and error == owner == [0, 0] and power == [1, 1], 'Resource read did not remain awake and stationary')
    scheduler, resources = (readings(operation) for operation in RESOURCE_GETTERS)
    require(len(scheduler) == len(resources) == 2 and record['final_login_level'] == 0,
            'Two complete resource samples and logout required')
    return dict(mower_states=state, scheduler=scheduler, resources=resources,
                link_occupancy_matched=resources[0]['occupied_link_mask'] == resources[1]['occupied_link_mask'])


async def capture(run, record, runner):
    async with asyncio.timeout(120):
        await reader(runner).execute(run, record)
    require(not record.get('connection_cleanup'), 'Resource capture cleanup failed')
    record['summary'] = summarize(record)
    record['status'] = 'CAPACITY_READ_ONLY_CAPTURE_COMPLETE'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    for action in ('recovery', 'seal', 'sign', 'upload', 'execute', 'capture'):
        actions.add_argument('--' + action, action='store_true')
    parser.add_argument('--mode', choices=tuple(SPECS), default='diagnostic')
    for flag in ('owner-ready', 'assembled-safe-space', 'pico-detached'):
        parser.add_argument('--' + flag, action='store_true')
    args = parser.parse_args(argv)
    runner = reuse_trial().adapter()
    if args.recovery:
        reuse_trial().recover_offline()
        print('MATCHING_CAPACITY_RECOVERY_OFFLINE_PASSED')
    elif args.seal:
        data = sealed_data()
        with PLAN.open('x') as stream:
            json.dump(data, stream, indent=2)
        print('CAPACITY_TRIAL_SEALED_OFFLINE')
    elif args.sign:
        runner.sign()
    elif args.upload or args.execute or args.capture:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Fresh owner-ready stopped safe-space setup and detached Pico required')
        if not args.capture:
            command = ['--upload'] if args.upload else ['--execute', '--mode', args.mode]
            return runner.main(command + ['--owner-ready', '--assembled-safe-space', '--pico-detached'])
        preparation()
        runner.make_kernel({}).require_diagnostic('detached')
        run = PRIVATE / ('capture-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        with (PRIVATE / 'capture-attempt.json').open('x') as stream:
            json.dump({'run': str(run), 'scope': 'One read-only resource capture, never replay'}, stream)
        record = dict(status='CAPACITY_READ_ONLY_CAPTURE_PENDING', getters=[], rpc_counts={}, operator_pin_requests_sent=0)
        try:
            asyncio.run(capture(run, record, runner))
            code = 0
        except Exception as error:
            record.update(status='CAPACITY_READ_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(run / 'result.json', record)
        print(record['status'], flush=True)
        return code
    else:
        capacity.audit_model()
        print('OFFLINE_CAPACITY_TRIAL_NO_RADIO_OR_KEYS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
