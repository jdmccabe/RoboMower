"""One ordinary restart of the assembled, stopped mower; never installs firmware.

Checks signed cached sources and service authentication without an operator PIN.
Existing one-shot flash claims are never reused. No stage/erase/motion command.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import hashlib
import json
from functools import lru_cache
from pathlib import Path
import shutil
from bleak import BleakClient,BleakScanner
from bleak.backends.device import BLEDevice
from ble_files import FilesSession
from ble_status import READ
from ble_service_read import service_key
from inert_handoff_host import send_restart_once
from owner_inert_stage import verify_files
from ble_pinless_transfer import TransferSession,getter,BASE_SHA
import prepare_verified_workers as package
import startup_no_pico as startup
import wireless_verifier_host as verifier

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'private/pin-policy-20261030'
CLAIM=PRIVATE/'no-keypad-normal-restart-attempt.json'


class Session(TransferSession,FilesSession):pass


def require(condition,message):
    if not condition:raise RuntimeError(message)


@lru_cache(maxsize=32)
def scalar_width(major,minor):
    model=json.loads((ROOT/'private/main-p21na-112-3-model.json').read_text())['body']
    methods=[]
    for method in model['methods']:
        protocol={p['key']:p['value'] for p in method.get('protocol',[])}
        if protocol.get('msgType')==str(major) and protocol.get('subCmd')==str(minor):methods.append(method)
    require(len(methods)==1 and not methods[0].get('inParams') and len(methods[0].get('outParams',[]))==1,
            'One fixed scalar getter required')
    name=methods[0]['outParams'][0]['type'];types={t['name']:t for t in model['types']};seen=set()
    while name in types:
        require(name not in seen,'Recursive native type');seen.add(name);name=types[name]['type']
    widths={'bool':1,'uint8':1,'uint16':2,'uint32':4}
    require(name in widths,'Unsupported native scalar');return widths[name]


def scalar(major,minor,data):
    require(len(data)==scalar_width(major,minor),'Native status width differs: '+str((major,minor)))
    return int.from_bytes(data,'little')


def admit_restart(record):
    startup.admit(record['live_queries'])
    require(record['stopped_state']==2 and record['active_error']==0 and record['driver_owner']==0,
            'Stopped error-free mower with no driver owner required')
    require(record['pin_required']==0 and record['power_mode']==1,'Require PIN off and Main active required')
    require(record['service_login_level']==2 and record['operator_pin_requests_sent']==0,'Service access without operator PIN required')
    require(record['no_installer_staged'] is True and not record.get('restart_transmission_begun'),
            'Ordinary restart only; no installer or repeated restart')
    verifier.check_blocks(record['before_blocks'],(verifier.ARTIFACTS/'candidate-full.bin').read_bytes())
    expected={name:content for mode in package.SPECS for name,content in package.bundle(mode,signed=True)['files'].items()}
    items=record['file_readbacks']
    require(len(items)==4 and {x['name'] for x in items}==set(expected),'Four cached signed files required')
    for item in items:
        require(item['bytes']==len(expected[item['name']]) and item['sha256']==package.sha(expected[item['name']]),
                'Cached source content differs')


async def linked(client,record):
    session=Session(client);await client.start_notify(READ,session.receive);await asyncio.sleep(5)
    await session.read_status('Main',40,queries=startup.QUERIES)
    startup.admit(session.report['queries']);record['live_queries']=session.report['queries']
    await startup.keep_awake(session);return session


async def image_check(session,record,field,persist):
    image=(verifier.ARTIFACTS/'candidate-full.bin').read_bytes()
    require(hashlib.sha256(image).hexdigest()==BASE_SHA,'Exact accepted baseline required')
    record[field]=[]
    for index,offset in enumerate(range(0,0x200000,0x4000)):
        if index%16==0:await startup.keep_awake(session)
        digest=await verifier.read_fingerprint(session,offset)
        require(digest==hashlib.sha256(image[offset:offset+0x4000]).digest(),'Internal flash differs')
        record[field].append(dict(offset=offset,sha256=digest.hex()))
        if len(record[field])%32==0:persist()
    verifier.check_blocks(record[field],image);persist()


async def current(session,record):
    for field,major,minor in (('stopped_state',4586,2),('active_error',4586,6),
                             ('driver_owner',5000,25),('pin_required',4736,1),('power_mode',4674,1)):
        data=await getter(session,major,minor)
        record[field]=scalar(major,minor,data)
    # Source reads may take time. Re-read every power/FOTA/identity gate directly
    # before claiming the restart, rather than reusing connection-time values.
    queries=[]
    for name,major,minor in startup.QUERIES:
        data=await getter(session,major,minor);item=dict(name=name,result=0)
        if name=='node_version':item['text']=data.rstrip(b'\0').decode('ascii')
        else:item['value']=scalar(major,minor,data)
        queries.append(item)
    record['live_queries']=queries;record['power_measurement_utc']=datetime.now(timezone.utc).isoformat()


async def execute(run,record):
    def persist():(run/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    contents={n:d for mode in package.SPECS for n,d in package.bundle(mode,signed=True)['files'].items()}
    device=await BleakScanner.find_device_by_address(startup.ADDRESS,timeout=8);require(device is not None,'Mower unavailable')
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await linked(client,record)
        try:
            await image_check(session,record,'before_blocks',persist)
            await current(session,record);persist()
            files=await startup.listing(session);baseline=startup.last_log(files);require(baseline>=0,'Closed-log baseline required')
            record['baseline_log_sequence']=baseline
            await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            record['service_login_level']=int.from_bytes(await session.service(4664,0),'little')
            await verify_files(session,contents,record);await current(session,record);persist()
            admit_restart(record)
            with CLAIM.open('x') as out:json.dump(dict(run=str(run),scope='One ordinary native restart, never replay; no installer'),out)
            await send_restart_once(session,record,persist)
        finally:
            if not record.get('restart_transmission_begun'):
                try:await session.service(4664,15)
                except Exception as error:record['logout_error']=type(error).__name__
            await startup.close(client,session,record);persist()
    print('ONE_ORDINARY_RESTART_SENT_NO_KEYPAD_INPUT_REQUESTED',flush=True)
    await startup.observe(run,baseline,record,persist)
    require(len(record['main_startup_markers'])==1 and record['stable_version_checks']>=12,
            'Unexpected startup; preserve state and never replay')
    device=await BleakScanner.find_device_by_address(startup.ADDRESS,timeout=8);require(device is not None,'Post-restart radio unavailable')
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await linked(client,record)
        try:
            await image_check(session,record,'after_blocks',persist)
            record['post_restart_status']={}
            for name,major,minor in (('mower_state',4586,2),('error',4586,6),('local_operator',4664,12),
                                    ('pin_required',4736,1),('power_mode',4674,1)):
                record['post_restart_status'][name]=int.from_bytes(await getter(session,major,minor),'little')
            await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            require(await session.service(4664,0)==b'\2','Post-restart service access failed')
            record['service_access_after_restart']=True
            await session.service(4664,15);require(await session.service(4664,0)==b'\0','Post-restart logout failed')
            record['final_login_level']=0
        finally:await startup.close(client,session,record);persist()
    record['status']='NO_KEYPAD_NORMAL_RESTART_SERVICE_ACCESS_AND_UNCHANGED_FULL_IMAGE_VERIFIED';persist()


async def access_only(run,record):
    def persist():(run/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    # The address was already rediscovered and identity-verified on this PC.
    # WinRT's BLEDevice path avoids requiring another short discovery window.
    device=BLEDevice(startup.ADDRESS,'AM440 iQ',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await linked(client,record)
        try:
            await current(session,record)
            record['local_operator']=int.from_bytes(await getter(session,4664,12),'little')
            record['trusted_safety_pin']=int.from_bytes(await getter(session,4664,8),'little')
            await image_check(session,record,'blocks',persist)
            await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            require(await session.service(4664,0)==b'\2','Direct-address service access failed')
            record['service_login_level']=2
            host=await session.service(5296,5);require(len(host)==102,'Backend host response malformed')
            record['backend_host_read_without_pin']=True
            # Verify a complete cached signature file, not another large bulk read.
            spec=package.bundle('diagnostic',signed=True)
            await verify_files(session,{n:b for n,b in spec['files'].items() if n.endswith('.sig')},record)
            await session.service(4664,15);require(await session.service(4664,0)==b'\0','Service logout failed')
            record['final_login_level']=0
            record['status']='KNOWN_ADDRESS_SERVICE_ACCESS_AFTER_IDLE_VERIFIED_NO_PIN_NO_RESTART'
        finally:await startup.close(client,session,record);persist()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true')
    parser.add_argument('--access-only',action='store_true',help='Known-address connection, image/service/signature reads only; never restart')
    args=parser.parse_args()
    package.validate_preparation()
    if not args.execute:print('OFFLINE_ORDINARY_STARTUP_PROBE_NO_INSTALLER');return
    if args.access_only:
        run=PRIVATE/('known-address-access-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
        record=dict(status='KNOWN_ADDRESS_ACCESS_PENDING',operator_pin_requests_sent=0,no_installer_staged=True,
                    restart_transmission_begun=False,source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    connection_mode='known-public-device',scope='Image/status/cached signature reads, service login/logout and temporary keep-awake only; no PIN, restart, firmware, settings or motion.')
        print('RUN_DIRECTORY='+str(run),flush=True)
        try:asyncio.run(access_only(run,record));code=0
        except Exception as error:record.update(status='KNOWN_ADDRESS_ACCESS_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
        (run/'result.json').write_text(json.dumps(record,indent=2)+'\n');print(record['status'],flush=True);raise SystemExit(code)
    require(not CLAIM.exists(),'Prior ordinary restart attempt requires review; never replay')
    startup.pico_absent()
    # The last installer owned by this investigation was retired and accepted.
    q=json.loads((package.PRIVATE/'detached-write-restore-qualification.json').read_text())
    require(q['status']=='DETACHED_SIGNED_WRITE_RESTORE_ACCEPTED' and q['baseline_sha256']==BASE_SHA,
            'Accepted restored image and retired own installer required')
    for name,digest in q['witnesses'].items():
        path=(package.PRIVATE/name).resolve(strict=True)
        require(path.is_relative_to(package.PRIVATE.resolve()) and package.sha(path.read_bytes())==digest,
                'Accepted detached-restore witness changed')
    run=PRIVATE/('no-keypad-startup-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    shutil.copyfile(Path(__file__),run/Path(__file__).name)
    record=dict(status='PREPARED_ONE_ORDINARY_RESTART_NO_INSTALLER',no_installer_staged=True,
                operator_pin_requests_sent=0,restart_transmission_begun=False,baseline_sha256=BASE_SHA,
                physical_setup='Owner confirms mower reassembled, awake/stopped and Pico disconnected; ordinary native restart only.',
                limits='No firmware programmed/staged; a complete unattended flash cycle is not claimed. UI PIN screen is not directly observed.')
    print('RUN_DIRECTORY='+str(run),flush=True)
    try:asyncio.run(execute(run,record));code=0
    except Exception as error:record.update(status='NO_KEYPAD_STARTUP_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
    (run/'result.json').write_text(json.dumps(record,indent=2)+'\n');print(record['status'],flush=True);raise SystemExit(code)


if __name__=='__main__':main()
