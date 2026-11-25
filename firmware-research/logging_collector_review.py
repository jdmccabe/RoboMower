"""Review the preserved startup-readiness stop and retire its owned stage once.

Only the unchanged native startup classifier can admit the independent followup.
The original activation result remains immutable; there is no reset/activation.
"""
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
from hashlib import sha256

import logging_collector_execute as execution
import native_autofota_install as prior

h = prior.isolated('current_radio_review.py', '_logging_collector_causal_review')
h.install = SimpleNamespace(host=execution.host, scope=execution.host, preparation=execution.preparation)
h.PARENT = Path(json.loads((execution.host.PRIVATE / 'diagnostic-attempt.json').read_text())['run']).resolve(strict=True)
h.require(h.PARENT.parent == execution.host.PRIVATE.resolve(), 'Owned logger activation only')
h.FOLLOWUP = execution.host.PRIVATE / 'followup'
h.PLAN, h.REVIEW, h.ACCEPTANCE, h.CLAIM = (h.PARENT / name for name in (
    'causal-review-plan.json', 'causal-review-result.json', 'causal-acceptance.json', 'causal-retirement-attempt.json'))

source = inspect.getsource(h.reviewed)
for before, after in (
    ('POST_C1_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED', 'POST_LOGGING_COLLECTOR_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED'),
    ("follow['image_matches']==['C1']", "follow['image_matches']==['LOGGING_COLLECTOR']"),
    ("classification.get('kind')==policy.KIND", 'policy.accepted(classification)'),
):
    h.require(source.count(before) == 1, 'Exact causal-review target/classifier anchor required')
    source = source.replace(before, after)
exec(compile(source, __file__ + ':collector_target_review', 'exec'), h.__dict__)
for name in ('retire', 'accepted'):
    source = inspect.getsource(getattr(h, name))
    h.require(source.count('CAUSAL_C1_TARGET_VERIFIED_OWN_STAGE_RETIRED') == 1, 'Exact owned-retirement result anchor required')
    source = source.replace('CAUSAL_C1_TARGET_VERIFIED_OWN_STAGE_RETIRED',
                            'CAUSAL_LOGGING_COLLECTOR_TARGET_VERIFIED_OWN_STAGE_RETIRED')
    exec(compile(source, __file__ + ':collector_owned_retirement', 'exec'), h.__dict__)
old_reviewed = h.reviewed


def reviewed():
    record, spec = old_reviewed()
    h.require(record['initial_error'] == 'RuntimeError: Required challenge condition failed: battery',
              'Only this preserved startup battery-readiness stop is eligible')
    initial = record['fresh_transport_before']['queries']
    battery = [q for q in initial if q['name'] == 'Battery.GetBatteryLevel']
    h.require(len(battery) == 1 and battery[0]['result'] == 0
              and battery[0]['values']['batteryLevel']['value'] == 0,
              'Original zero startup battery reading required')
    return record, spec


h.reviewed = reviewed
old_sources, old_plan = h.sources, h.plan_data
h.sources = lambda: sorted(set(old_sources()) | {'logging_collector_review.py', 'test_logging_collector_review.py'})


def plan_data():
    result = old_plan()
    checks = execution.install.PRIVATE / 'causal-review-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    h.require('Ran 2 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
              'Current causal-review acceptance/refusal checks required')
    for path in (h.FOLLOWUP / 'read.py', h.FOLLOWUP / 'attempt.json', checks):
        result['proofs'][path.relative_to(h.ROOT.parent).as_posix()] = sha256(path.read_bytes()).hexdigest()
    result['scope'] = 'One fresh full target verification and owned marker retirement after the preserved startup battery-zero stop. No activation/reset, PIN, collector configuration, movement or retry; unchanged native startup classifier and separate public-role close witness required.'
    return result


h.plan_data = plan_data


def __getattr__(name):
    return getattr(h, name)


if __name__ == '__main__':
    raise SystemExit(h.main())
