"""Continue the exact capacity pair after the captured local-operator preflight."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import collector_capacity_trial as trial


STOP = 'diagnostic-20261105T235334005256Z/result.json'
STOP_SHA = '9982dc328666561eb42a60c1427aa94d3867c3c6aae38372785accb5239deac2'
OBSERVATION = 'auth-observation-20261105T235530065584Z/result.json'
OBSERVATION_SHA = '8d6029912447909a250e1d80b554185a3c46a70e3094494ca5e95ab03d550622'
PLAN = trial.PRIVATE / 'local-operator-continuation-plan.json'
require = trial.require


def reviewed():
    trial.preparation()
    trial.reuse_trial().adapter().upload_proof()
    stopped = (trial.PRIVATE / STOP).read_bytes()
    observed = (trial.PRIVATE / OBSERVATION).read_bytes()
    require(trial.sha(stopped) == STOP_SHA and trial.sha(observed) == OBSERVATION_SHA,
            'Captured authorization witnesses differ')
    failed, witness = json.loads(stopped), json.loads(observed)
    counts = failed['outgoing_rpc_counts']
    require(failed['status'] == 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
            and failed['error'] == 'RuntimeError: This trial requires no local operator or safety-PIN trust'
            and failed['preparation_sha256'] == trial.sha(trial.PLAN.read_bytes())
            and all(not failed.get(key) for key in ('stage_may_have_been_sent', 'stage_acknowledged',
                    'restart_frame_transmitted', 'operator_pin_requests_sent', 'before_blocks'))
            and not any(counts.get(op) for op in ('4842/1', '4842/2', '4562/0', '4664/4', '4664/10', '4664/11')),
            'Only a stop before authentication or staging is admitted')
    values = {row['name']: row.get('value') for row in witness['queries'] if row['result'] == 0}
    require(witness['status'] == 'PUBLIC_AUTH_FLAGS_CAPTURED' and witness['failed_preflight_sha256'] == STOP_SHA
            and not witness.get('connection_cleanup')
            and all(values.get(key) == value for key, value in dict(local_operator=1, safety_pin_trust=0,
                    link_login=0, require_pin=0, mower_state=2, mower_error=0, driver_owner=0, power_mode=1).items()),
            'Read-only witness must isolate the local operator flag')


def adapter():
    runner = trial.reuse_trial().adapter()
    previous = runner.make_kernel
    policy = trial.isolated('finish_collector_read_trial.py', 'capacity_local_operator_policy')

    def make_kernel(record):
        kernel = previous(record)
        post_boot = kernel.fresh_status
        policy.trial = SimpleNamespace(make_kernel=lambda _: kernel, old=runner.old,
                                       access=runner.access, require=require)
        preflight = policy.make_kernel(record).fresh_status

        async def fresh(session, current):
            if current.get('stage_acknowledged') is True and current.get('restart_frame_transmitted') is True:
                await post_boot(session, current)
            else:
                await preflight(session, current)

        kernel.fresh_status = fresh
        if PLAN.is_file():
            record['local_operator_continuation_sha256'] = trial.sha(PLAN.read_bytes())
        return kernel

    runner.make_kernel = make_kernel
    return runner


def seal():
    reviewed()
    proof = (trial.PRIVATE / 'continuation-host.txt').read_bytes()
    text = proof.decode().replace('\r\n', '\n')
    require('Ran 5 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Passing continuation checks required')
    sources = ('continue_collector_capacity_trial.py', 'test_continue_collector_capacity_trial.py',
               'finish_collector_read_trial.py', 'test_finish_collector_read_trial.py')
    return dict(status='REVIEWED_LOCAL_OPERATOR_ONLY_CONTINUATION', source_sha256={
                name: trial.sha((trial.ROOT / name).read_bytes()) for name in sources},
                host_proof_sha256=trial.sha(proof), failed_preflight_sha256=STOP_SHA,
                public_observation_sha256=OBSERVATION_SHA, original_plan_sha256=trial.sha(trial.PLAN.read_bytes()))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--seal', action='store_true')
    action.add_argument('--execute', choices=tuple(trial.SPECS))
    for flag in ('owner-ready', 'assembled-safe-space', 'pico-detached'):
        parser.add_argument('--' + flag, action='store_true')
    args = parser.parse_args(argv)
    if args.seal:
        evidence = seal()
        with PLAN.open('x') as out:
            json.dump(evidence, out, indent=2)
        print(evidence['status'])
    elif args.execute:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Current owner STOP, safe space and detached Pico required')
        require(json.loads(PLAN.read_text()) == seal(), 'Continuation source or proof seal differs')
        runner = adapter()
        require(not runner.claim(args.execute).exists(), 'Existing activation claim requires review')
        with (trial.PRIVATE / (args.execute + '-local-operator-continuation.json')).open('x') as out:
            json.dump(dict(scope='One changed preflight; original signed payload and exact restore',
                           review_sha256=trial.sha(PLAN.read_bytes())), out)
        return runner.trial(args.execute)
    else:
        reviewed()
        print('OFFLINE_LOCAL_OPERATOR_WITNESS_REVIEWED')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
