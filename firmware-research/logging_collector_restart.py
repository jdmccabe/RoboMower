"""One ordinary restart to load the verified native collector configuration.

Only the early public startup snapshot waits for a transient zero battery read.
Every original admission condition still applies before logging/authentication.
No firmware, settings, PIN or movement command is added.
"""
import argparse
import asyncio
import inspect
import json
from hashlib import sha256
import time

import logging_collector_transaction as provision
import logging_collector_finalization as installed
import native_autofota_install as prior
from record_json import save

control = prior.isolated('physical_restart_control.py', '_logging_collector_ordinary_restart')
ROOT = provision.ROOT
PRIVATE = provision.workers.PRIVATE / 'recording-restart'
PLAN = PRIVATE / 'plan.json'
control.PRIVATE, control.PLAN, control.REQUIRED_PIN = PRIVATE, PLAN, False
control.AUTH_CLAIM, control.RESET_CLAIM, control.OBS_CLAIM = (PRIVATE / name for name in (
    'authentication-attempt.json', 'restart-attempt.json', 'observation-attempt.json'))
control.trace.save = save


async def wait_startup_snapshot(session, record, persist, *, snapshot=None, sleep=asyncio.sleep, clock=time.monotonic):
    snapshot = control.read.status_snapshot if snapshot is None else snapshot
    deadline = clock() + 30
    for number in range(12):
        current = await snapshot(session)
        rows = [q for q in current['queries'] if q['name'] == 'Battery.GetBatteryLevel']
        control.require(len(rows) == 1 and rows[0]['result'] == 0, 'One successful current startup battery read required')
        value = rows[0]['values']['batteryLevel']['value']
        control.require(type(value) is int and 0 <= value <= 100, 'Valid current startup battery value required')
        record.setdefault('startup_readiness_samples', []).append(current)
        persist()
        if value != 0:
            # In particular,24 is returned unchanged to the original gate and
            # is refused there. No battery value or other field is substituted.
            return current
        control.require(number < 11 and clock() < deadline, 'Startup battery remained zero; no action admitted')
        await sleep(2)
    raise RuntimeError('Bounded startup readiness exhausted')


source = inspect.getsource(control.observe_once)
anchor = "record['fresh_transport_before']=await read.status_snapshot(prelude)"
control.require(source.count(anchor) == 1, 'Exact early public startup snapshot anchor required')
source = source.replace(anchor, "record['fresh_transport_before']=await wait_startup_snapshot(prelude,record,persist)")
control.wait_startup_snapshot = wait_startup_snapshot
exec(compile(source, __file__ + ':bounded_public_readiness', 'exec'), control.__dict__)
old_sources = control.SOURCES
control.SOURCES = tuple(sorted(set(old_sources) | {'logging_collector_restart.py', 'test_logging_collector_restart.py'}))


def plan_data():
    installed.accepted()
    provision.require(json.loads(provision.PLAN.read_bytes()) == provision.plan_data(), 'Unchanged provisioning source/evidence required')
    result = json.loads((provision.PRIVATE / 'result.json').read_bytes())
    provision.require(result['status'] == 'FIXED_LOG_PROFILE_AND_CACHE_APPLY_VERIFIED_NOT_RESTARTED'
                      and result['marker_verified'] and result['mutation_acknowledged']
                      and result['public_logout_verified'] and result['close_verified'], 'Complete fixed profile/cache transaction required')
    expected = provision.profile.channel_record()
    before = [bytes.fromhex(x) for x in result['records_before']]
    after = [bytes.fromhex(x) for x in result['records_after']]
    provision.require(len(before) == len(after) == 12 and provision.fields(after[8]) == provision.fields(expected)
                      and all(before[i] == after[i] for i in range(12) if i != 8), 'Only owned channel8 record may differ')
    checks = provision.workers.PRIVATE / 'restart-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    provision.require('Ran 4 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Bounded startup wait checks required')
    names = set(control.SOURCES) | set(json.loads(provision.PLAN.read_bytes())['sources'])
    proofs = (provision.PLAN, provision.PRIVATE / 'result.json', installed.ACCEPTANCE, checks)
    image = provision.workers.candidate(provision.workers.before.read_bytes())
    return dict(sources={n: sha256((ROOT / n).read_bytes()).hexdigest() for n in names},
                proofs={p.relative_to(ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in proofs},
                image_sha256=sha256(image).hexdigest(),
                early_snapshot_source_sha256=sha256(source.encode()).hexdigest(),
                scope='One qualified ordinary restart for the verified native logging profile. Existing full image/state/power/role gates retained. Only a public startup zero-battery read may settle for at most30s/12 reads; native battery floor stays25. No firmware, settings, movement, PIN or replay.')


def preparation():
    provision.require(json.loads(PLAN.read_bytes()) == plan_data(), 'Recording restart seal changed')
    return provision.workers.candidate(provision.workers.before.read_bytes())


control.preparation = preparation


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', action='store_true')
    args = cli.parse_args(argv)
    if args.prepare:
        data = plan_data()
        PRIVATE.mkdir(exist_ok=False)
        with PLAN.open('x') as out:
            json.dump(data, out, indent=2)
        print('ORDINARY_RECORDING_RESTART_PREPARED')
        return 0
    return control.main(['--execute'] if args.execute else [])


if __name__ == '__main__':
    raise SystemExit(main())
