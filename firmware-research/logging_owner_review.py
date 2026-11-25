"""Retire the owned installer after independently verified native config restart.

The failed driver receipt stays immutable. Reuse the unchanged native startup
classifier and exact-target fresh readback; no activation/reset replay exists.
"""
from hashlib import sha256
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import logging_owner_execute as execution
import native_autofota_install as prior

h = prior.isolated('current_radio_review.py', '_native_owner_causal_review')
h.install = SimpleNamespace(host=execution.host, scope=execution.base, preparation=execution.preparation)
h.PARENT = Path(json.loads((execution.host.PRIVATE / 'diagnostic-driver-attempt.json').read_bytes())['run']).resolve(strict=True)
h.require(h.PARENT.parent == execution.host.PRIVATE.resolve(), 'Own native owner activation required')
h.FOLLOWUP = execution.host.PRIVATE / 'followup'
h.PLAN, h.REVIEW, h.ACCEPTANCE, h.CLAIM = (h.PARENT / name for name in (
    'causal-review-plan.json', 'causal-review-result.json', 'causal-acceptance.json', 'causal-retirement-attempt.json'))

source = inspect.getsource(h.reviewed)
for before, after in (
    ('POST_C1_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED', 'POST_NATIVE_OWNER_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED'),
    ("follow['image_matches']==['C1']", "follow['image_matches']==['NATIVE_OWNER']"),
    ("classification.get('kind')==policy.KIND", 'policy.accepted(classification)'),
):
    h.require(source.count(before) == 1, 'Exact causal review anchor required')
    source = source.replace(before, after)
exec(compile(source, __file__ + ':native_owner_review', 'exec'), h.__dict__)
old_reviewed = h.reviewed


def reviewed():
    record, spec = old_reviewed()
    h.require(record['initial_error'] == 'BleakError: Not connected'
              and record['startup_classification']['kind'] == 'AUTO_CONFIG_THREE_SECOND_POWER_CYCLE',
              'Only this independently explained configuration-cycle disconnect is eligible')
    return record, spec


h.reviewed = reviewed
old_sources, old_plan = h.sources, h.plan_data
h.sources = lambda: sorted(set(old_sources()) | {'logging_owner_review.py', 'test_logging_owner_review.py',
    'logging_owner_execute.py', 'immutable_install_result.py'})


def plan_data():
    result = old_plan()
    checks = execution.install.PRIVATE / 'causal-review-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    h.require('Ran 2 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Current review checks required')
    for p in (checks, h.FOLLOWUP / 'read.py', h.FOLLOWUP / 'attempt.json'):
        result['proofs'][p.relative_to(h.ROOT.parent).as_posix()] = sha256(p.read_bytes()).hexdigest()
    return result


h.plan_data = plan_data


def accepted():
    result = h.accepted()
    h.require(result['current_image_sha256'] == execution.install.DIAG_SHA, 'Exact owner target required')
    return result


if __name__ == '__main__':
    raise SystemExit(h.main())
