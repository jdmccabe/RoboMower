"""Exact27ceaa rollback after the separately accepted owner installation review.

This changes only the prerequisite's evidence location: the failed diagnostic
driver remains immutable. Every live source, image, power, state, startup and
retirement gate in the fixed restore pipeline remains in force. No auto-restore.
"""
import argparse
from hashlib import sha256
import json

import logging_owner_review as reviewed

execution = reviewed.execution
host = execution.host
PLAN = host.PRIVATE / 'reviewed-restore-plan.json'
require = host.require


def require_review(probe_mode='detached'):
    require(probe_mode == 'detached', 'Only the qualified detached setup is available')
    acceptance = reviewed.accepted()
    require(acceptance['current_image_sha256'] == execution.install.DIAG_SHA
            and acceptance['stage_retirement_acknowledged'] and acceptance['final_login_level'] == '00',
            'Accepted exact native owner target with retired stage required')


def plan_data():
    execution.preparation()
    require_review()
    return dict(sources={n: sha256((host.ROOT / n).read_bytes()).hexdigest()
                    for n in ('logging_owner_restore.py', 'test_logging_owner_restore.py')},
                proofs={p.relative_to(host.ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest()
                    for p in (host.PLAN, reviewed.h.PLAN, reviewed.h.ACCEPTANCE, reviewed.h.REVIEW)},
                before_sha256=execution.install.DIAG_SHA, target_sha256=execution.install.BASE_SHA,
                scope=__doc__)


def preparation():
    require(json.loads(PLAN.read_bytes()) == plan_data(), 'Reviewed exact rollback source/evidence changed')


def adapter(run, record):
    runner, kernel = execution.adapter(run, record)
    kernel.require_diagnostic = require_review
    return runner, kernel


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', action='store_true')
    args = cli.parse_args(argv)
    if args.prepare:
        data = plan_data()
        with PLAN.open('x') as stream:
            json.dump(data, stream, indent=2)
        print('REVIEWED_EXACT_OWNER_ROLLBACK_PREPARED_NOT_EXECUTED')
        return 0
    if not args.execute:
        print('OFFLINE_REVIEWED_OWNER_ROLLBACK_NO_HARDWARE')
        return 0
    preparation()
    host.preparation, host.adapter = preparation, adapter
    return host.main(['--execute', 'restore'])


if __name__ == '__main__':
    raise SystemExit(main())
