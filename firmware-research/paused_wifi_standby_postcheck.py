"""Review a configuration cycle followed by logged standby, then retire once.

The frozen startup classifier still rejects three starts. This separate review
requires its accepted two-start prefix, an ordered switch-to-standby sequence,
one later start, and a stable minute. It never stages/restarts the mower.
"""
import argparse
import asyncio
import gzip
import json
from pathlib import Path
import threading

import startup_config_cycle as frozen
import paused_wifi_postcheck as completion

install = completion.install
require, sha = install.require, install.sha
KIND = 'CONFIGURATION_CYCLE_THEN_LOGGED_STANDBY_AND_MAIN_START'
SOURCES = ('paused_wifi_standby_postcheck.py', 'test_paused_wifi_standby_postcheck.py',
           'paused_wifi_postcheck.py', 'test_paused_wifi_postcheck.py', 'capture_mow_start.py',
           'startup_config_cycle.py', 'test_startup_config_cycle.py', 'firmware_preflight_schema.json')


def classify(run, record):
    original = frozen.classify(run, record)
    if frozen.accepted(original):
        return original
    refused = lambda reason: dict(kind='UNEXPLAINED_STARTUP_SEQUENCE', reason=reason)
    if record.get('stable_version_checks', 0) < 12:
        return refused('Stable minute not established')
    events = []
    entries = sorted(record.get('downloaded_logs', []), key=lambda e: int(frozen.NAME.fullmatch(e['name'])[1]))
    for entry in entries:
        content = (Path(run)/entry['name'].replace('/','__')).read_bytes()
        require(len(content) == entry['bytes'] and sha(content) == entry['sha256'], 'Captured log bytes differ')
        text = gzip.decompress(content).decode('utf-8', errors='replace')
        events.extend(dict(file=entry['name'],line_number=n,line=line) for n,line in enumerate(text.splitlines(),1))
    boots = [i for i,e in enumerate(events) if frozen.BOOT in e['line']]
    if len(boots) != 3:
        return refused('Exactly three starts required for the separate standby review')
    third_file = events[boots[2]]['file']
    third_sequence = int(frozen.NAME.fullmatch(third_file)[1])
    prefix = [e for e in entries if int(frozen.NAME.fullmatch(e['name'])[1]) < third_sequence]
    first = frozen.classify(run, dict(record,downloaded_logs=prefix))
    if first.get('kind') != 'AUTO_CONFIG_THREE_SECOND_POWER_CYCLE':
        return refused('First two starts must pass the unchanged configuration-cycle classifier')
    tail = events[boots[1]+1:boots[2]]
    transitions = [i for i,e in enumerate(tail) if e['line'].endswith('/SystemPowerAMG4.c/1054/^4')]
    if len(transitions) != 1:
        return refused('One switch-to-standby transition required after the configuration cycle')
    done = [e for e in tail[transitions[0]+1:] if e['line'].endswith('/SystemPowerAMG4.c/1335/^1')]
    if len(done) != 1:
        return refused('Ordered standby completion required before the last start')
    suffix = events[boots[1]+1:]
    forbidden = ('/SystemRestart.c/175/', '/SystemPowerAMG4.c/461/',
                 '/SystemPowerAMG4.c/1054/^5', '/SystemSettingsCore.c/949/^5',
                 '/HardFault', '/MemManageFault', '/BusFault', '/UsageFault')
    if any(any(needle in event['line'] for needle in forbidden) for event in suffix):
        return refused('Another restart, configuration cycle or fault marker occurs after the accepted prefix')
    return dict(kind=KIND,main_starts=3,configuration_cycle=first,
                standby_evidence=[tail[transitions[0]],done[0],events[boots[2]]],
                limits='Standby followed by Main startup is observed; the external wake trigger and reset-source register are not established.')


def accepted(value):
    return frozen.accepted(value) or value.get('kind') == KIND


def reviewed(mode):
    install.preparation()
    runner = install.adapter()
    run = Path(json.loads(runner.claim(mode).read_text())['run']).resolve(strict=True)
    require(run.parent == install.PRIVATE.resolve(), 'Current fixed pair only')
    raw = (run/'postcheck-completion.json').read_bytes()
    record = json.loads(raw)
    initial = (run/'initial-postcheck-stop.json').read_bytes()
    require((run/'result.json').read_bytes() == initial
            and record['status'] == 'FILTERED_POSTCHECK_STOPPED_KEEP_POWER_NO_RETRY'
            and record['error'] == 'RuntimeError: Unexplained startup; preserve stage'
            and record['operator_pin_requests_sent'] == 0
            and not record.get('stage_retirement_acknowledged')
            and not record.get('outgoing_rpc_counts',{}).get('4842/2')
            and not (run/'stage-retirement-attempt.json').exists(), 'Only the preserved three-start classifier stop is admitted')
    target = json.loads((run/'public-target-read.json').read_text())
    spec = runner.bundle(mode,signed=True)
    kernel = runner.make_kernel(record)
    require(target['status'] == 'READ_ONLY_COMPLETE_DIAGNOSTIC_TARGET_VERIFIED', 'Independent public target read required')
    kernel.verifier.check_blocks(target['target_blocks'],spec['target'])
    record['after_blocks'] = target['target_blocks']
    record['startup_classification'] = classify(run,record)
    require(record['startup_classification'].get('kind') == KIND, 'Separate strict standby review failed')
    record['standby_review_failure_sha256'] = sha(raw)
    record['independent_target_read_sha256'] = sha((run/'public-target-read.json').read_bytes())
    # All original activation ownership, payload hash, target and startup checks.
    kernel.config_cycle = __import__(__name__)
    kernel.owned(run,record)
    return run,record,spec


def plan_data(mode):
    run,record,spec = reviewed(mode)
    return dict(mode=mode,run=str(run),original_result_sha256=sha((run/'initial-postcheck-stop.json').read_bytes()),
                failed_filtered_postcheck_sha256=record['standby_review_failure_sha256'],
                independent_target_read_sha256=record['independent_target_read_sha256'],
                install_plan_sha256=sha(install.PLAN.read_bytes()),
                source_sha256={name:sha((install.ROOT/name).read_bytes()) for name in SOURCES},
                scope='One full fresh target readback and owned installer retirement, no observation replay, stage, restart, PIN or motion.')


async def retire(run,record,spec):
    output = run/'standby-postcheck-retirement.json'
    persist = lambda: completion.save(output,record)
    record['filtered_postcheck_error'] = record.pop('error')
    record['status'] = 'STANDBY_REVIEWED_OWNED_RETIREMENT_PENDING'
    persist()
    kernel = completion.completion_kernel(record)
    kernel.config_cycle = __import__(__name__)
    try:
        await kernel.verify_and_retire(run,spec,record,persist)
        require(record.get('stage_retirement_acknowledged') is True and record.get('final_login_level') == '00',
                'Both stage retirement and logout must be verified')
        record.update(status='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',
                      full_image_verified_by_block_fingerprints=True)
        persist()
        completion.save(run/'result.json',record)
        return 0
    except Exception as error:
        record.update(status='STANDBY_REVIEW_RETIREMENT_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error))
        persist()
        return 1
    finally:
        print(record['status'],flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--review',action='store_true')
    action.add_argument('--execute',action='store_true')
    parser.add_argument('--mode',choices=tuple(install.SPECS),default='diagnostic')
    args = parser.parse_args(argv)
    run,record,spec = reviewed(args.mode)
    plan = run/'standby-postcheck-plan.json'
    if args.review:
        with plan.open('x') as stream:json.dump(plan_data(args.mode),stream,indent=2)
        print('OFFLINE_STANDBY_POSTCHECK_REVIEWED')
    elif args.execute:
        require(Path(__import__('sys').executable).resolve() == install.PYTHON.resolve(),'Fixed BLE interpreter required')
        with install.NativeOperationGate(threading.Lock(),install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),install.APP_PRIVATE/'native-activity.lock'):
            require(json.loads(plan.read_text()) == plan_data(args.mode),'Reviewed witnesses or sources changed')
            kernel = completion.completion_kernel(record)
            kernel.no_debugger();kernel.startup.pico_absent()
            with (run/'standby-postcheck-retirement-attempt.json').open('x') as stream:
                json.dump(dict(plan_sha256=sha(plan.read_bytes())),stream)
                stream.flush();__import__('os').fsync(stream.fileno())
            record['standby_postcheck_plan_sha256'] = sha(plan.read_bytes())
            return asyncio.run(retire(run,record,spec))
    else:print('OFFLINE_STANDBY_POSTCHECK_NO_HARDWARE_ACTION')
    return 0


if __name__ == '__main__':raise SystemExit(main())
