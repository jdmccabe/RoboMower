"""One changed restore admission after the preserved pre-stage file-read timeout.

Uses smaller paced file reads with numeric progress; all activation, image,
state, power, signature, startup and retirement gates remain unchanged.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import threading

import fota_flag_baseline_recovery as recovery
from fixed_package_readback import verify_files

install, require, sha = recovery.install, recovery.require, recovery.sha
FAILED = recovery.PRIVATE/'restore-20261115T035810883729Z'
PRIVATE = recovery.PRIVATE/'paced-read-restore'
PLAN, PROOF = PRIVATE/'plan.json', PRIVATE/'checks.txt'
SOURCES = ('fixed_package_readback.py', 'fota_flag_restore_readback.py', 'test_fixed_package_readback.py')


def reviewed():
    recovery.prepared()
    record = json.loads((FAILED/'result.json').read_text())
    claim = json.loads((recovery.PRIVATE/'restore-driver-attempt.json').read_text())
    require(Path(claim['run']).resolve() == FAILED.resolve()
            and record['status'] == 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
            and record['error'] == 'TimeoutError: '
            and 'await verify_files(session,spec' in record['traceback']
            and not record.get('stage_may_have_been_sent')
            and not record.get('restart_transmission_begun')
            and not record.get('stage_acknowledged')
            and not record.get('logout_error')
            and record['outgoing_rpc_counts'].get('4826/2') == 1
            and record['outgoing_rpc_counts'].get('4826/3') == 1
            and record['outgoing_rpc_counts'].get('4664/15') == 1
            and not any(record['outgoing_rpc_counts'].get(op) for op in ('4842/1', '4842/2', '4562/0'))
            and not recovery.restore_claim('restore').exists(),
            'Only the preserved, closed pre-stage source-read timeout is admitted')
    spec = recovery.after_clear_admitted(json.loads((recovery.PRIVATE/'invalidation-result.json').read_text()))
    recovery.kernel_for({}).verifier.check_blocks(record['before_blocks'], spec['before'])
    return spec


def plan_data():
    spec = reviewed()
    return dict(status='EXPLICIT_RESTORE_WITH_SMALLER_PACED_SOURCE_READS_OFFLINE',
                failed_result_sha256=sha((FAILED/'result.json').read_bytes()),
                recovery_plan_sha256=sha(recovery.PLAN.read_bytes()),
                invalidation_receipt_sha256=sha((recovery.PRIVATE/'invalidation-result.json').read_bytes()),
                source_sha256={name: sha((install.ROOT/name).read_bytes()) for name in SOURCES},
                checks_sha256=sha(PROOF.read_bytes()), before_sha256=spec['before_sha'], after_sha256=spec['after_sha'],
                hypothesis='A512-byte serialized,20ms-paced reply reduces native BLE notification bursts. The original timeout cause is unproved.',
                scope='Fresh full current image and complete signed-source readback, then one exact baseline stage/restart and original complete postchecks. No replay of the failed read handle, stage or reset.')


def prepared():
    require(json.loads(PLAN.read_text()) == plan_data(), 'Paced restore source/witness seal differs')


def claim(mode, probe_mode='detached'):
    require(mode == 'restore' and probe_mode == 'detached', 'Only exact detached baseline restore')
    return PRIVATE/'restore-attempt.json'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        text = PROOF.read_text().replace('\r\n', '\n')
        require('Ran 7 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Seven exact bounded-reader checks required')
        recovery.durable(PLAN, plan_data())
        print('OFFLINE_PACED_RESTORE_SEALED_NOT_EXECUTED')
    elif args.execute:
        prepared()
        require(Path(sys.executable).resolve() == install.PYTHON.resolve(), 'Fixed BLE interpreter required')
        with install.NativeOperationGate(threading.Lock(), install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),
                                         install.APP_PRIVATE/'native-activity.lock'):
            prepared()
            spec = reviewed()
            record = recovery.new_record('restore')
            record.update(invalidation_result_sha256=sha((recovery.PRIVATE/'invalidation-result.json').read_bytes()),
                          paced_read_plan_sha256=sha(PLAN.read_bytes()))
            kernel = recovery.kernel_for(record)
            kernel.PRIVATE, kernel.claim = PRIVATE, claim
            original_preimage = kernel.preimage

            def preimage(current, selected):
                prepared()
                require(current.get('paced_read_plan_sha256') == sha(PLAN.read_bytes()), 'Paced read plan changed')
                original_preimage(current, selected)

            kernel.preimage = preimage
            run = PRIVATE/('restore-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
            recovery.durable(PRIVATE/'driver-attempt.json', dict(run=str(run), plan_sha256=sha(PLAN.read_bytes())))
            run.mkdir()
            (run/'source-snapshot').mkdir()
            for name in SOURCES:
                shutil.copy2(install.ROOT/name, run/'source-snapshot'/name)
            kernel.no_debugger()
            kernel.startup.pico_absent()
            kernel.verify_files = lambda session, files, current: verify_files(session, files, current,
                                                                              lambda: kernel.save(run/'result.json', current))
            kernel.save(run/'result.json', record)
            print('RUN_DIRECTORY='+str(run), flush=True)
            code = asyncio.run(kernel.execute(run, spec, record))
            print(record['status'], flush=True)
            return code
    else:
        reviewed()
        print('OFFLINE_PACED_RESTORE_NO_HARDWARE')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
