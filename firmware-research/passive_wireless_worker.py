"""Execute one previously qualified fixed RAM worker without PC debug access.

Uses exact signed files already delivered over Wi-Fi, re-read completely over
BLE before staging. No USB debug, halt, boot flag or host flash operation.
A stable boot is provisional until a separate full-image readback. No restart
or stage retry and no automatic emergency recovery on failure.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import traceback
from bleak import BleakClient,BleakScanner
from ble_status import READ
from ble_tls_trust_test import ADDRESS
from ble_service_read import service_key
from owner_inert_stage import verify_files
from inert_handoff_host import send_restart_once
from retire_inert_stage import RetirementSession
from ble_files import FilesSession
from ram_flash_host import WorkerSession,preflight
import ram_worker_package as package
import startup_no_pico as startup
import startup_config_cycle as config_cycle

ROOT,PRIVATE=package.ROOT,package.PRIVATE
SOURCES=('passive_wireless_worker.py','test_passive_wireless_worker.py')
BASELINE_STARTUP=PRIVATE/'startup-no-pico-20261030T042716350311Z'

def save(path,value):path.write_text(json.dumps(value,indent=2))
def claim(mode):return PRIVATE/('passive-worker-'+mode+'-attempt.json')

def preparation():
    package.validate_preparation();startup.preparation()
    baseline=json.loads((BASELINE_STARTUP/'result.json').read_text())
    package.require(baseline['status']=='NO_ACTIVE_PROBE_NORMAL_RESTART_STABLE_SINGLE_MAIN_START'
        and baseline['probe_mode']=='passive-powered' and baseline['stable_version_checks']>=12
        and len(baseline['main_startup_markers'])==1 and baseline.get('owner_no_extra_reboot') is True,
        'Accepted passive-probe startup baseline required')
    plan=json.loads((PRIVATE/'passive-wireless-worker-plan.json').read_text())
    for n,digest in plan['sources'].items():
        package.require(package.sha((ROOT/n).read_bytes())==digest,'Prepared passive worker source changed: '+n)
    for n,digest in plan['proofs'].items():
        package.require(package.sha((PRIVATE/n).read_bytes())==digest,'Prepared passive worker proof changed: '+n)
    return plan

class PassiveSession(WorkerSession,RetirementSession,FilesSession):pass

async def linked(client,spec,record):
    session=PassiveSession(client,spec);await client.start_notify(READ,session.receive)
    await asyncio.sleep(5);await session.read_status('Main',40,queries=startup.QUERIES)
    startup.admit(session.report['queries']);await preflight(session,record)
    return session

def verified_sources(record,spec):
    items=record.get('file_readbacks',[])
    package.require(len(items)==2 and {x['name'] for x in items}==set(spec['files']), 'Two complete source readbacks required')
    for item in items:
        content=spec['files'][item['name']]
        package.require(item['bytes']==len(content) and item['sha256']==package.sha(content),'Signed source readback differs')

async def activate_once(session,run,record,persist):
    verified_sources(record,session.spec)
    package.require(record.get('usb_probe_absent') is True and not record.get('stage_may_have_been_sent'), 'Fresh no-PC-probe activation only')
    with claim(session.spec['mode']).open('x') as out:json.dump({'run':str(run),'scope':'One exact signed stage and one native restart, no replay'},out)
    record.update(status='PASSIVE_ONE_SIGNED_STAGE_PENDING',stage_may_have_been_sent=True);persist()
    result,body=await session.rpc(4842,1,session.spec['name'].encode().ljust(196,b'\0'))
    record.update(stage_rpc_result=result,stage_reply_bytes=len(body));persist()
    package.require(result==0 and not body,'Stage not acknowledged; no restart or replay')
    record['stage_acknowledged']=True;persist()
    await send_restart_once(session,record,persist)

def require_restore_preimage():
    # Bind restore to a NEW diagnostic trial and its independent complete image
    # capture, not the older observed write/restore result.
    attempt=json.loads(claim('diagnostic').read_text());trial=Path(attempt['run']).resolve(strict=True)
    package.require(trial.is_relative_to(PRIVATE.resolve()),'Private diagnostic trial required')
    record=json.loads((trial/'image-readback-result.json').read_text())
    image=trial/'verified-postboot-flash.bin'
    package.require(record['status']=='PASSIVE_DIAGNOSTIC_COMPLETE_IMAGE_VERIFIED'
        and record['sha256']==package.DIAG and image.stat().st_mtime>=claim('diagnostic').stat().st_mtime
        and package.sha(image.read_bytes())==package.DIAG,'Fresh diagnostic image must be independently verified before restore')

async def retire_owned_stage(run,spec,record,persist):
    package.require(record.get('stage_acknowledged') is True and record.get('restart_transmission_begun') is True
        and record.get('stable_version_checks',0)>=12,
        'Owned stage and stable application startup required before retirement')
    owned_activation(run,record)
    classification=config_cycle.classify(run,record)
    package.require(config_cycle.accepted(classification),'Unexplained startup; no stage retirement')
    device=await BleakScanner.find_device_by_address(ADDRESS,timeout=10)
    package.require(device is not None,'Mower not found for stage retirement')
    async with BleakClient(device,timeout=15,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await linked(client,spec,record)
        try:
            await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            with (run/'stage-retirement-attempt.json').open('x') as out:json.dump({'run':str(run),'rpc':'4842/2','scope':'One own-stage invalidation; never replay'},out)
            result,body=await session.clear_once();record.update(retirement_rpc_result=result,retirement_reply_bytes=len(body));persist()
            package.require(result==0 and not body,'Stage invalidation unconfirmed; do not change power')
            record['stage_retirement_acknowledged']=True;persist()
        finally:
            try:
                await session.service(4664,15)
                record['final_login_level']=(await session.service(4664,0)).hex()
                package.require(record['final_login_level']=='00','Logout not verified')
            finally:await startup.close(client,session,record)

def owned_activation(run,record):
    run=run.resolve(strict=True)
    package.require(run.is_relative_to(PRIVATE.resolve()) and record.get('mode') in package.SPECS,
                    'Explicit private fixed-worker activation required')
    attempt=json.loads(claim(record['mode']).read_text())
    package.require(Path(attempt['run']).resolve(strict=True)==run,'Activation claim belongs to another trial')
    package.require(record.get('probe_mode')=='passive-powered' and record.get('usb_probe_absent') is True
        and record.get('stage_acknowledged') is True and record.get('stage_rpc_result')==0
        and record.get('stage_reply_bytes')==0 and record.get('restart_transmission_begun') is True
        and record.get('restart_frame_transmitted') is True,'Completed owned activation required')
    spec=package.bundle(record['mode']);verified_sources(record,spec)
    package.require(record.get('expected_before_sha256')==spec['before_sha']
        and record.get('expected_after_sha256')==spec['after_sha']
        and (run/'expected-after.bin').read_bytes()==spec['target'],'Fixed target differs')
    return spec

def reviewable_trial(run):
    run=run.resolve(strict=True);record=json.loads((run/'result.json').read_text())
    spec=owned_activation(run,record)
    package.require(record.get('status')=='STOPPED_PASSIVE_WORKER_KEEP_MOWER_POWER_NO_RETRY'
        and record.get('error')=='RuntimeError: Startup needs review; no automatic recovery or power change',
        'Only the preserved startup-count stop may be reviewed')
    package.require(not (run/'stage-retirement-attempt.json').exists()
        and not (run/'startup-review-result.json').exists(),'Prior retirement or review requires inspection; never replay')
    classification=config_cycle.classify(run,record)
    package.require(classification.get('kind')=='AUTO_CONFIG_THREE_SECOND_POWER_CYCLE',
                    'Native automatic-configuration cycle must explain the extra boot')
    return record,spec,classification

def reviewed_retirement(run,original):
    owned_activation(run,original)
    review=json.loads((run/'startup-review-result.json').read_text())
    package.require(review.get('original_result_sha256')==package.sha((run/'result.json').read_bytes())
        and review.get('status')=='REVIEWED_CONFIG_CYCLE_STAGE_CLEAR_ACKNOWLEDGED_IMAGE_READBACK_PENDING'
        and review.get('retirement_rpc_result')==0 and review.get('retirement_reply_bytes')==0
        and review.get('stage_retirement_acknowledged') is True and review.get('final_login_level')=='00',
        'Causal review must bind the unchanged failure and acknowledged stage retirement/logout')
    classification=config_cycle.classify(run,original)
    package.require(classification.get('kind')=='AUTO_CONFIG_THREE_SECOND_POWER_CYCLE'
        and review.get('startup_classification')==classification,'Reviewed startup evidence differs')
    attempt=json.loads((run/'stage-retirement-attempt.json').read_text())
    package.require(attempt.get('rpc')=='4842/2' and Path(attempt['run']).resolve()==run.resolve(),
                    'One owned-stage retirement claim required')
    return review

async def review_startup(run):
    original,spec,classification=reviewable_trial(run)
    review=dict(original,status='REVIEWED_CONFIG_CYCLE_RETIREMENT_PENDING',
        original_result_sha256=package.sha((run/'result.json').read_bytes()),
        original_failure_status=original['status'],startup_classification=classification,
        scope='Review captured native AutoConfig power cycle; one own-stage invalidation only. No restart, restaging, programming or change to original result.')
    persist=lambda:save(run/'startup-review-result.json',review)
    persist()
    try:
        await retire_owned_stage(run,spec,review,persist)
        review.update(status='REVIEWED_CONFIG_CYCLE_STAGE_CLEAR_ACKNOWLEDGED_IMAGE_READBACK_PENDING',full_image_readback_verified=False)
        persist();return 0
    except Exception as error:
        review.update(status='STOPPED_CONFIG_REVIEW_KEEP_POWER_NO_RETRY',review_error=type(error).__name__+': '+str(error))
        persist();return 1

async def execute(run,spec,record):
    persist=lambda:save(run/'result.json',record)
    try:
        device=await BleakScanner.find_device_by_address(ADDRESS,timeout=10)
        package.require(device is not None,'Mower not found')
        async with BleakClient(device,timeout=15,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
            session=await linked(client,spec,record)
            try:
                files=await startup.listing(session);save(run/'files-before.json',files)
                baseline=startup.last_log(files);package.require(baseline>=0,'Known log baseline required')
                await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                await verify_files(session,spec['files'],record);persist()
                try:await activate_once(session,run,record,persist)
                except Exception as error:
                    record['activation_error']=type(error).__name__+': '+str(error);persist()
                    if not record.get('restart_transmission_begun'):raise
            finally:
                if not record.get('restart_transmission_begun'):
                    try:await session.service(4664,15)
                    except Exception as error:record['logout_error']=str(error)
                await startup.close(client,session,record)
        print('WORKER_ACTIVATION_SENT_ONCE_ENTER_PIN_IF_ASKED',flush=True)
        await startup.observe(run,baseline,record,persist)
        record['startup_classification']=config_cycle.classify(run,record);persist()
        package.require(config_cycle.accepted(record['startup_classification']),
                        'Startup needs review; no automatic recovery or power change')
        await retire_owned_stage(run,spec,record,persist)
        record.update(status='PASSIVE_WORKER_BOOT_STABLE_STAGE_CLEAR_ACKNOWLEDGED_IMAGE_READBACK_PENDING',
                      full_image_readback_verified=False)
        persist();return 0
    except Exception as error:
        record.update(status='STOPPED_PASSIVE_WORKER_KEEP_MOWER_POWER_NO_RETRY',error=type(error).__name__+': '+str(error),traceback=traceback.format_exc())
        persist();return 1

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--owner-ready',action='store_true')
    parser.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic')
    parser.add_argument('--review-trial',type=Path)
    args=parser.parse_args(argv);plan=preparation();spec=package.bundle(args.mode)
    if args.review_trial is not None:
        run=args.review_trial.resolve(strict=True);reviewable_trial(run)
        if not args.execute:print('OFFLINE_KNOWN_CONFIG_CYCLE_REVIEW_VALIDATED_NO_HARDWARE_ACCESS');return 0
        package.require(args.owner_ready,'Owner confirmation of stable stopped passive-powered setup required')
        startup.pico_absent()
        code=asyncio.run(review_startup(run))
        print(json.loads((run/'startup-review-result.json').read_text())['status'],flush=True);return code
    if not args.execute:print('OFFLINE_PASSIVE_WORKER_PREPARATION_VALIDATED_NO_HARDWARE_ACCESS');return 0
    package.require(args.owner_ready,'Owner readiness for stopped motor-isolated passive-powered setup required')
    package.require(not claim(args.mode).exists(),'Prior passive activation attempt requires review; never replay')
    if args.mode=='restore':require_restore_preimage()
    startup.pico_absent()
    run=PRIVATE/('passive-worker-'+args.mode+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    (run/'expected-after.bin').write_bytes(spec['target'])
    record={'status':'PREPARED_FIXED_PASSIVE_WORKER','mode':args.mode,'probe_mode':'passive-powered',
            'usb_probe_absent':True,'preparation':plan,'restart_transmission_begun':False,
            'expected_before_sha256':spec['before_sha'],'expected_after_sha256':spec['after_sha'],
            'scope':'Reuse exact previously Wi-Fi-delivered signed package; fresh BLE readback, one native stage/restart. No USB debug access. Retire own stage after stable boot. Full-image proof remains separate.'}
    save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
    result=asyncio.run(execute(run,spec,record));print(record['status'],flush=True);return result

if __name__=='__main__':raise SystemExit(main())
