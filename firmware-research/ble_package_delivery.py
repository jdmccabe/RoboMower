"""Deliver a temporary copy of the exact signed package over BLE, then remove it.

No operator PIN, stage, restart, firmware erase/program, settings or motor command.
Uses the accepted upload/readback implementation with a fixed isolated provider.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import secrets
from types import SimpleNamespace
from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_service_read import service_key
from ble_pinless_transfer import file_job
from no_keypad_startup import Session,linked,current,image_check,require,BASE_SHA
import prepare_verified_workers as package
import verified_worker_upload as upload
import startup_no_pico as startup
from wifi_file_probe import absent

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'private/pin-policy-20261030'


def temporary_files(nonce):
    require(len(nonce)==16 and all(c in '0123456789abcdef' for c in nonce),'Exact temporary nonce required')
    spec=package.bundle('diagnostic',signed=True)
    signature=spec['files'][Path(spec['name']).with_suffix('.sig').name]
    stem='cxu-'+nonce
    return {stem+'.bin':spec['payload'],stem+'.sig':signature}


def template(contents):
    # Same immutable transfer algorithm used in the accepted Wi-Fi uploads.
    # Only this isolated module's fixed-file provider is changed.
    module=upload.transfer_template()
    module.package=SimpleNamespace(SPECS={'temporary':None},bundle=lambda mode:{'files':contents},
                                   require=package.require,sha=package.sha)
    return module


def deliver_and_remove(rpc,contents,record):
    module=template(contents);record['own_file_removals']=[]
    try:
        module.upload(rpc,contents,record,lambda:None,verify_readback=True)
        require(record['retained_files']==list(contents) and all(x.get('verified') and x.get('closed') for x in record['files']),
                'Both exact signed files must be present, closed and read back')
        record['both_files_delivered_and_verified']=True
    finally:
        # The upload helper owns its failure cleanup. Do not replay that cleanup.
        if record.get('both_files_delivered_and_verified'):
            for name in contents:
                result,body=rpc(4826,7,b'\0'+name.encode()+b'\0')
                require(result==0 and not body,'Own copied package removal failed; no replay')
                absent(rpc,name.encode());record['own_file_removals'].append(name)


async def execute(run,record,contents):
    def persist():(run/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    device=BLEDevice(startup.ADDRESS,'AM440 iQ',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await linked(client,record)
        try:
            await current(session,record)
            require(record['stopped_state']==2 and record['active_error']==0 and record['driver_owner']==0
                    and record['pin_required']==0 and record['power_mode']==1,'Stopped PIN-off setup required')
            await image_check(session,record,'blocks',persist)
            await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            require(await session.service(4664,0)==b'\2','Service access required')
            record['service_login_level']=2;record['delivery']={};persist()
            try:
                await file_job(session,lambda rpc:deliver_and_remove(rpc,contents,record['delivery']),record['delivery'])
            finally:persist()
            require(set(record['delivery']['own_file_removals'])==set(contents),'Both copied files must be absent')
            await image_check(session,record,'after_blocks',persist)
            record['status']='SIGNED_FIRMWARE_AND_SIGNATURE_BLE_DELIVERY_VERIFIED_NO_PIN_NOT_STAGED'
        finally:
            try:
                await session.service(4664,15)
                require(await session.service(4664,0)==b'\0','Final logout failed')
                record['final_login_level']=0
            finally:await startup.close(client,session,record);persist()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args()
    package.validate_preparation()
    if not args.execute:print('OFFLINE_FIXED_SIGNED_PACKAGE_DELIVERY_ONLY_NO_INSTALLER');return
    contents=temporary_files(secrets.token_hex(8))
    run=PRIVATE/('signed-ble-delivery-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    record=dict(status='PREPARED_SIGNED_BLE_COPY_NO_STAGE',baseline_sha256=BASE_SHA,operator_pin_requests_sent=0,
                connection_mode='known-public-device',source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                files_expected=[dict(name=n,bytes=len(b),sha256=package.sha(b)) for n,b in contents.items()],
                scope='Exact qualified signed diagnostic worker and signature copied to fresh names, read back and removed. No stage, restart, firmware programming, settings, motion or operator PIN.')
    print('RUN_DIRECTORY='+str(run),flush=True)
    try:asyncio.run(execute(run,record,contents));code=0
    except Exception as error:record.update(status='SIGNED_BLE_DELIVERY_STOPPED_NO_STAGE_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
    (run/'result.json').write_text(json.dumps(record,indent=2)+'\n');print(record['status'],flush=True);raise SystemExit(code)


if __name__=='__main__':main()
