"""Stage the exact signed inert package once; never reset or execute it.

Offline validation is the default. Execution requires owner readiness, the
accepted empty-header capture and exact file readback immediately before the
native signed-file staging command. Ambiguous staging is never retried.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import struct

from bleak import BleakClient, BleakScanner
from ble_status import READ, WRITE, frame
from ble_tls_trust_test import TrustSession, ADDRESS
from ble_service_read import service_key
import owner_inert_upload as package

ROOT, PRIVATE = package.ROOT, package.PRIVATE
PLAN = PRIVATE / 'staging-plan.json'
CLAIM = PRIVATE / 'staging-attempt-claim.json'
HEADER_RUN = PRIVATE / 'header-live-20261025T024415703594Z'
STAGE_ARGUMENT = package.PAYLOAD_NAME.encode('ascii').ljust(196,b'\0')
SOURCES = ('owner_inert_stage.py','test_owner_inert_stage.py','test_native_owner_staging.py',
           'owner_inert_upload.py','ble_status.py','ble_tls_trust_test.py',
           'ble_operator_check.py','ble_service_read.py')


def save(path, record):
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(record,indent=2))
    temporary.replace(path)


def validate_preparation():
    files=package.bundle()
    package.approved_install(json.loads((PRIVATE/'live-20261025T014246308645Z-install/result.json').read_text()))
    uploaded=json.loads((PRIVATE/'signed-upload-20261025T015605Z/result.json').read_text())
    package.require(uploaded.get('status')=='SIGNED_INERT_PACKAGE_WIFI_UPLOAD_READBACK_AND_ENDPOINT_CLEANUP_VERIFIED_NOT_STAGED',
                    'Accepted signed Wi-Fi upload required')
    header=json.loads((HEADER_RUN/'result.json').read_text())
    package.require(header.get('status')=='HEADER_CAPTURED_NORMAL_APP_RESUMED'
        and header.get('native_exit_code')==0
        and header.get('header',{}).get('classification')=='ERASED_HEADER_NO_VALID_STAGED_INSTALLER'
        and header.get('header',{}).get('native_spi_read_success') is True
        and (HEADER_RUN/'spi-header.bin').read_bytes()==b'\xff'*24
        and package.digest((HEADER_RUN/'openocd.log').read_bytes())==header.get('log_sha256'),
        'Accepted empty SPI-header capture required')
    plan=json.loads(PLAN.read_text())
    package.require(package.digest((PRIVATE/'auth-artifacts/candidate-full.bin').read_bytes())==package.IMAGE_SHA,
                    'Native staging proof image differs from installed candidate')
    package.require(set(plan['sources'])==set(SOURCES),'Complete staging source seal required')
    for name,expected in plan['sources'].items():
        package.require(package.digest((ROOT/name).read_bytes())==expected,'Prepared source changed: '+name)
    for name,expected in plan['proofs'].items():
        package.require(package.digest((PRIVATE/name).read_bytes())==expected,'Prepared proof changed: '+name)
    return files,plan


class StageSession(TrustSession):
    def __init__(self,client):
        super().__init__(client);self.stage_sent=False

    async def rpc(self,major,minor,data=b''):
        command=(major,minor)
        if command==(4826,2):
            package.require(data in [b'\0\1\0\0\0'+n.encode()+b'\0' for n in (package.PAYLOAD_NAME,package.SIGNATURE_NAME)],
                            'Only exact package read-open allowed')
        elif command==(4826,4):
            package.require(len(data)==8 and 1<=int.from_bytes(data[4:],'little')<=1800,'Bounded file read required')
        elif command==(4826,3):package.require(len(data)==4,'Exact file handle required')
        elif command==(4842,1):
            package.require(data==STAGE_ARGUMENT and not self.stage_sent,'Only one exact signed-package stage allowed')
            self.stage_sent=True  # Set before sending, including an ambiguous acknowledgement.
        elif command not in {(96,0),(4106,20),(5296,6),(5296,7),(5296,31),(5296,38),(4826,0),(4826,1)} or data:
            raise ValueError('Outside inert-staging allowlist')
        request=self.prepare_request(frame(self.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,len(data))+data))
        for offset in range(0,len(request),17):
            await self.client.write_gatt_char(WRITE,request[offset:offset+17],response=False)
        async with asyncio.timeout(90 if command==(4842,1) else 10):
            while True:
                response=await self.queue.get()
                if self.response_matches(request,response,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',major,minor)):
                    package.require(len(response)==int.from_bytes(response[17:19],'little')+21,'RPC response length differs')
                    return response[16],response[19:-2]


async def checked_rpc(session,major,minor,data=b''):
    result,body=await session.rpc(major,minor,data)
    package.require(result==0,f'Staging read operation {major}/{minor} failed: {result}')
    return body


async def verify_files(session,files,record):
    record['file_readbacks']=[]
    for name,expected in files.items():
        handle=await checked_rpc(session,4826,2,b'\0\1\0\0\0'+name.encode()+b'\0')
        package.require(len(handle)==4,'Read-open handle differs')
        received=bytearray()
        try:
            while len(received)<len(expected):
                count=min(1800,len(expected)-len(received))
                body=await checked_rpc(session,4826,4,handle+struct.pack('<I',count))
                package.require(len(body)==count+4 and body[:4]==struct.pack('<I',count)
                    and body[4:]==expected[len(received):len(received)+count],'Exact signed-file readback differs')
                received.extend(body[4:])
            package.require(await checked_rpc(session,4826,4,handle+struct.pack('<I',1))==bytes(4),'Unexpected trailing file bytes')
        finally:
            # A lost close acknowledgement is not replayed.
            package.require(await checked_rpc(session,4826,3,handle)==b'','Read close failed')
        record['file_readbacks'].append({'name':name,'bytes':len(received),'sha256':package.digest(received)})


async def stage(session,files,record,persist):
    expected=(((96,0),b'40.16_Main-App-P21NA_112.3\0'),((5296,6),b'\1'),
              ((5296,7),b'\0'),((5296,31),b'\0'),((5296,38),b'\0'),
              ((4826,0),b'\1'),((4826,1),b'\1\0\0\0\0'))
    for (major,minor),wanted in expected:
        body=await checked_rpc(session,major,minor)
        if (major,minor)==(96,0):package.require(body.rstrip(b'\0')==wanted.rstrip(b'\0'),'Unexpected firmware')
        else:package.require(body==wanted,f'Pre-stage state {major}/{minor} differs')
    battery=await checked_rpc(session,4106,20)
    package.require(1<=len(battery)<=4 and 20<=int.from_bytes(battery,'little')<=100,'At least20 percent battery required')
    record['battery_percent']=int.from_bytes(battery,'little')
    await verify_files(session,files,record)
    record.update(status='STAGING_COMMAND_SENT_KEEP_POWER_AND_PICO_CONNECTED',stage_command_may_have_been_sent=True)
    persist()
    result,body=await session.rpc(4842,1,STAGE_ARGUMENT)
    record.update(staging_rpc_result=result,staging_reply_bytes=len(body))
    package.require(result==0 and not body,'Native staging failed or returned unexpected data; do not retry')
    record.update(status='NATIVE_SIGNED_INERT_STAGING_ACKNOWLEDGED_READBACK_PENDING',stage_acknowledged=True,
                  reset_requested=False,installer_execution_requested=False)
    persist()


async def execute(run,files,record):
    persist=lambda:save(run/'result.json',record)
    session=None
    try:
        device=await BleakScanner.find_device_by_address(ADDRESS,timeout=10)
        package.require(device is not None,'Mower not found')
        async with BleakClient(device,timeout=15,pair=False) as client:
            session=StageSession(client);await client.start_notify(READ,session.receive)
            try:
                await asyncio.sleep(5)
                await session.read_status(queries=(('node_version',96,0),))
                package.require(session.report['queries'][0].get('text')=='40.16_Main-App-P21NA_112.3','Unexpected target')
                await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                await stage(session,files,record,persist)
            finally:
                try:
                    await session.service(4664,15)
                    record['final_login_level']=(await session.service(4664,0)).hex()
                    package.require(record['final_login_level']=='00','Logout not verified')
                finally:
                    await session.close_link();await client.stop_notify(READ);persist()
        record['logout_verified']=True
        persist();return 0
    except Exception as error:
        record.update(status='STOPPED_REVIEW_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED',error=type(error).__name__+': '+str(error))
        persist();return 1


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--owner-ready',action='store_true')
    args=parser.parse_args(argv);files,plan=validate_preparation()
    if not args.execute:print('OFFLINE_INERT_STAGING_PREPARATION_VERIFIED_NO_MOWER_ACCESS');return 0
    package.require(args.owner_ready,'Owner physical readiness required')
    run=PRIVATE/('staging-live-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    # An exclusive persistent claim prevents stale empty-header evidence from
    # authorizing another attempt after any possibly sent staging command.
    with CLAIM.open('x') as claim:json.dump({'run':str(run),'empty_header_result':str(HEADER_RUN/'result.json')},claim)
    run.mkdir();snapshot=run/'source-snapshot';snapshot.mkdir()
    for name in SOURCES:shutil.copyfile(ROOT/name,snapshot/name)
    record={'status':'STARTING_ONE_SHOT_INERT_STAGING','preparation':plan,
            'stage_command_may_have_been_sent':False,'reset_requested':False,'installer_execution_requested':False}
    save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
    code=asyncio.run(execute(run,files,record));print(record['status'],flush=True);return code


if __name__=='__main__':raise SystemExit(main())
