"""Existing causal startup rules and owned retirement for logging support.

The failed early observation stays immutable. No activation is replayed.
"""
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import logging_access_execute as execution
import native_autofota_install as prior

h=prior.isolated('current_radio_review.py','_logging_support_causal_review')
h.install=SimpleNamespace(host=execution.host,scope=execution.host,preparation=execution.preparation)
h.PARENT=Path(json.loads((execution.host.PRIVATE/'diagnostic-attempt.json').read_text())['run']).resolve(strict=True)
h.require(h.PARENT.parent==execution.host.PRIVATE.resolve(),'Owned logging-support attempt required')
h.FOLLOWUP=execution.host.PRIVATE/'followup'
h.PLAN,h.REVIEW,h.ACCEPTANCE,h.CLAIM=(h.PARENT/n for n in
    ('causal-review-plan.json','causal-review-result.json','causal-acceptance.json','causal-retirement-attempt.json'))

source=inspect.getsource(h.reviewed)
for before,after in (
    ('POST_C1_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED','POST_LOGGING_ACCESS_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED'),
    ("follow['image_matches']==['C1']","follow['image_matches']==['LOGGING_ACCESS']"),
    ("classification.get('kind')==policy.KIND",'policy.accepted(classification)'),
):
    h.require(source.count(before)==1,'Exact existing causal-review anchor required')
    source=source.replace(before,after)
exec(compile(source,__file__+'[logging-target-review]','exec'),h.__dict__)
for name in ('retire','accepted'):
    source=inspect.getsource(getattr(h,name))
    h.require(source.count('CAUSAL_C1_TARGET_VERIFIED_OWN_STAGE_RETIRED')==1,'Existing retirement result anchor required')
    source=source.replace('CAUSAL_C1_TARGET_VERIFIED_OWN_STAGE_RETIRED',
                          'CAUSAL_LOGGING_ACCESS_TARGET_VERIFIED_OWN_STAGE_RETIRED')
    exec(compile(source,__file__+'[logging-owned-retirement]','exec'),h.__dict__)
old_sources=h.sources
h.sources=lambda:sorted(set(old_sources())|{'logging_startup_review.py','test_logging_startup_review.py',
                                          'logging_access_execute.py','test_logging_access_execute.py'})


def __getattr__(name):return getattr(h,name)


if __name__=='__main__':raise SystemExit(h.main())
