"""Pinned Pico bootstrap and wireless internal-flash fingerprint verification.

Offline by default. Installation/restoration is one explicit attempt, without
automatic recovery. Postboot proof is separate from before-boot programming.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import first_write_host as probe
import owner_auth_host as owner
import prepare_wireless_verifier as builder

ROOT=builder.ROOT
PRIVATE=ROOT/'private/wireless-image-verification-20261030'
ARTIFACTS=PRIVATE/'artifacts'
PLAN=PRIVATE/'execution-plan.json'
CONTROLLER='controller-offline-20261030T062005186870Z'
RESTORED='../owner-updater-20261024/passive-image-readback-20261030T052907101094Z'
HEADER='../owner-updater-20261024/header-live-20261030T053023588163Z'
PROOFS=('native-block-check-v7-full.txt','host-checks-v2.txt',CONTROLLER+'/result.json',CONTROLLER+'/openocd.log',
        RESTORED+'/result.json',RESTORED+'/full-flash.bin',HEADER+'/result.json',HEADER+'/openocd.log',HEADER+'/spi-header.bin')
CANDIDATE_SHA='0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'
SECTORS={21:0x1a0000,23:0x1e0000}
SOURCES=('wireless_verifier_host.py','test_wireless_verifier_host.py','prepare_wireless_verifier.py',
         'test_wireless_verifier.py','440iq_wireless_verifier.tcl','test_wireless_verifier_controller.tcl',
         'run_wireless_verifier_offline.py','440iq_owner_auth.tcl','startup_no_pico.py',
         'startup_config_cycle.py','passive_verify_image.py','test_owner_auth_controller.tcl',
         'test_owner_file_verifier.py','test_owner_installer_policy.py','first_write_host.py','owner_auth_host.py',
         'ble_status.py','ble_files.py','ble_tls_trust_test.py','ble_operator_check.py','ble_service_read.py','ram_flash_host.py')

def require(condition,message):
    if not condition:raise RuntimeError(message)
def sha(data):return hashlib.sha256(data).hexdigest()
def save(path,record):path.write_text(json.dumps(record,indent=2))

def validate_artifacts():
    manifest=json.loads((ARTIFACTS/'manifest.json').read_text())
    for name,digest in manifest['files'].items():
        require(Path(name).name==name and sha((ARTIFACTS/name).read_bytes())==digest,'Changed artifact '+name)
    original=(ARTIFACTS/'original-full.bin').read_bytes();candidate=(ARTIFACTS/'candidate-full.bin').read_bytes()
    require(len(original)==len(candidate)==0x200000 and sha(original)==builder.BASE_SHA
            and sha(candidate)==CANDIDATE_SHA,'Exact approved full images required')
    reproduced,_=builder.build(original)
    require(reproduced==candidate,'Candidate does not reproduce')
    require(original[:0x1a0000]==candidate[:0x1a0000] and original[0x1c0000:0x1e0000]==candidate[0x1c0000:0x1e0000],
            'Candidate changed bytes outside21/23')
    for phase,image in (('original',original),('candidate',candidate)):
        for number,offset in SECTORS.items():
            require((ARTIFACTS/f'{phase}-sector-{number:02d}.bin').read_bytes()==image[offset:offset+0x20000],
                    'Sector fragment differs from full image')
    return manifest

def preparation():
    owner.validate_preparation();manifest=validate_artifacts();plan=json.loads(PLAN.read_text())
    require(plan['status']=='OFFLINE_GUARDED_VERIFIER_BOOTSTRAP_READY_NOT_INSTALLED'
            and set(plan['sources'])==set(SOURCES) and set(plan['proofs'])==set(PROOFS),'Complete verifier source/proof seal required')
    for name,digest in plan['sources'].items():require(sha((ROOT/name).read_bytes())==digest,'Prepared source changed '+name)
    for name,digest in plan['proofs'].items():require(sha((PRIVATE/name).read_bytes())==digest,'Prepared proof changed '+name)
    require(sha((ARTIFACTS/'manifest.json').read_bytes())==plan['manifest_sha256'],'Changed artifact manifest')
    controller=json.loads((PRIVATE/CONTROLLER/'result.json').read_text())
    require(controller['status']=='OFFLINE_CONTROLLER_24_CASES_PASSED' and controller['cases']==24
            and controller['native_exit_code']==0 and controller['hardware_access'] is False
            and controller['log_sha256']==sha((PRIVATE/CONTROLLER/'openocd.log').read_bytes()),'Native controller proof incomplete')
    restored=json.loads((PRIVATE/RESTORED/'result.json').read_text())
    require(restored['status']=='PASSIVE_RESTORE_COMPLETE_IMAGE_VERIFIED' and restored['native_exit_code']==0
            and restored['sha256']==builder.BASE_SHA and sha((PRIVATE/RESTORED/'full-flash.bin').read_bytes())==builder.BASE_SHA,
            'Accepted complete restored baseline required')
    header=json.loads((PRIVATE/HEADER/'result.json').read_text())
    require(header['status']=='HEADER_CAPTURED_NORMAL_APP_RESUMED' and header['native_exit_code']==0
            and header['header']['native_spi_read_success'] is True and (PRIVATE/HEADER/'spi-header.bin').read_bytes()==b'\xff'*24
            and header['log_sha256']==sha((PRIVATE/HEADER/'openocd.log').read_bytes()),'Accepted erased installer header required')
    return plan,manifest

def verify_program(run,mode,log):
    require(mode in ('install','restore'),'Fixed verifier mode required')
    phase='candidate' if mode=='install' else 'original';expected=(ARTIFACTS/(phase+'-full.bin')).read_bytes()
    before=(run/(phase+'-before.bin')).read_bytes();original=(ARTIFACTS/'original-full.bin').read_bytes()
    require(len(before)==0x200000,'Complete preimage required')
    if mode=='install':require(before==original,'Install preimage is not accepted e596')
    else:require(before[:0x1a0000]==original[:0x1a0000] and before[0x1c0000:0x1e0000]==original[0x1c0000:0x1e0000],
                 'Restoration would change unrelated bytes')
    after=(run/(phase+'-before-boot.bin')).read_bytes()
    require(len(after)==0x200000 and after==expected,'Complete before-boot image differs')
    lines=log.splitlines()
    for marker in (phase+' FULL_IMAGE_EXACT_BEFORE_BOOT',phase+' INITIAL_APP_SEEN_POSTBOOT_IMAGE_PROOF_PENDING',
                   phase+' PHASE_COMPLETE','OWNER_AUTH_DEBUG_SETTINGS_RESTORED','OWNER_AUTH_OPERATION_COMPLETE',
                   'WIRELESS_VERIFIER_NATIVE_COMPLETE_POSTBOOT_PROOF_PENDING'):
        require(lines.count(marker)==1,'Missing or repeated completion marker '+marker)
    require('RESTORE_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED' not in log,'Controller stopped for recovery')
    require([x for x in lines if x.startswith('CONTROLLED_RESET ')]==['CONTROLLED_RESET 1 init','CONTROLLED_RESET 2 halt'],
            'Unexpected reset sequence')
    sequence=[]
    for number,offset in SECTORS.items():
        if before[offset:offset+0x20000]!=expected[offset:offset+0x20000]:
            sequence.append(f'{phase} ERASE_AND_WRITE_SECTOR {number}')
            require((run/f'{phase}-sector-{number:02d}-readback.bin').read_bytes()==expected[offset:offset+0x20000],
                    'Sector readback differs')
    require([x for x in lines if ' ERASE_AND_WRITE_SECTOR ' in x]==sequence,'Unexpected write order or scope')
    return dict(before_sha256=sha(before),before_boot_sha256=sha(after),programmed_sectors=len(sequence))

async def live_status(record,include_log_baseline=False):
    import startup_no_pico as startup
    from bleak import BleakClient,BleakScanner
    device=await BleakScanner.find_device_by_address(startup.ADDRESS,timeout=8)
    require(device is not None,'Mower radio unavailable; wake/PIN needed')
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await startup.linked(client)
        try:
            record['live_queries']=session.report['queries']
            if include_log_baseline:
                files=await startup.listing(session)
                require(not any(x['path'].lstrip('/').startswith(builder.PREFIX.decode()) for x in files),
                        'Reserved virtual checksum namespace already exists as a real file')
                record['baseline_log_sequence']=startup.last_log(files)
                require(record['baseline_log_sequence']>=0,'Known startup log baseline required')
        finally:await startup.close(client,session,record)

def admitted_program_trial(path):
    path=path.resolve(strict=True);require(path.is_relative_to(PRIVATE.resolve()),'Explicit private verifier trial required')
    record=json.loads((path/'result.json').read_text())
    require(record['status']=='BEFORE_BOOT_IMAGE_VERIFIED_INITIAL_APP_SEEN_POSTBOOT_PROOF_PENDING'
            and record['native_exit_code']==0 and sha((path/'openocd.log').read_bytes())==record['native_log_sha256'],
            'Completed native programming proof required')
    verify_program(path,record['mode'],(path/'openocd.log').read_text(errors='replace'))
    phase='candidate' if record['mode']=='install' else 'original'
    return record,(ARTIFACTS/(phase+'-full.bin')).read_bytes()

def program(mode,plan):
    require(mode in ('install','restore'),'Explicit fixed operation required')
    claim=PRIVATE/(mode+'-attempt.json');require(not claim.exists(),'Prior programming attempt requires review; never replay')
    run=PRIVATE/(mode+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    record=dict(status='PREPARED_NO_FLASH_ACCESS',mode=mode,preparation=plan)
    save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
    try:
        if mode=='install':
            asyncio.run(live_status(record,include_log_baseline=True));record['power_measurement_utc']=datetime.now(timezone.utc).isoformat()
        else:
            try:
                asyncio.run(live_status(record,include_log_baseline=True));record['power_measurement_utc']=datetime.now(timezone.utc).isoformat()
            except Exception as error:
                record['read_only_power_query_error']=type(error).__name__+': '+str(error)
                attempt=json.loads((PRIVATE/'install-attempt.json').read_text());previous=Path(attempt['run']).resolve(strict=True)
                require(previous.is_relative_to(PRIVATE.resolve()),'Private prior install required')
                before=json.loads((previous/'result.json').read_text());admit_recovery_power(before,datetime.now(timezone.utc))
                record['power_basis']=dict(install_trial=str(previous),measured_utc=before['power_measurement_utc'],queries=before['live_queries'])
        record['usb_inventory']=probe.probe_inventory()
        snapshot=run/'source-snapshot';snapshot.mkdir()
        for name in SOURCES:shutil.copyfile(ROOT/name,snapshot/name)
        shutil.copyfile(PLAN,snapshot/PLAN.name);shutil.copyfile(ARTIFACTS/'manifest.json',snapshot/'manifest.json')
        with claim.open('x') as out:json.dump({'run':str(run),'scope':'One fixed21/23 operation; no automatic replay/recovery'},out)
        record['status']='NATIVE_PROGRAMMING_PENDING_KEEP_POWER_AND_PICO_CONNECTED';save(run/'result.json',record)
        command=[str(probe.EXE),'-s',str(probe.TOOL/'openocd/scripts'),'-s',str(ROOT),'-f',str(probe.CFG),
                 '-f',str(ROOT/'440iq_wireless_verifier.tcl'),'-c',
                 'init; mower_wireless_verifier '+probe.tcl_path(ARTIFACTS)+' '+probe.tcl_path(run)+' '+mode+'; shutdown']
        with (run/'openocd.log').open('wb') as out:
            result=subprocess.run(command,cwd=ROOT,stdout=out,stderr=subprocess.STDOUT)
        record.update(native_exit_code=result.returncode,native_log_sha256=sha((run/'openocd.log').read_bytes()))
        require(result.returncode==0,'Native operation stopped; inspect before any reset or restoration')
        record['programming_proof']=verify_program(run,mode,(run/'openocd.log').read_text(errors='replace'))
        record['status']='BEFORE_BOOT_IMAGE_VERIFIED_INITIAL_APP_SEEN_POSTBOOT_PROOF_PENDING'
        save(run/'result.json',record);print(record['status'],flush=True);return 0
    except Exception as error:
        record.update(status='STOPPED_KEEP_POWER_AND_PICO_CONNECTED_NO_RETRY',error=type(error).__name__+': '+str(error))
        save(run/'result.json',record);print(record['status']+': '+record['error'],flush=True);return 1

def admit_recovery_power(record,now):
    measured=datetime.fromisoformat(record['power_measurement_utc']);age=(now-measured).total_seconds()
    queries=record['live_queries']
    require(0<=age<=900 and len(queries)==7 and all(x.get('result')==0 for x in queries)
            and queries[0].get('text')=='40.16_Main-App-P21NA_112.3' and queries[1].get('value')==123456789
            and 20<=queries[2].get('value',0)<=100 and [x.get('value') for x in queries[3:]]==[1,0,0,0],
            'Recovery requires a fresh approved identity/battery/idle measurement; no erase allowed')

def check_blocks(blocks,image):
    require(len(image)==0x200000 and len(blocks)==128,'All128 fixed blocks required')
    for item,offset in zip(blocks,range(0,0x200000,builder.BLOCK)):
        require(item['offset']==offset and item['sha256']==sha(image[offset:offset+builder.BLOCK]),'Block offset or fingerprint differs')

async def read_fingerprint(session,offset):
    from ble_status import frame
    require(type(offset) is int and 0<=offset<0x200000 and offset%builder.BLOCK==0,'Fixed aligned internal-flash block required')
    data=b'\1\1\0'+builder.PREFIX+f'{offset:06x}'.encode()+b'\0'
    request=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',5826,1,len(data))+data)
    response=await session.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',5826,1))
    require(len(response)>=21 and len(response)==int.from_bytes(response[17:19],'little')+21 and response[16]==0,
            'Fingerprint operation rejected or reply malformed; no retry')
    content=response[19:-2]
    require(len(content)==36 and content[:4]==b'\x20\0\0\0','Unexpected fingerprint length')
    return content[4:]

async def fingerprints(run,image,record):
    import startup_no_pico as startup
    from bleak import BleakClient,BleakScanner
    device=await BleakScanner.find_device_by_address(startup.ADDRESS,timeout=8);require(device is not None,'Mower unavailable')
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await startup.linked(client)
        try:
            record['live_queries']=session.report['queries'];record['blocks']=[]
            for index,offset in enumerate(range(0,0x200000,builder.BLOCK)):
                if index%8==0:await startup.keep_awake(session)
                digest=await read_fingerprint(session,offset)
                require(digest==hashlib.sha256(image[offset:offset+builder.BLOCK]).digest(),'Installed block differs at '+hex(offset))
                record['blocks'].append(dict(offset=offset,sha256=digest.hex()));save(run/'result.json',record)
                if len(record['blocks'])%32==0:print('VERIFIED_BLOCKS='+str(len(record['blocks'])),flush=True)
            check_blocks(record['blocks'],image)
        finally:await startup.close(client,session,record)

def wireless_check(phase):
    image=(ARTIFACTS/(phase+'-full.bin')).read_bytes()
    run=PRIVATE/('wireless-check-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    record=dict(status='PREPARED_READ_ONLY_BLOCK_FINGERPRINT_CHECK',expected_full_image_sha256=sha(image),
                scope='Fixed2MiB flash,128 non-overlapping16KiB SHA256 blocks; no flash write, stage, reset, file creation or endpoint change.')
    print('RUN_DIRECTORY='+str(run),flush=True)
    try:
        asyncio.run(fingerprints(run,image,record));record['status']='ALL_128_BLOCK_FINGERPRINTS_MATCH_FULL_EXPECTED_IMAGE';code=0
    except Exception as error:record.update(status='STOPPED_WIRELESS_CHECK_NO_WRITE_OR_RETRY',error=type(error).__name__+': '+str(error));code=1
    save(run/'result.json',record);print(record['status'],flush=True);return code

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--owner-ready',action='store_true')
    parser.add_argument('--mode',choices=('install','restore','wireless-check'),default='install')
    parser.add_argument('--expected',choices=('original','candidate'),default='candidate')
    args=parser.parse_args(argv);plan,_=preparation()
    if not args.execute:print('OFFLINE_VERIFIER_PREPARATION_VALIDATED_NO_HARDWARE_ACCESS');return 0
    require(args.owner_ready,'Owner readiness for awake stopped motor-isolated setup required')
    if args.mode=='wireless-check':return wireless_check(args.expected)
    return program(args.mode,plan)

if __name__=='__main__':raise SystemExit(main())
