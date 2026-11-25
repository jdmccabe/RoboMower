"""Check public owner-login readiness or perform one ordinary PIN login and logout."""
import argparse
import asyncio
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from owner_operator_session import OwnerOperatorSession,definitions,parse_pin,READ,ROOT,VERSION,SCHEMA_SHA256,require


def now():return datetime.now(timezone.utc).isoformat()


async def capture(record,path,address,serial,pin):
    device=BLEDevice(address,'Automower',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=OwnerOperatorSession(client);record['transport']=session.report
        methods={row['key']:row for row in definitions()['methods']}
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            record['phase']='identity'
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity) and identity[0]['text']==VERSION
                and len(identity[1]['payload_hex'])==8 and identity[1]['value']==serial,'The expected mower and exact Main version are required.')
            session.identity_verified=True
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION},phase='public_preflight')
            level=await session.getter(methods['level']);counts=await session.getter(methods['attempts'])
            record.update(level_before=level,attempts_before=counts)
            require(level['result']==counts['result']==0,'The public owner-login readiness read failed.')
            session.counter_observed_at=time.monotonic()
            initial=level['values']['loginLevel']['value'];remaining=counts['values']['operatorPin']['value']
            record.update(ready_for_one_owner_pin=initial==0 and type(remaining) is int and remaining>0)
            path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            if pin is None:
                record['status']='PUBLIC_OWNER_OPERATOR_PREFLIGHT_VERIFIED';return
            record['phase']='owner_login'
            try:
                session.arm(pin,remaining,initial)
                record['login_result']=await session.enter_pin();pin=None
                require(record['login_result']==0,'The mower refused the ordinary owner login; no retry.')
                record['level_authenticated']=await session.getter(methods['level'])
                require(record['level_authenticated']['result']==0 and record['level_authenticated']['values']['loginLevel']['value']==1,
                    'The mower did not report ordinary Operator access.')
                record['attempts_authenticated']=await session.getter(methods['attempts'])
            finally:
                if session.login_attempted:
                    record['phase']='logout'
                    try:
                        record['logout']=await session.getter(methods['logout'])
                        record['level_after_logout']=await session.getter(methods['level'])
                    except Exception as error:record['logout_error_type']=type(error).__name__
            require(record.get('logout',{}).get('result')==0 and record.get('level_after_logout',{}).get('result')==0
                and record['level_after_logout']['values']['loginLevel']['value']==0,'The ordinary owner logout was not verified.')
            record.update(status='OWNER_OPERATOR_LOGIN_LOGOUT_VERIFIED',phase='finished')
        finally:
            pin=None;record['pin_submitted_once']=session.login_attempted
            record['logout_sent_once']=session.logout_sent
            await session.close_link();await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--preflight-only',action='store_true')
    parser.add_argument('--address');parser.add_argument('--serial',type=int)
    args=parser.parse_args();definitions()
    if not args.execute:print('OFFLINE_OWNER_OPERATOR_CONTRACT_VERIFIED');return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address)
        and type(args.serial) is int and 0<args.serial<=0xffffffff,'A configured address and expected serial are required.')
    pin=None if args.preflight_only else parse_pin(sys.stdin.readline(32).rstrip('\r\n'))
    root=ROOT.parent/'app/private/owner-operator/captures';root.mkdir(parents=True,exist_ok=True)
    path=root/datetime.now(timezone.utc).strftime('owner-%Y%m%dT%H%M%S%fZ.json')
    record={'status':'PREPARED_OWNER_OPERATOR_CHECK','phase':'connecting','schema_sha256':SCHEMA_SHA256,
        'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),'session_sha256':sha256((ROOT/'owner_operator_session.py').read_bytes()).hexdigest(),
        'captured_at':now(),'identity_verified':False,'pin_submitted_once':False,'preflight_only':args.preflight_only}
    with path.open('x',encoding='utf-8') as stream:json.dump(record,stream,indent=2)
    try:asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial,pin),timeout=55))
    except Exception as error:
        # Exceptions from a transport can contain transmitted data. Save only
        # their type and the fixed phase, never their text or repr.
        record.update(status='OWNER_OPERATOR_CHECK_STOPPED',error_type=type(error).__name__)
    finally:pin=None
    record['finished_at']=now();path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}))
    return 0 if record['status'] in ('PUBLIC_OWNER_OPERATOR_PREFLIGHT_VERIFIED','OWNER_OPERATOR_LOGIN_LOGOUT_VERIFIED') else 2


if __name__=='__main__':raise SystemExit(main())
