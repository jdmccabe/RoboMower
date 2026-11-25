"""Changed upload after a preserved pre-authentication fingerprint timeout.

Only fixed read-only fingerprint replies wait up to60 seconds. No request is
retransmitted. Other deadlines, file algorithm and admission gates are unchanged.
"""
import inspect
import json
from pathlib import Path
import struct
import textwrap
import threading
from types import MethodType, SimpleNamespace

import ble_status
import logging_owner_install as install
from record_json import save

ROOT, OLD = install.host.ROOT, install.PRIVATE
PRIVATE = OLD / 'bounded-delivery'
PLAN = PRIVATE / 'plan.json'
require, sha = install.require, install.sha
SOURCES = ('logging_owner_delivery.py', 'test_logging_owner_delivery.py', 'ble_status.py')


def exchange_source():
    source = textwrap.dedent(inspect.getsource(ble_status.Session.exchange))
    require(source.count('asyncio.timeout(10)') == 1, 'Exact public exchange deadline required')
    return source.replace('asyncio.timeout(10)', 'asyncio.timeout(read_deadline(request))')


def read_deadline(packet):
    op = struct.unpack_from('<HH', packet, 12) if packet[8] == 1 and len(packet) >= 20 else None
    return 60 if op == (5826, 1) else 10


def adapter():
    runner = install.host.adapter()
    runner.PRIVATE = PRIVATE
    runner.access = SimpleNamespace(**vars(runner.access))
    linked = runner.access.linked
    namespace = dict(vars(ble_status), read_deadline=read_deadline)
    exec(compile(exchange_source(), __file__ + ':fixed_read_only_wait', 'exec'), namespace)

    async def long_linked(client, record):
        session = await linked(client, record)
        session.exchange = MethodType(namespace['exchange'], session)
        return session

    runner.access.linked = long_linked
    runner.preparation = preparation
    runner.admit_upload_attempt = lambda: install.host.frozen.frozen.durable_claim(PRIVATE / 'upload-attempt.json',
        dict(plan_sha256=sha(PLAN.read_bytes()), scope='One changed read-wait upload; never replay'))
    return runner


def plan_data():
    install.host.preparation()
    failed_path = OLD / 'upload-result.json'
    failed = json.loads(failed_path.read_bytes())
    require(failed['status'] == 'DELIVERY_STOPPED_NOT_STAGED_NO_RETRY'
            and failed['primary_error'] == failed['error'] == 'TimeoutError: '
            and len(failed['before_blocks']) == 3 and 'delivery' not in failed
            and not failed.get('service_authentication_started'), 'Only the preserved pre-auth read timeout is admitted')
    public_path, read_path = (OLD / name for name in ('public-after-upload-stop.json', 'long-fingerprint-observation.json'))
    public, observed = json.loads(public_path.read_bytes()), json.loads(read_path.read_bytes())
    require(public['status'] == 'PUBLIC_READINESS_OBSERVED' and public['public_role'] == '00'
            and observed['status'] == 'BOUNDED_PUBLIC_FINGERPRINT_OBSERVED'
            and observed['sha256'] == observed['expected_sha256'], 'Independent fresh public readiness and fixed-block read required')
    checks = OLD / 'bounded-delivery-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 2 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Fixed deadline/binding checks required')
    return dict(sources={n: sha((ROOT / n).read_bytes()) for n in SOURCES},
        proofs={p.relative_to(ROOT.parent).as_posix(): sha(p.read_bytes())
                for p in (install.host.PLAN, failed_path, public_path, read_path, checks)},
        exchange_sha256=sha(exchange_source().encode()),
        limitation='A fresh previously timed-out block replied in47ms. A transport lapse remains possible; a storage-delay cause is not proven. This changed wait never retries a hardware request.')


def preparation():
    require(json.loads(PLAN.read_bytes()) == plan_data(), 'Changed fixed delivery source/evidence seal')


def main(argv=None):
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--upload', action='store_true')
    args = cli.parse_args(argv)
    if args.prepare:
        data = plan_data()
        PRIVATE.mkdir(exist_ok=False)
        save(PLAN, data)
        print('BOUNDED_OWNER_PACKAGE_DELIVERY_PREPARED')
        return 0
    if not args.upload:
        print('OFFLINE_BOUNDED_OWNER_DELIVERY_NO_HARDWARE')
        return 0
    preparation()
    with install.NativeOperationGate(threading.Lock(), install.ReadOnlyJobs(install.APP_PRIVATE / 'observations.sqlite3'),
                                     install.APP_PRIVATE / 'native-activity.lock'):
        return adapter().main(['--upload', '--owner-ready', '--assembled-safe-space', '--pico-detached'])


if __name__ == '__main__':
    raise SystemExit(main())
