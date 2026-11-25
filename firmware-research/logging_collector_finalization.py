"""Read-only finalization after an acknowledged clear and local record overwrite.

The close wrapper wrote its updated record into the original failure path.
That preservation failure is explicit and cannot be repaired by inventing the
old bytes. No activation, authentication or marker-clear retry is available.
"""
from hashlib import sha256
import json
from pathlib import Path

import logging_collector_review as review
from paused_wifi_service_connection import admit

h = review.h
FINAL = review.execution.host.PRIVATE / 'finalization/public-result/result.json'
ACCEPTANCE = review.execution.host.PRIVATE / 'finalization/acceptance-v2.json'
require = h.require


def evidence():
    review.execution.preparation()
    plan = json.loads(h.PLAN.read_bytes())
    for name, digest in plan['sources'].items():
        require(sha256((h.ROOT / name).read_bytes()).hexdigest() == digest, 'Retirement source changed: ' + name)
    parent = h.PARENT / 'result.json'
    parent_key = parent.relative_to(h.ROOT.parent).as_posix()
    require(parent_key in plan['proofs'], 'Original activation digest must be retained')
    original_digest = plan['proofs'][parent_key]
    for name, digest in plan['proofs'].items():
        if name != parent_key:
            require(sha256((h.ROOT.parent / name).read_bytes()).hexdigest() == digest, 'Retirement evidence changed: ' + name)
    written = h.PARENT / 'post-retirement-wrapper-write.json'
    require(parent.read_bytes() == written.read_bytes() and sha256(parent.read_bytes()).hexdigest() != original_digest,
            'Only the separately preserved, known wrapper overwrite is eligible')
    record = json.loads(h.REVIEW.read_bytes())
    expected_write = dict(record)
    expected_write.pop('error')
    expected_write['status'] = 'CAUSAL_REVIEW_OWNED_RETIREMENT_PENDING'
    require(json.loads(written.read_bytes()) == expected_write, 'Wrapper write differs beyond its known status/error timing')
    require(record['status'] == 'CAUSAL_RETIREMENT_STOPPED_NO_RETRY'
            and record['error'] == 'RuntimeError: Original failure must remain unchanged'
            and record['initial_error'] == 'RuntimeError: Required challenge condition failed: battery'
            and record['causal_original_result_sha256'] == original_digest,
            'Exact preserved local-save failure required')
    follow = json.loads((h.FOLLOWUP / 'result.json').read_bytes())
    require(follow['parent_result_sha256'] == original_digest
            and record['causal_followup_sha256'] == sha256((h.FOLLOWUP / 'result.json').read_bytes()).hexdigest()
            and follow['image_matches'] == ['LOGGING_COLLECTOR'] and follow['stable_version_checks'] == 12
            and not follow['link_close_errors'], 'Independent pre-retirement complete target/startup evidence required')
    require(record['stage_retirement_acknowledged'] and record['retirement_rpc_result'] == 0
            and record['retirement_reply_bytes'] == 0 and record['final_login_level'] == '00'
            and record['last_closed_login_level'] == '00', 'Marker clear and public close must already be acknowledged')
    counts = record['outgoing_rpc_counts']
    require(all(counts.get(k) == 1 for k in ('4842/1', '4562/0', '4842/2'))
            and not any(counts.get(k) for k in ('4736/2', '4804/3', '5612/1', '5296/8')),
            'Only one stage/reset/clear and no collector/network/PIN-setting action required')
    runner, kernel = review.execution.host.adapter(h.PARENT, record)
    kernel.config_cycle = h.policy
    spec = kernel.owned(h.PARENT, record)
    classification = h.policy.classify(h.FOLLOWUP, follow)
    require(h.policy.accepted(classification) and classification == record['startup_classification'],
            'Unchanged native startup classifier must accept the closed saved logs')
    final = json.loads(FINAL.read_bytes())
    require(final['status'] == 'LOGGING_COLLECTOR_PUBLIC_IMAGE_STATE_AND_CLOSE_VERIFIED'
            and final['close_verified'] and final['connection_samples'] == [0]
            and final['attempts_after'] == record['attempts_before'], 'Fresh final public state/counters/close required')
    admit(final['after'], 0, after=True)
    for blocks in (follow['after_blocks'], record['after_blocks'], final['blocks']):
        runner.access.verifier.check_blocks(blocks, spec['target'])
    proofs = (h.PLAN, parent, written, h.REVIEW, h.FOLLOWUP / 'result.json', FINAL,
              h.PARENT / 'stage-retirement-attempt.json', h.PARENT / 'retirement-authentication-attempt.json')
    return dict(status='LOGGING_CONTROLLER_TARGET_RETIREMENT_AND_PUBLIC_STATE_VERIFIED_WITH_RECORD_LIMITATION',
                target_sha256=spec['after_sha'], stage_retirement_acknowledged=True,
                final_public_logout_verified=True, fresh_public_close_verified=True,
                stable_version_checks=12, startup_classification=classification,
                original_result_preservation='FAILED_LOCAL_CLOSE_WRAPPER_OVERWROTE_FILE',
                original_result_sha256_retained=original_digest, original_result_bytes_recovered=False,
                proofs={p.relative_to(h.ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in proofs},
                source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                limits='The pre-retirement activation result bytes were overwritten by the close wrapper. Their known hash, original startup-zero error, fixed stage/reset ownership and separate complete target/startup evidence remain. Exact overwritten bytes are preserved. Current image, one clear acknowledgement, logout and an independent final public read are verified. No retry or reconstructed original is credited. Continuous recording and autonomous upload remain unqualified.')


def accepted():
    result = evidence()
    require(json.loads(ACCEPTANCE.read_bytes()) == result, 'Final current-controller evidence changed')
    return result


if __name__ == '__main__':
    result = evidence()
    with ACCEPTANCE.open('x') as out:
        json.dump(result, out, indent=2)
    print(result['status'])
