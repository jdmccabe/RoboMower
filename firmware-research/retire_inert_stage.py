"""One native request to retire the freshly verified owned inert stage.

No restart, firmware programming, raw SPI command, file deletion or endpoint
change. Service denial or an ambiguous reply is never retried. Acknowledged
success still requires an independent guarded header readback.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import json
from pathlib import Path
import struct
import time
from bleak import BleakClient,BleakScanner
from ble_status import READ,frame
from ble_tls_trust_test import TrustSession,ADDRESS
from ble_service_read import service_key
import staged_inert_readback_host as rb

ROOT,PRIVATE=rb.ROOT,rb.PRIVATE
SOURCES=('retire_inert_stage.py','test_retire_inert_stage.py')

def preparation():
    payload,_=rb.validate_preparation()
    plan=json.loads((PRIVATE/'inert-retirement-plan.json').read_text())
    if set(plan['sources'])!=set(SOURCES):raise ValueError('Complete retirement source seal required')
    for name,expected in plan['sources'].items():
        if rb.header.sha(ROOT/name)!=expected:raise ValueError('Retirement source changed: '+name)
    for name,expected in plan['proofs'].items():
        if rb.header.sha(PRIVATE/name)!=expected:raise ValueError('Retirement proof changed: '+name)
    return payload,plan

def owned_readback(path,payload):
    path=path.resolve(strict=True)
    if not path.is_relative_to(PRIVATE.resolve()):raise ValueError('Private staged-readback run required')
    if (path/'native-invalidation-attempt.json').exists():raise ValueError('This stage capture already authorized an invalidation attempt')
    result=json.loads((path/'result.json').read_text())
    if result.get('status')!='SIGNED_INERT_STAGE_FULL_READBACK_VERIFIED_NORMAL_APP_RESTORED_NOT_EXECUTED' or result.get('native_exit_code')!=0 or rb.header.sha(path/'openocd.log')!=result.get('log_sha256'):
        raise ValueError('Accepted explicit owned-stage readback required')
    rb.verify(path,(path/'openocd.log').read_text(errors='replace'),payload)
    age=time.time()-(path/'staged-payload.bin').stat().st_mtime
    if not -5<=age<=120:raise ValueError('Owned-stage byte capture must be within120 seconds before retirement')

class RetirementSession(TrustSession):
    def __init__(self,client):super().__init__(client);self.clear_sent=False
    async def clear_once(self):
        if self.clear_sent:raise ValueError('Native invalidation may already have been sent; never replay')
        self.clear_sent=True
        request=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4842,2,0))
        response=await self.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',4842,2))
        if len(response)!=int.from_bytes(response[17:19],'little')+21:raise ValueError('Native invalidation reply length differs')
        return response[16],response[19:-2]

async def execute(run,record):
    persist=lambda:rb.stage.save(run/'result.json',record)
    try:
        device=await BleakScanner.find_device_by_address(ADDRESS,timeout=10)
        if device is None:raise RuntimeError('Mower not found')
        async with BleakClient(device,timeout=15,pair=False) as client:
            session=RetirementSession(client);await client.start_notify(READ,session.receive)
            try:
                await asyncio.sleep(5)
                queries=(('node_version',96,0),('battery',4106,20),('fota_state',5296,6),('connection',5296,7),('auto_apply',5296,31),('apply_when_suitable',5296,38))
                await session.read_status(queries=queries)
                values=session.report['queries']
                if any(x.get('result')!=0 for x in values) or values[0].get('text')!='40.16_Main-App-P21NA_112.3' or values[1].get('value',0)<20 or [x.get('value') for x in values[2:]]!=[1,0,0,0]:raise RuntimeError('Live retirement version/battery/idle gates failed')
                record['battery_percent']=values[1]['value'];persist()
                await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                claim=Path(record['owned_readback'])/'native-invalidation-attempt.json'
                with claim.open('x') as out:json.dump({'run':str(run),'rpc':'4842/2','scope':'One attempt, no replay'},out)
                record.update(status='ONE_NATIVE_INVALIDATION_REQUEST_PENDING',invalidation_may_have_been_sent=True);persist()
                result,body=await session.clear_once();record.update(native_rpc_result=result,reply_bytes=len(body))
                if result==5:record['status']='SERVICE_ACCESS_DENIED_NO_RETRY'
                elif result!=0 or body:record['status']='NATIVE_INVALIDATION_NOT_CONFIRMED_NO_RETRY'
                else:record['status']='NATIVE_OWN_INERT_STAGE_CLEAR_ACKNOWLEDGED_HEADER_VERIFICATION_PENDING'
                persist()
            finally:
                try:
                    await session.service(4664,15)
                    record['final_login_level']=(await session.service(4664,0)).hex()
                finally:
                    await session.close_link();await client.stop_notify(READ);persist()
        return 0 if record.get('native_rpc_result')==0 and record.get('final_login_level')=='00' else 1
    except Exception as error:
        record.update(status='STOPPED_REVIEW_REQUIRED_NO_RETRY',error=type(error).__name__+': '+str(error));persist();return 1

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');parser.add_argument('--owner-ready',action='store_true');parser.add_argument('--readback-run',type=Path)
    args=parser.parse_args(argv);payload,plan=preparation()
    if not args.execute:print('OFFLINE_INERT_RETIREMENT_VERIFIED_NO_MOWER_ACCESS');return 0
    if not args.owner_ready or args.readback_run is None:raise ValueError('Owner readiness and explicit current owned-stage readback required')
    owned_readback(args.readback_run,payload)
    run=PRIVATE/('inert-retirement-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    record={'status':'PREPARED_OWN_INERT_STAGE_RETIREMENT','preparation':plan,'owned_readback':str(args.readback_run.resolve()),'invalidation_may_have_been_sent':False,'restart_requested':False}
    rb.stage.save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
    code=asyncio.run(execute(run,record));print(record['status'],flush=True);return code

if __name__=='__main__':raise SystemExit(main())
