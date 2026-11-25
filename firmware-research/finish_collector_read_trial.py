"""Finish the owned collector diagnostic after the owner's local PIN entry.

The original activation is never replayed. The only activation admitted here
is the separately claimed exact baseline restore. All service authentication,
firmware, power, STOP and FOTA gates stay in force.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import struct

import collector_read_trial as trial


PLAN = trial.PRIVATE / 'postcheck-plan.json'
STOP_SHA = '4a673e7ead9f393878d8d54b86de0c366a9b75aa3a9e1f8dc2a67d2ab0ab91bf'
READ_SHA = 'abec40904663355e3c1c4c831de1c8b0a420fc230ee65c6047dfdbd69d3debb6'


def make_kernel(record, *, finishing=False):
    kernel = trial.make_kernel(record)

    async def fresh_status(session, current):
        await trial.old.accepted.fresh_status(session, current)
        await trial.access.current(session, current)
        kernel.startup.admit(current['live_queries'])
        trial.require(current['stopped_state'] == 2 and current['active_error'] == 0
                      and current['driver_owner'] == 0 and current['pin_required'] == 0
                      and current['power_mode'] == 1, 'Stopped, PIN-off, error-free Main required')
        local = await trial.access.getter(session, 4664, 12)
        trust = await trial.access.getter(session, 4664, 8)
        login = await session.service(4664, 0)
        trial.require(local in (b'\0', b'\1') and trust == b'\0' and login in (b'\0', b'\2'),
                      'Expected native local operator, no safety-PIN trust and public/service login')
        current.setdefault('no_keypad_state_checks', []).append(dict(
            utc=datetime.now(timezone.utc).isoformat(), local_operator=local[0],
            trusted_safety_pin=trust[0], login_level=login[0], require_pin=0,
            battery_percent=current['live_queries'][2]['value']))

    kernel.fresh_status = fresh_status
    if finishing:
        class CompletionSession(kernel.PassiveSession):
            def prepare_request(self, packet):
                if packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
                    trial.require(struct.unpack_from('<HH', packet, 12) not in ((4842, 1), (4562, 0)),
                                  'Completion cannot stage or restart')
                return super().prepare_request(packet)

        kernel.PassiveSession = CompletionSession
    return kernel


def reviewed():
    trial.preparation()
    trial.upload_proof()
    claim = json.loads(trial.claim('diagnostic').read_text())
    run = Path(claim['run']).resolve(strict=True)
    trial.require(run.is_relative_to(trial.PRIVATE.resolve()), 'Expected private diagnostic run')
    raw = (run / 'initial-postcheck-stop.json').read_bytes()
    witness = (run / 'postcheck-read-only.json').read_bytes()
    trial.require(trial.sha(raw) == STOP_SHA and trial.sha(witness) == READ_SHA, 'Postcheck witnesses differ')
    record = json.loads(raw)
    observed = json.loads(witness)
    trial.require(record['status'] == 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
                  and record['error'] == 'RuntimeError: This trial requires no local operator or safety-PIN trust'
                  and record['preparation_sha256'] == trial.sha(trial.PLAN.read_bytes())
                  and record['outgoing_rpc_counts'].get('4842/2', 0) == 0
                  and record['outgoing_rpc_counts'].get('4842/1') == record['outgoing_rpc_counts'].get('4562/0') == 1
                  and record['operator_pin_requests_sent'] == 0, 'Only the captured post-boot trust stop is reviewable')
    trial.require(observed['status'] == 'EXACT_DIAGNOSTIC_IMAGE_PUBLIC_READBACK_VERIFIED'
                  and observed['source_result_sha256'] == STOP_SHA and observed['local_operator'] == 1
                  and observed['trusted_safety_pin'] == observed['pin_required'] == observed['login_level'] == 0,
                  'Exact read-only local-operator finding required')
    record['after_blocks'] = observed['after_blocks']
    spec = trial.make_kernel(record).owned(run, record)
    trial.require(spec['mode'] == 'diagnostic', 'Only the owned diagnostic may be completed')
    return run, record, spec


def seal_data():
    reviewed()
    proof = (trial.PRIVATE / 'postcheck-adapter-checks.txt').read_bytes()
    text = proof.decode().replace('\r\n', '\n')
    trial.require('Ran 3 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Completion tests incomplete')
    return dict(source_sha256=trial.sha(Path(__file__).read_bytes()),
                test_source_sha256=trial.sha(Path(__file__).with_name('test_finish_collector_read_trial.py').read_bytes()),
                checks_sha256=trial.sha(proof), initial_stop_sha256=STOP_SHA, independent_read_sha256=READ_SHA)


async def finish_diagnostic(run, record, spec):
    trial.require(trial.sha((run / 'result.json').read_bytes()) == STOP_SHA
                  and not (run / 'stage-retirement-attempt.json').exists(), 'Prior postcheck work requires review')
    record.pop('error')
    record.pop('traceback')
    record.update(status='OWNED_POSTCHECK_COMPLETION_PENDING', initial_postcheck_stop_sha256=STOP_SHA,
                  independent_postcheck_read_sha256=READ_SHA, postcheck_plan_sha256=trial.sha(PLAN.read_bytes()))
    output = run / 'postcheck-completion.json'
    with output.open('x') as out:
        json.dump(record, out, indent=2)
    try:
        kernel = make_kernel(record, finishing=True)
        await kernel.verify_and_retire(run, spec, record, lambda: trial.save(output, record))
        record.update(status='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',
                      full_image_verified_by_block_fingerprints=True)
        trial.save(output, record)
        trial.save(run / 'result.json', record)
    except Exception as error:
        record.update(status='POSTCHECK_COMPLETION_STOPPED_KEEP_POWER_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
        trial.save(output, record)
        print(record['status'], flush=True)
        return 1
    print(record['status'], flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    for name in ('seal', 'finish', 'restore'):
        action.add_argument('--' + name, action='store_true')
    parser.add_argument('--owner-ready', action='store_true')
    args = parser.parse_args()
    if args.seal:
        seal = seal_data()
        with PLAN.open('x') as out:
            json.dump(seal, out, indent=2)
        print('COLLECTOR_POSTCHECK_COMPLETION_SEALED_OFFLINE')
    elif args.finish or args.restore:
        trial.require(args.owner_ready and json.loads(PLAN.read_text()) == seal_data(),
                      'Current owner readiness and reviewed continuation required')
        run, record, spec = reviewed()
        if args.finish:
            trial.old.accepted.no_debugger()
            trial.old.accepted.startup.pico_absent()
            return asyncio.run(finish_diagnostic(run, record, spec))
        trial.require((run / 'postcheck-completion.json').read_bytes() == (run / 'result.json').read_bytes(),
                      'Diagnostic continuation proof must match the accepted run')
        adapter = trial.old.isolated('collector_read_trial.py', 'collector_local_operator_restore')

        def restore_kernel(restore_record):
            restore_record['postcheck_plan_sha256'] = trial.sha(PLAN.read_bytes())
            return make_kernel(restore_record)

        adapter.make_kernel = restore_kernel
        return adapter.trial('restore')
    else:
        print('OFFLINE_COLLECTOR_POSTCHECK_COMPLETION_NO_HARDWARE_ACCESS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
