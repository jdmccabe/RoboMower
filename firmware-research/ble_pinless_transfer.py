"""Bounded Bluetooth file-transfer test with no operator PIN or installer.

Uses the accepted 192 KiB inert-file roundtrip through a serialized async bridge.
No firmware stage, restart, settings, endpoint or motion command is exposed.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import secrets
import struct
import time
from bleak import BleakClient, BleakScanner
from ble_status import READ, frame
from ble_tls_trust_test import TrustSession, ADDRESS
import wifi_file_probe as file_probe
import startup_no_pico as startup
import wireless_verifier_host as verifier

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'private/pin-policy-20261030'
OPS={(4826,n) for n in (0,1,2,3,4,5,7,11,12,13,26)}|{(4956,0)}
BASE_SHA='0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'


def require(condition,message):
    if not condition:raise RuntimeError(message)


def admit_file_state(state,error,preference,login):
    # Native MowerApp.State is uint8; Messages.MessageCode is uint32.
    # Compare exact declared widths before values, including zero-valued fields.
    require(len(state)==1 and state==b'\2' and len(error)==4 and error==bytes(4),
            'Awake stopped error-free mower required')
    require(len(preference)==len(login)==1 and preference==login==b'\0',
            'Require PIN off and login zero required')


class TransferSession(TrustSession):
    async def rpc(self,major,minor,data):
        require((major,minor) in OPS,'Outside inert file transfer operations')
        packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,len(data))+data)
        response=await self.exchange(packet,lambda p:len(p)>=21 and
            p[10:16]==b'\1\xaf'+struct.pack('<HH',major,minor))
        require(len(response)==int.from_bytes(response[17:19],'little')+21,'File reply length differs')
        return response[16],response[19:-2]


async def file_job(session,job,report,*,keep_awake=startup.keep_awake):
    loop=asyncio.get_running_loop();deadline=time.monotonic()+240;calls=0
    async def serialized(major,minor,data):
        nonlocal calls
        # Only the worker thread calls this function, one request at a time.
        # Keep-alive shares that serialization; no reply-consuming background task.
        require((major,minor) in OPS,'Outside inert file operations')
        if time.monotonic()>deadline:
            require(major==4826 and minor in (3,7,11,12,13) and time.monotonic()<deadline+20,
                    'Transfer deadline reached; cleanup only')
        if calls%16==0:await keep_awake(session)
        result=await session.rpc(major,minor,data);calls+=1
        if calls%64==0:print('INERT_FILE_REQUESTS='+str(calls),flush=True)
        return result
    def rpc(major,minor,data):
        return asyncio.run_coroutine_threadsafe(serialized(major,minor,data),loop).result(timeout=20)
    await asyncio.to_thread(job,rpc)
    report['requests']=calls


async def roundtrip(session,name,report,*,keep_awake=startup.keep_awake):
    require(file_probe.NAME.fullmatch(name) is not None,'Unique inert filename required')
    await file_job(session,lambda rpc:file_probe.round_trip(rpc,name,report),report,keep_awake=keep_awake)


async def getter(session,major,minor):
    packet=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,0))
    response=await session.exchange(packet,lambda p:len(p)>=21 and
        p[10:16]==b'\1\xaf'+struct.pack('<HH',major,minor))
    require(len(response)==int.from_bytes(response[17:19],'little')+21 and response[16]==0,
            'Required public getter rejected')
    return response[19:-2]


async def execute(run,record):
    def persist():(run/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    image=(verifier.ARTIFACTS/'candidate-full.bin').read_bytes()
    require(len(image)==0x200000 and hashlib.sha256(image).hexdigest()==BASE_SHA,'Exact accepted image required')
    device=await BleakScanner.find_device_by_address(ADDRESS,timeout=8)
    require(device is not None,'Mower unavailable; no retry')
    record['progress']='RADIO_FOUND_BLE_CONNECT_PENDING';persist()
    async with BleakClient(device,timeout=12,pair=False,
            winrt={'use_cached_services':False,'address_type':'public'}) as client:
        record['progress']='BLE_CONNECTED_NOTIFICATIONS_PENDING';persist()
        session=TransferSession(client);await client.start_notify(READ,session.receive)
        try:
            record['progress']='NOTIFICATIONS_READY_LINK_STATUS_PENDING';persist()
            await asyncio.sleep(5);await session.read_status('Main',40,queries=startup.QUERIES)
            startup.admit(session.report['queries']);record['live_queries']=session.report['queries'];persist()
            record['progress']='FILE_ADMISSION_STATUS_PENDING';persist()
            readings=[await getter(session,*op) for op in ((4586,2),(4586,6),(4736,1),(4664,0))]
            record['file_admission_raw']=[x.hex() for x in readings];persist()
            admit_file_state(*readings)
            record['initial_login_level']=0;record['blocks']=[];record['progress']='FULL_IMAGE_FINGERPRINTS'
            for index,offset in enumerate(range(0,0x200000,0x4000)):
                if index%16==0:await startup.keep_awake(session)
                digest=await verifier.read_fingerprint(session,offset)
                require(digest==hashlib.sha256(image[offset:offset+0x4000]).digest(),'Installed image differs')
                record['blocks'].append(dict(offset=offset,sha256=digest.hex()))
                if len(record['blocks'])%32==0:persist();print('VERIFIED_FLASH_BLOCKS='+str(len(record['blocks'])),flush=True)
            verifier.check_blocks(record['blocks'],image)
            record['status']='IMAGE_VERIFIED_INERT_BLE_FILE_TEST_PENDING';record['progress']='INERT_FILE_ROUNDTRIP';record['transfer']={};persist()
            await roundtrip(session,record['filename'],record['transfer']);persist()
            require(record['transfer'].get('content_verified') is True and record['transfer'].get('cleanup_verified') is True,
                    'Complete inert file readback and removal required')
            require(await getter(session,4664,0)==b'\0','No-login file test ended at another login level')
            record.update(final_login_level=0,status='PINLESS_BLE_INERT_FILE_ROUNDTRIP_VERIFIED_NO_INSTALLER')
        finally:
            await startup.close(client,session,record)
            record['connection']={k:v for k,v in session.report.items()
                                  if k in ('connect_response','handshake_response','close_link_response','close_link_error')}
            persist()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if not args.execute:
        print('OFFLINE_INERT_FILE_TEST_ONLY_NO_PIN_STAGE_RESET_SETTINGS_OR_MOTION');return
    run=PRIVATE/('pinless-ble-file-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    record=dict(status='PINLESS_BLE_INERT_FILE_PENDING',filename='cxw-'+secrets.token_hex(8)+'.tmp',
                source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),baseline_sha256=BASE_SHA,
                scope='128 read-only image blocks and192KiB new inert file write/read/remove at login level0; no PIN/authentication, stage/restart/firmware/endpoint/settings/motion.')
    print('RUN_DIRECTORY='+str(run),flush=True)
    try:asyncio.run(execute(run,record));code=0
    except Exception as error:
        record.update(status='PINLESS_BLE_FILE_TEST_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
    (run/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    print(record['status'],flush=True);raise SystemExit(code)


if __name__=='__main__':main()
