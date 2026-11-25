"""Finish an owned Paused Wi-Fi install after a failed full-filesystem listing.

Offline review first. Never stages or restarts. Preserves the original failure,
uses the existing filtered log reader, then the unchanged image/retirement gates.
"""
import argparse
import asyncio
import json
from pathlib import Path
import struct
import threading

import paused_wifi_service_install as install
from capture_mow_start import FastLogSession

require, sha = install.require, install.sha
SOURCES = ('paused_wifi_postcheck.py', 'test_paused_wifi_postcheck.py', 'capture_mow_start.py')


def save(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n')


def reviewed(mode):
    install.preparation()
    runner = install.adapter()
    claim = json.loads(runner.claim(mode).read_text())
    run = Path(claim['run']).resolve(strict=True)
    require(run.parent == install.PRIVATE.resolve(), 'Expected current fixed-pair run')
    original = run/'initial-postcheck-stop.json'
    raw = original.read_bytes()
    require((run/'result.json').read_bytes() == raw, 'Original failed result changed')
    record = json.loads(raw)
    spec = runner.bundle(mode, signed=True)
    counts = record.get('outgoing_rpc_counts', {})
    require(record.get('status') == 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
            and record.get('mode') == mode and record.get('operator_pin_requests_sent') == 0
            and record.get('stage_acknowledged') is True and record.get('restart_frame_transmitted') is True
            and record.get('stage_rpc_result') == record.get('stage_reply_bytes') == 0
            and record.get('staged_payload_name') == spec['name']
            and record.get('staged_payload_sha256') == sha(spec['payload'])
            and counts.get('4842/1') == counts.get('4562/0') == 1
            and not counts.get('4842/2') and not counts.get('4664/4')
            and not record.get('downloaded_logs') and not record.get('stage_retirement_acknowledged')
            and not (run/'stage-retirement-attempt.json').exists()
            and not (run/'files-after.json').exists(), 'Only an owned, unretired pre-log postcheck failure is admitted')
    kernel = runner.make_kernel(record)
    kernel.verifier.check_blocks(record['before_blocks'], spec['before'])
    require(record['expected_before_sha256'] == spec['before_sha']
            and record['expected_after_sha256'] == spec['after_sha']
            and record['preparation_sha256'] == sha(install.PLAN.read_bytes()), 'Exact pair/plan required')
    return run, record, spec, raw


def completion_kernel(record):
    kernel = install.adapter().make_kernel(record)
    observer = kernel.startup

    class FilteredStartupSession(observer.StartupSession):
        list_files = FastLogSession.list_files
        read_file = FastLogSession.read_file

    observer.StartupSession = FilteredStartupSession

    class CompletionSession(kernel.PassiveSession):
        def prepare_request(self, packet):
            if packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
                require(struct.unpack_from('<HH', packet, 12) not in ((4842, 1), (4562, 0)),
                        'Postcheck cannot stage or restart')
            return super().prepare_request(packet)

    kernel.PassiveSession = CompletionSession
    return kernel


def plan_data(mode):
    run, record, spec, raw = reviewed(mode)
    return dict(mode=mode, run=str(run), original_result_sha256=sha(raw),
                install_plan_sha256=sha(install.PLAN.read_bytes()),
                source_sha256={name: sha((install.ROOT/name).read_bytes()) for name in SOURCES},
                before_sha256=spec['before_sha'], target_sha256=spec['after_sha'],
                scope='One filtered startup observation, full target fingerprints, owned stage retirement and logout. No stage/restart/PIN/motion.')


async def complete(run, record, spec):
    output = run/'postcheck-completion.json'
    record['original_postcheck_error'] = record.pop('error', None)
    record['original_postcheck_traceback'] = record.pop('traceback', None)
    record['status'] = 'FILTERED_OWNED_POSTCHECK_IN_PROGRESS'
    persist = lambda: save(output, record)
    persist()
    kernel = completion_kernel(record)
    try:
        await kernel.startup.observe(run, record['baseline_log_sequence'], record, persist)
        record['startup_classification'] = kernel.config_cycle.classify(run, record)
        persist()
        require(kernel.config_cycle.accepted(record['startup_classification']), 'Unexplained startup; preserve stage')
        await kernel.verify_and_retire(run, spec, record, persist)
        require(record.get('stage_retirement_acknowledged') is True and record.get('final_login_level') == '00',
                'Retirement and logout must both be verified')
        record.update(status='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',
                      full_image_verified_by_block_fingerprints=True)
        persist()
        save(run/'result.json', record)
        return 0
    except Exception as error:
        record.update(status='FILTERED_POSTCHECK_STOPPED_KEEP_POWER_NO_RETRY', error=type(error).__name__+': '+str(error))
        persist()
        return 1
    finally:
        print(record['status'], flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--review', action='store_true')
    action.add_argument('--execute', action='store_true')
    parser.add_argument('--mode', choices=tuple(install.SPECS), default='diagnostic')
    args = parser.parse_args(argv)
    run, record, spec, raw = reviewed(args.mode)
    plan = run/'filtered-postcheck-plan.json'
    if args.review:
        with plan.open('x') as stream:
            json.dump(plan_data(args.mode), stream, indent=2)
        print('OFFLINE_FILTERED_POSTCHECK_REVIEWED')
    elif args.execute:
        require(Path(__import__('sys').executable).resolve() == install.PYTHON.resolve(), 'Fixed BLE interpreter required')
        with install.NativeOperationGate(threading.Lock(), install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),
                                         install.APP_PRIVATE/'native-activity.lock'):
            require(json.loads(plan.read_text()) == plan_data(args.mode), 'Reviewed sources or failed witness changed')
            kernel = completion_kernel(record)
            kernel.no_debugger()
            kernel.startup.pico_absent()
            with (run/'filtered-postcheck-attempt.json').open('x') as stream:
                json.dump(dict(plan_sha256=sha(plan.read_bytes()), original_result_sha256=sha(raw)), stream)
                stream.flush()
                __import__('os').fsync(stream.fileno())
            record['filtered_postcheck_plan_sha256'] = sha(plan.read_bytes())
            return asyncio.run(complete(run, record, spec))
    else:
        print('OFFLINE_FILTERED_POSTCHECK_NO_HARDWARE_ACTION')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
