"""Retire only this installer after the unchanged native config-cycle review.

The failed driver, failed raw-baseline observer and their bytes remain intact.
Require the exact corrected image, a stable minute, the ordered native config
cycle (optionally followed by qualified logged standby/start), strict old-repeat
reconciliation and fresh retirement checks.
No installation, restart or classification exception is available.
"""
from hashlib import sha256
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import logging_tls_execute as execution
import native_autofota_install as prior

h = prior.isolated('current_radio_review.py', '_tls_byte_causal_retirement')
h.install = SimpleNamespace(host=execution.host, scope=execution.base, preparation=execution.preparation)
h.PARENT = Path(json.loads((execution.host.PRIVATE / 'diagnostic-driver-attempt.json').read_bytes())['run']).resolve(strict=True)
h.require(h.PARENT.parent == execution.host.PRIVATE.resolve(), 'Only this correction activation')
h.FOLLOWUP = execution.host.PRIVATE / 'followup-logs-v2'
h.PLAN, h.REVIEW, h.ACCEPTANCE, h.CLAIM = (h.PARENT / name for name in (
    'causal-review-plan.json', 'causal-review-result.json', 'causal-acceptance.json', 'causal-retirement-attempt.json'))
source = inspect.getsource(h.reviewed)
for old, new in (
    ('POST_C1_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED', 'POST_TLS_OWNER_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED'),
    ("follow['image_matches']==['C1']", "follow['image_matches']==['TLS_OWNER']"),
    ("classification.get('kind')==policy.KIND", 'policy.accepted(classification)'),
):
    h.require(source.count(old) == 1, 'Pinned unchanged causal-review anchor')
    source = source.replace(old, new)
exec(compile(source, __file__ + ':qualified_native_review', 'exec'), h.__dict__)
original_reviewed = h.reviewed
CYCLE_KINDS = {'AUTO_CONFIG_THREE_SECOND_POWER_CYCLE', h.policy.KIND}


def reviewed():
    record, spec = original_reviewed()
    h.require(record['initial_error'] == 'BleakError: Not connected'
            and record['startup_classification']['kind'] in CYCLE_KINDS,
            'Only an independently explained native config-cycle disconnect')
    follow = json.loads((h.FOLLOWUP / 'result.json').read_bytes())
    old = execution.host.PRIVATE / 'followup/result.json'
    h.require(follow['reused_full_image_and_stability_sha256'] == sha256(old.read_bytes()).hexdigest()
            and follow['baseline_reconciliation']['removed_identical_old_paths'] == ['LogMultiFile/debug_98101.log.gzip']
            and follow['baseline_reconciliation']['before_sequence'] == 98129,
            'Exact independent observation and strictly older identical repeat required')
    record['baseline_reconciliation'] = follow['baseline_reconciliation']
    record['independent_image_stability_proof_sha256'] = follow['reused_full_image_and_stability_sha256']
    return record, spec


h.reviewed = reviewed
old_sources, old_plan = h.sources, h.plan_data
h.sources = lambda: sorted(set(old_sources()) | {'logging_tls_review.py', 'test_logging_tls_review.py',
    'logging_tls_execute.py', 'immutable_install_result.py', 'startup_baseline_reconcile.py', 'test_startup_baseline_reconcile.py'})


def plan_data():
    data = old_plan()
    checks = execution.install.PRIVATE / 'causal-review-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    h.require('Ran 2 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Current causal adapter checks required')
    files = (checks, execution.install.PRIVATE / 'baseline-reconcile-checks.txt',
        execution.host.PRIVATE / 'followup/result.json', h.FOLLOWUP / 'read.py', h.FOLLOWUP / 'attempt.json')
    for path in files:
        data['proofs'][path.relative_to(h.ROOT.parent).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return data


h.plan_data = plan_data


def accepted():
    result = h.accepted()
    h.require(result['current_image_sha256'] == execution.install.DIAG_SHA, 'Exact96456a corrected target required')
    return result


if __name__ == '__main__':
    raise SystemExit(h.main())
