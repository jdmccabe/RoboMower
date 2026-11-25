"""Causal review and one owned retirement; never overwrite the failed result.

Reuse the unchanged configuration/standby classifier and native meaning.
Fresh full target verification still precedes Service login and retirement.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import shutil
import threading

import post_cleanup_radio_install as install
import paused_wifi_standby_postcheck as policy
from record_json import save

ROOT=install.host.ROOT
PARENT=install.host.PRIVATE/'diagnostic-20261119T141350005907Z'
FOLLOWUP=install.host.PRIVATE/'followup'
PLAN=PARENT/'causal-review-plan.json'
REVIEW=PARENT/'causal-review-result.json'
ACCEPTANCE=PARENT/'causal-acceptance.json'
CLAIM=PARENT/'causal-retirement-attempt.json'
require=install.host.require


def redirect_save(path,value):
    # Existing auth/cleanup closures also persist. Redirect every attempted
    # write to the historical result, not just the retirement persist callback.
    path=Path(path)
    save(REVIEW if path.resolve()==(PARENT/'result.json').resolve() else path,value)


def reviewed():
    install.preparation()
    original=json.loads((PARENT/'result.json').read_text())
    follow=json.loads((FOLLOWUP/'result.json').read_text())
    require(original['status']=='STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
            and original['stage_acknowledged'] and original['restart_frame_transmitted']
            and not original.get('stage_retirement_acknowledged'),'Owned unretired failed startup only')
    require(follow['status']=='POST_C1_PUBLIC_IMAGE_AND_CURRENT_STARTUP_CAPTURED'
            and follow['image_matches']==['C1'] and follow['stable_version_checks']==12
            and not follow['link_close_errors'],'Independent complete current target/stability required')
    require(install.host.physical.trace.admit_quiescent(follow['after'],0) is False
            and follow['attempts_after']==original['attempts_before'],'Current PIN-off state and unchanged counters required')
    runner,_=install.host.adapter(PARENT,original);spec=runner.bundle('diagnostic',signed=True)
    install.host.physical.read.verifier.check_blocks(follow['after_blocks'],spec['target'])
    qualified=(policy.install.PRIVATE/'images/candidate-full.bin').read_bytes()
    require(spec['target'][0x3F20A:0x3F378]==qualified[0x3F20A:0x3F378],
            'Native standby-log meaning bytes changed')
    classification=policy.classify(FOLLOWUP,follow)
    require(classification.get('kind')==policy.KIND,'Exact existing configuration/standby review required')
    record=dict(original)
    record.update(status='CAUSAL_REVIEW_OWNED_RETIREMENT_PENDING',initial_error=record.pop('error'),
        after_blocks=follow['after_blocks'],stable_version_checks=follow['stable_version_checks'],
        downloaded_logs=follow['downloaded_logs'],startup_classification=classification,
        causal_original_result_sha256=sha256((PARENT/'result.json').read_bytes()).hexdigest(),
        causal_followup_sha256=sha256((FOLLOWUP/'result.json').read_bytes()).hexdigest())
    return record,spec


def sources():
    return sorted(set(install.host.sources())|set(policy.SOURCES)|{'current_radio_review.py','test_current_radio_review.py'})


def plan_data():
    record,_=reviewed()
    proofs=[PARENT/'result.json',FOLLOWUP/'result.json',install.host.PLAN]
    proofs.extend(FOLLOWUP/e['name'].replace('/','__') for e in record['downloaded_logs'])
    return {'sources':{n:sha256((ROOT/n).read_bytes()).hexdigest() for n in sources()},
        'proofs':{p.relative_to(ROOT.parent).as_posix():sha256(p.read_bytes()).hexdigest() for p in proofs},
        'classification':record['startup_classification'],
        'scope':'One new Service login, full fresh C1 target readback and acknowledged owned stage retirement. No stage/restart, firmware/PIN/settings/movement or replay. Original failed result immutable; all callback saves redirected to the separate review.'}


def preparation():
    require(json.loads(PLAN.read_text())==plan_data(),'Causal-review source/witness seal changed')
    require(not CLAIM.exists() and not (PARENT/'stage-retirement-attempt.json').exists()
            and not (PARENT/'retirement-authentication-attempt.json').exists(),'Retirement/auth already attempted; no replay')
    record,spec=reviewed()
    for entry in record['downloaded_logs']:
        raw=(PARENT/entry['name'].replace('/','__')).read_bytes()
        require(len(raw)==entry['bytes'] and sha256(raw).hexdigest()==entry['sha256'],'Copied review log changed')
    return record,spec


async def retire(record,spec):
    install.host.save=install.scope.save=redirect_save
    _,kernel=install.host.adapter(PARENT,record);kernel.save=redirect_save;kernel.config_cycle=policy
    kernel.owned(PARENT,record)
    original_sha=sha256((PARENT/'result.json').read_bytes()).hexdigest()
    def persist():save(REVIEW,record)
    try:
        await kernel.verify_and_retire(PARENT,spec,record,persist)
        require(record.get('stage_retirement_acknowledged') and record.get('final_login_level')=='00'
                and record.get('last_closed_login_level')=='00','Owned retirement/public cleanup incomplete')
        record['status']='CAUSAL_C1_TARGET_VERIFIED_OWN_STAGE_RETIRED';persist()
        require(sha256((PARENT/'result.json').read_bytes()).hexdigest()==original_sha,'Original failure must remain unchanged')
        save(ACCEPTANCE,{'status':record['status'],'original_result_sha256':original_sha,
            'review_result_sha256':sha256(REVIEW.read_bytes()).hexdigest(),'review_plan_sha256':sha256(PLAN.read_bytes()).hexdigest(),
            'current_image_sha256':spec['after_sha'],'stage_retirement_acknowledged':True,'final_login_level':'00'})
        return 0
    except Exception as error:
        record.update(status='CAUSAL_RETIREMENT_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));persist();return 1
    finally:require(sha256((PARENT/'result.json').read_bytes()).hexdigest()==original_sha,'Historical result changed')


def accepted():
    require(json.loads(PLAN.read_text())==plan_data(),'Accepted causal review source/witness seal changed')
    acceptance=json.loads(ACCEPTANCE.read_text());record=json.loads(REVIEW.read_text())
    require(acceptance['status']=='CAUSAL_C1_TARGET_VERIFIED_OWN_STAGE_RETIRED'
            and acceptance['original_result_sha256']==sha256((PARENT/'result.json').read_bytes()).hexdigest()
            and acceptance['review_result_sha256']==sha256(REVIEW.read_bytes()).hexdigest()
            and acceptance['review_plan_sha256']==sha256(PLAN.read_bytes()).hexdigest()
            and record['stage_retirement_acknowledged'] and record['final_login_level']=='00',
            'Accepted immutable causal C1 review/retirement required')
    require(policy.accepted(policy.classify(PARENT,record)),'Current reviewed startup differs')
    _,spec=reviewed();install.host.physical.read.verifier.check_blocks(record['after_blocks'],spec['target'])
    return acceptance


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);action=parser.add_mutually_exclusive_group()
    action.add_argument('--prepare',action='store_true');action.add_argument('--execute',action='store_true');args=parser.parse_args(argv)
    if args.prepare:
        record,_=reviewed()
        for entry in record['downloaded_logs']:
            source=FOLLOWUP/entry['name'].replace('/','__');target=PARENT/source.name
            if not target.exists():shutil.copy2(source,target)
            require(target.read_bytes()==source.read_bytes(),'Existing parent capture differs')
        with PLAN.open('x') as output:json.dump(plan_data(),output,indent=2)
        snapshot=PARENT/'causal-review-sources';snapshot.mkdir()
        for name in sources():shutil.copy2(ROOT/name,snapshot/name)
        preparation();print('OFFLINE_CAUSAL_REVIEW_PREPARED_NO_HARDWARE');return 0
    if not args.execute:reviewed();print('OFFLINE_CAUSAL_REVIEW_NO_HARDWARE');return 0
    with install.host.fixed.NativeOperationGate(threading.Lock(),install.host.fixed.ReadOnlyJobs(install.host.fixed.APP_PRIVATE/'observations.sqlite3'),install.host.fixed.APP_PRIVATE/'native-activity.lock'):
        record,spec=preparation();install.host.physical.observer.pico_absent()
        install.host.qualified.no_debugger()
        install.host.physical.trace.durable_claim(CLAIM,{'scope':'One full fresh target check and own retirement only; no replay','plan_sha256':sha256(PLAN.read_bytes()).hexdigest()})
        code=asyncio.run(retire(record,spec));print(record['status']);return code


if __name__=='__main__':raise SystemExit(main())
