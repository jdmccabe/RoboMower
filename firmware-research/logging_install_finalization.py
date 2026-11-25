"""Join immutable startup/retirement evidence with a public final postcheck.

The legacy review lacked its extra last_closed_login_level field. It had
already cleared the owned stage and verified logout. Never replay retirement
to fill that field; require a separate current image/state/close observation.
No hardware entrypoint is provided here.
"""
from hashlib import sha256
import json

import logging_startup_review as review
from paused_wifi_service_connection import admit

h=review.h
FINAL=review.execution.host.PRIVATE/'finalization/public-result/result.json'
ACCEPTANCE=review.execution.host.PRIVATE/'finalization/acceptance.json'
require=h.require


def evidence():
    review.execution.preparation()
    plan=json.loads(h.PLAN.read_text())
    for name,digest in plan['sources'].items():
        require(sha256((h.ROOT/name).read_bytes()).hexdigest()==digest,'Review source changed: '+name)
    for name,digest in plan['proofs'].items():
        require(sha256((h.ROOT.parent/name).read_bytes()).hexdigest()==digest,'Review proof changed: '+name)
    original=json.loads((h.PARENT/'result.json').read_text())
    current=json.loads(h.REVIEW.read_text());follow=json.loads((h.FOLLOWUP/'result.json').read_text())
    final=json.loads(FINAL.read_text())
    require(original['status']=='STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
            and original['stage_acknowledged'] and original['restart_frame_transmitted'],
            'Preserved owned early-observer failure required')
    require(current['status']=='CAUSAL_RETIREMENT_STOPPED_NO_RETRY'
            and current['error']=='RuntimeError: Owned retirement/public cleanup incomplete'
            and 'last_closed_login_level' not in current
            and current['stage_retirement_acknowledged'] and current['retirement_rpc_result']==0
            and current['retirement_reply_bytes']==0 and current['final_login_level']=='00',
            'Only the known missing close-witness field after acknowledged retirement/logout is eligible')
    require(current['causal_original_result_sha256']==sha256((h.PARENT/'result.json').read_bytes()).hexdigest()
            and current['causal_followup_sha256']==sha256((h.FOLLOWUP/'result.json').read_bytes()).hexdigest(),
            'Original and followup evidence changed')
    require(follow['image_matches']==['LOGGING_ACCESS'] and follow['stable_version_checks']==12
            and not follow['link_close_errors'] and follow['attempts_after']==original['attempts_before'],
            'Independent current stable minute and public cleanup required')
    classification=h.policy.classify(h.FOLLOWUP,follow)
    require(classification==current['startup_classification'] and h.policy.accepted(classification),
            'Unchanged strict startup classification required')
    spec=review.execution.install.host.adapter().bundle('diagnostic',signed=True)
    for blocks in (follow['after_blocks'],current['after_blocks'],final['blocks']):
        h.install.host.physical.read.verifier.check_blocks(blocks,spec['target'])
    require(final['status']=='LOGGING_ACCESS_PUBLIC_IMAGE_STATE_AND_CLOSE_VERIFIED'
            and final['close_verified'] and final['connection_samples']==[0],
            'Fresh final exact image/disconnected/close proof required')
    admit(final['after'],0,after=True)
    proofs=(h.PLAN,h.PARENT/'result.json',h.REVIEW,h.FOLLOWUP/'result.json',FINAL)
    return {'status':'LOGGING_ACCESS_CAUSAL_STARTUP_OWNED_RETIREMENT_AND_PUBLIC_CLOSE_VERIFIED',
            'target_sha256':spec['after_sha'],'stage_retirement_acknowledged':True,
            'final_public_logout_verified':True,'fresh_public_close_verified':True,
            'original_failures_preserved':True,'stable_version_checks':12,
            'startup_classification':classification,
            'proofs':{p.relative_to(h.ROOT.parent).as_posix():sha256(p.read_bytes()).hexdigest() for p in proofs},
            'source_sha256':sha256(__import__('pathlib').Path(__file__).read_bytes()).hexdigest(),
            'limits':'The early observer disconnected during the complete native config cycle. Original retirement lacked an extra close-role field; its clear acknowledgement and logout are preserved, with a separate fresh public close proof. No activation or retirement retry was used. No collector settings, acquisition or autonomous upload is qualified.'}


def accepted():
    result=evidence()
    require(json.loads(ACCEPTANCE.read_text())==result,'Final logging-access acceptance changed')
    return result


if __name__=='__main__':
    result=evidence()
    with ACCEPTANCE.open('x') as f:json.dump(result,f,indent=2)
    print(result['status'])
