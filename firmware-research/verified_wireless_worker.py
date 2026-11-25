"""One fixed signed worker with complete wireless pre/post image verification.

Offline by default. No USB debug access, host flash operation, automatic restore
or activation retry. Attached and physically detached probe trials have separate
one-shot claims; detached trials require the accepted attached write/restore pair.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import struct
import subprocess
import traceback
from bleak import BleakClient,BleakScanner
from ble_status import READ,frame
from ble_tls_trust_test import ADDRESS
from ble_service_read import service_key
from owner_inert_stage import verify_files
from inert_handoff_host import send_restart_once
from passive_wireless_worker import PassiveSession,verified_sources
from ram_flash_host import preflight
import prepare_verified_workers as package
import verified_worker_recovery_host as recovery
import wireless_verifier_host as verifier
import startup_no_pico as startup
import startup_config_cycle as config_cycle

ROOT,PRIVATE=package.ROOT,package.PRIVATE
PLAN=PRIVATE/'wireless-activation-plan-v2.json'
SOURCES=('verified_wireless_worker.py','test_verified_wireless_worker.py','prepare_verified_workers.py',
         'verified_worker_recovery_host.py','wireless_verifier_host.py','passive_wireless_worker.py',
         'startup_no_pico.py','startup_config_cycle.py','ram_flash_host.py','owner_inert_stage.py',
         'retire_inert_stage.py','inert_handoff_host.py','ble_status.py','ble_files.py',
         'ble_tls_trust_test.py','ble_operator_check.py','ble_service_read.py')
PROOFS=('upload-qualification.json','wireless-activation-offline-v2.txt','recovery-plan.json','pre-signing-qualification.json',
        'connected-write-restore-qualification.json')

def save(path,value):path.write_text(json.dumps(value,indent=2))
def claim(mode,probe_mode='connected-passive'):
    package.require(mode in package.SPECS and probe_mode in ('connected-passive','detached'),'Fixed worker/probe mode required')
    return PRIVATE/('verified-wireless-'+('detached-' if probe_mode=='detached' else '')+mode+'-attempt.json')

def uploaded():
    qualification=json.loads((PRIVATE/'upload-qualification.json').read_text())
    package.require(qualification['status']=='WIFI_BASELINE_AND_BOTH_FIXED_SIGNED_PACKAGE_TRANSFERS_INDEPENDENTLY_VERIFIED_NOT_STAGED'
        and qualification['baseline_sha256']==package.BASE_SHA and qualification['installer_staged'] is False,
        'Accepted complete matched-worker source transfer required')
    for name,digest in qualification['witnesses'].items():
        path=(PRIVATE/name).resolve(strict=True);package.require(path.is_relative_to(PRIVATE.resolve())
            and package.sha(path.read_bytes())==digest,'Transfer witness changed '+name)
    original=Path(qualification['original_transfer']).resolve(strict=True);review=Path(qualification['readback_review']).resolve(strict=True)
    package.require(original.is_relative_to(PRIVATE.resolve()) and review.is_relative_to(PRIVATE.resolve()),'Private source proof required')
    result=json.loads((review/'upload-result.json').read_text())
    package.require(result['status']=='WIFI_FINGERPRINTS_AND_SIGNED_PACKAGES_COMPLETE_BLE_READBACK_PASSED_NOT_STAGED'
        and result['readback_final_login_level']=='00' and result['readback_transport']=='Bluetooth','Complete source readback/logout required')
    expected={n:d for mode in package.SPECS for n,d in package.bundle(mode,signed=True)['files'].items()}
    for field in ('files','file_readbacks'):
        items=result[field];package.require(len(items)==4 and {x['name'] for x in items}==set(expected),'Four exact source files required')
        for item in items:
            content=expected[item['name']];package.require(item['bytes']==len(content) and item['sha256']==package.sha(content),'Source bytes differ')
            if field=='files':package.require(item['closed'] is True and item['written']==len(content),'Upload close/write incomplete')
    verifier.check_blocks(result['rounds'][0]['blocks'],package.BASELINE.read_bytes())
    package.require(json.loads((original/'rollback-status.json').read_text())==dict(restored=True,login_level='00'),'Vendor endpoint not restored')
    firewall=json.loads((original/'firewall-state.json').read_text(encoding='utf-8-sig'))
    package.require(firewall['phase']=='removed' and not firewall.get('cleanupError'),'Temporary firewall not removed')
    return qualification

def preparation():
    package.validate_preparation();recovery.preparation();uploaded();connected_pair();plan=json.loads(PLAN.read_text())
    package.require(plan['status']=='FIXED_WIRELESS_ACTIVATION_OFFLINE_QUALIFIED_NOT_EXECUTED'
        and plan['baseline_sha256']==package.BASE_SHA and set(plan['sources'])==set(SOURCES)
        and set(plan['proofs'])==set(PROOFS),'Complete wireless activation source/proof seal required')
    for name,digest in plan['sources'].items():package.require(package.sha((ROOT/name).read_bytes())==digest,'Activation source changed '+name)
    for name,digest in plan['proofs'].items():package.require(package.sha((PRIVATE/name).read_bytes())==digest,'Activation proof changed '+name)
    proof=(PRIVATE/'wireless-activation-offline-v2.txt').read_text().replace('\r\n','\n')
    package.require('Ran 10 tests' in proof and '\nOK\n' in proof and 'FAILED' not in proof,'Activation checks incomplete')
    return plan

def no_debugger():
    # Process inventory only. No CMSIS-DAP handle or target interface is opened.
    command="$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process -Filter \"name = 'openocd.exe'\" | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
    completed=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],
        capture_output=True,text=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    package.require(not completed.stdout.strip(),'An OpenOCD process is active; inspect it before wireless activation')

async def fresh_status(session,record):
    queries=[]
    for name,major,minor in startup.QUERIES:
        request=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,0))
        response=await session.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',major,minor))
        package.require(len(response)==int.from_bytes(response[17:19],'little')+21 and response[16]==0,'Fresh write status rejected')
        data=response[19:-2];item=dict(name=name,result=response[16],payload_hex=data.hex())
        if name=='node_version':item['text']=data.rstrip(b'\0').decode('ascii')
        else:
            package.require(1<=len(data)<=4,'Fresh status width differs');item['value']=int.from_bytes(data,'little')
        queries.append(item)
    startup.admit(queries);record.update(live_queries=queries,power_measurement_utc=datetime.now(timezone.utc).isoformat(),battery_percent=queries[2]['value'])
    await startup.keep_awake(session)

async def fingerprint_image(session,image,record,field,persist):
    record[field]=[]
    for index,offset in enumerate(range(0,0x200000,0x4000)):
        if index%16==0:await startup.keep_awake(session)
        digest=await verifier.read_fingerprint(session,offset)
        package.require(digest.hex()==package.sha(image[offset:offset+0x4000]),'Installed firmware differs at '+hex(offset))
        record[field].append(dict(offset=offset,sha256=digest.hex()))
        if (index+1)%32==0:persist()
    verifier.check_blocks(record[field],image);persist()

async def linked(client,spec,record):
    session=PassiveSession(client,spec);await client.start_notify(READ,session.receive)
    await asyncio.sleep(5);await session.read_status('Main',40,queries=startup.QUERIES)
    startup.admit(session.report['queries']);await fresh_status(session,record)
    return session

def probe_setup(record):
    mode=record.get('probe_mode','connected-passive')
    if mode=='connected-passive':package.require(record.get('recovery_pico_present') is True,'Recovery Pico required for attached qualification')
    elif mode=='detached':package.require(record.get('recovery_pico_present') is False and record.get('usb_pico_absent') is True
        and record.get('pico_signal_leads_detached') is True,'Detached trial requires absent Pico USB and owner-confirmed detached signal leads')
    else:raise RuntimeError('Unknown probe setup')

def preimage(record,spec):
    probe_setup(record)
    package.require(record.get('no_active_debugger') is True and not record.get('stage_may_have_been_sent'),'Fresh stopped activation required')
    verified_sources(record,spec);verifier.check_blocks(record.get('before_blocks',[]),spec['before'])
    package.require(record.get('expected_before_sha256')==spec['before_sha'] and record.get('expected_after_sha256')==spec['after_sha'],'Fixed image pair differs')
    verifier.admit_recovery_power(record,datetime.now(timezone.utc))

async def activate_once(session,run,record,persist):
    preimage(record,session.spec)
    with claim(session.spec['mode'],record.get('probe_mode','connected-passive')).open('x') as out:json.dump(dict(run=str(run),scope='One exact signed stage and native restart; never replay'),out)
    record.update(stage_may_have_been_sent=True,status='ONE_FIXED_SIGNED_STAGE_PENDING',
        staged_payload_name=session.spec['name'],staged_payload_sha256=package.sha(session.spec['payload']));persist()
    result,body=await session.rpc(4842,1,session.spec['name'].encode().ljust(196,b'\0'))
    record.update(stage_rpc_result=result,stage_reply_bytes=len(body));persist()
    package.require(result==0 and not body,'Stage not acknowledged; no restart or replay')
    record['stage_acknowledged']=True;persist();await send_restart_once(session,record,persist)

def owned(run,record):
    run=run.resolve(strict=True);package.require(run.is_relative_to(PRIVATE.resolve()),'Private matched worker trial required')
    spec=package.bundle(record['mode'],signed=True);attempt=json.loads(claim(record['mode'],record.get('probe_mode','connected-passive')).read_text())
    package.require(Path(attempt['run']).resolve(strict=True)==run and record.get('stage_acknowledged') is True
        and record.get('stage_rpc_result')==0 and record.get('stage_reply_bytes')==0 and record.get('restart_frame_transmitted') is True
        and record.get('staged_payload_name')==spec['name'] and record.get('staged_payload_sha256')==package.sha(spec['payload']),
        'Acknowledged owned activation required')
    package.require(config_cycle.accepted(config_cycle.classify(run,record)),'Unexplained startup; preserve own stage')
    verifier.check_blocks(record.get('after_blocks',[]),spec['target']);return spec

async def verify_and_retire(run,spec,record,persist):
    device=await BleakScanner.find_device_by_address(ADDRESS,timeout=8);package.require(device is not None,'Mower unavailable for verification')
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await linked(client,spec,record);primary=None
        try:
            await fingerprint_image(session,spec['target'],record,'after_blocks',persist);owned(run,record)
            await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            with (run/'stage-retirement-attempt.json').open('x') as out:json.dump(dict(rpc='4842/2',scope='One owned installer invalidation; no replay'),out)
            result,body=await session.clear_once();record.update(retirement_rpc_result=result,retirement_reply_bytes=len(body));persist()
            package.require(result==0 and not body,'Own stage retirement unconfirmed; keep power')
            record['stage_retirement_acknowledged']=True;persist()
        except Exception as error:primary=error;raise
        finally:
            try:
                await session.service(4664,15);record['final_login_level']=(await session.service(4664,0)).hex()
                package.require(record['final_login_level']=='00','Final logout not verified')
            except Exception as error:
                record['logout_error']=str(error)
                if primary is None:raise
            finally:await startup.close(client,session,record);persist()

def require_diagnostic(probe_mode='connected-passive'):
    attempt=json.loads(claim('diagnostic',probe_mode).read_text());run=Path(attempt['run']).resolve(strict=True)
    record=json.loads((run/'result.json').read_text());spec=owned(run,record)
    package.require(record['status']=='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED'
        and record['stage_retirement_acknowledged'] is True and record['final_login_level']=='00'
        and spec['after_sha']==package.DIAG_SHA,'Accepted current diagnostic required before restore')

def connected_pair():
    qualification=json.loads((PRIVATE/'connected-write-restore-qualification.json').read_text())
    package.require(qualification['status']=='FIXED_WIFI_DELIVERED_WRITE_RESTORE_WIRELESSLY_VERIFIED_PICO_RECOVERY_ATTACHED'
        and qualification['baseline_sha256']==package.BASE_SHA and qualification['owner_final_home_screen'] is True,
        'Accepted attached write/restore pair required before detached qualification')
    package.require(len(qualification['witnesses'])==7,'Complete attached-pair witnesses required')
    for name,digest in qualification['witnesses'].items():
        path=(PRIVATE/name).resolve(strict=True);package.require(path.is_relative_to(PRIVATE.resolve())
            and package.sha(path.read_bytes())==digest,'Attached-pair witness changed '+name)
    for mode in package.SPECS:
        run=Path(qualification['trials'][mode]['run']).resolve(strict=True);record=json.loads((run/'result.json').read_text());spec=owned(run,record)
        package.require(record.get('probe_mode','connected-passive')=='connected-passive'
            and record['status']=='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED'
            and record['stage_retirement_acknowledged'] is True and record['final_login_level']=='00','Attached pair incomplete')
        verifier.check_blocks(record['before_blocks'],spec['before']);verifier.check_blocks(record['after_blocks'],spec['target'])
    return qualification

async def execute(run,spec,record):
    persist=lambda:save(run/'result.json',record)
    try:
        device=await BleakScanner.find_device_by_address(ADDRESS,timeout=8);package.require(device is not None,'Mower unavailable')
        async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
            session=await linked(client,spec,record)
            try:
                files=await startup.listing(session);save(run/'files-before.json',files);baseline=startup.last_log(files)
                package.require(baseline>=0,'Startup log baseline required');record['baseline_log_sequence']=baseline
                await fingerprint_image(session,spec['before'],record,'before_blocks',persist)
                await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                await verify_files(session,spec['files'],record);await preflight(session,record);await fresh_status(session,record);persist()
                try:await activate_once(session,run,record,persist)
                except Exception as error:
                    record['activation_error']=type(error).__name__+': '+str(error);persist()
                    if not record.get('restart_transmission_begun'):raise
            finally:
                if not record.get('restart_transmission_begun'):
                    try:await session.service(4664,15)
                    except Exception as error:record['logout_error']=str(error)
                await startup.close(client,session,record)
        print('ONE_WORKER_RESTART_SENT_ENTER_PIN_IF_REQUESTED',flush=True)
        await startup.observe(run,baseline,record,persist);record['startup_classification']=config_cycle.classify(run,record);persist()
        package.require(config_cycle.accepted(record['startup_classification']),'Unexplained startup; no automatic recovery')
        await verify_and_retire(run,spec,record,persist)
        record.update(status='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',full_image_verified_by_block_fingerprints=True);persist();return 0
    except Exception as error:
        record.update(status='STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY',error=type(error).__name__+': '+str(error),traceback=traceback.format_exc());persist();return 1

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');parser.add_argument('--owner-ready',action='store_true')
    parser.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic')
    parser.add_argument('--probe-mode',choices=('connected-passive','detached'),default='connected-passive')
    parser.add_argument('--leads-detached',action='store_true');args=parser.parse_args(argv);plan=preparation()
    if not args.execute:print('OFFLINE_MATCHED_WIRELESS_ACTIVATION_PREPARED_NO_HARDWARE_ACCESS');return 0
    package.require(args.owner_ready,'Stopped motor-isolated physical readiness required')
    package.require(not claim(args.mode,args.probe_mode).exists(),'Prior activation attempt requires review; never replay')
    package.require(args.leads_detached==(args.probe_mode=='detached'),'Detached mode requires explicit signal-lead confirmation')
    if args.mode=='restore':require_diagnostic(args.probe_mode)
    no_debugger()
    if args.probe_mode=='detached':startup.pico_absent();inventory=[]
    else:inventory=verifier.probe.probe_inventory()
    spec=package.bundle(args.mode,signed=True)
    run=PRIVATE/('wireless-worker-'+('detached-' if args.probe_mode=='detached' else '')+args.mode+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    snapshot=run/'source-snapshot';snapshot.mkdir()
    for name in SOURCES:shutil.copy2(ROOT/name,snapshot/name)
    record=dict(status='PREPARED_FIXED_WIRELESS_WORKER',mode=args.mode,preparation=plan,no_active_debugger=True,
        probe_mode=args.probe_mode,recovery_pico_present=args.probe_mode=='connected-passive',recovery_pico_inventory=inventory,
        usb_pico_absent=args.probe_mode=='detached',pico_signal_leads_detached=args.leads_detached,
        expected_before_sha256=spec['before_sha'],expected_after_sha256=spec['after_sha'],restart_transmission_begun=False,
        scope='Fixed6/23 signed worker; full128-block pre/post proofs, one native stage/restart, stable startup, own-stage retirement. Explicit probe setup recorded; no USB debug access.')
    save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True);code=asyncio.run(execute(run,spec,record));print(record['status'],flush=True);return code

if __name__=='__main__':raise SystemExit(main())
