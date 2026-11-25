"""One exact-version public start-state capture using the existing Bluetooth link."""
import argparse
import asyncio
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from bleak import BleakClient
from bleak.backends.device import BLEDevice

from ble_status import READ
from capture_map_locations import LocationSession, VERSION, decode, require

ROOT=Path(__file__).resolve().parent
SCHEMA_SHA256='169ce00d92ee8838ee1a5370460102c41723808f2046846e245e711f7d8625f4'
OPS=((4586,1),(4586,2),(4586,3),(4586,6),(4586,8),(4586,14),(4586,19),
     (5000,25),(4658,0),(5100,4),(5100,5),(4464,5),(4464,9),
     (4466,10),(4466,12),(4466,13),(4466,14),(4466,15),(4466,16),
     (4664,8),(4664,12),(4736,1),(4674,1),(4106,20),(5114,0),(5114,10))


@lru_cache(maxsize=1)
def definitions():
    raw=(ROOT/'start_requirements_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public start schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION,'Unsupported start schema version.')
    methods={tuple(row['operation']):(row['name'],row['outputs']) for row in document['methods']}
    require(set(methods)==set(OPS),'Unexpected public start getter.')
    for name,outputs in methods.values():
        for output in outputs:
            output[4]={int(code):label for code,label in output[4].items()}
    return methods


class StartSession(LocationSession):
    operations=OPS


async def capture(record,path,address,serial):
    device=BLEDevice(address,'Automower',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=StartSession(client)
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity)
                    and identity[0]['text']==VERSION and identity[1]['value']==serial,
                    'The expected mower serial and Main version are required.')
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION})
            for operation,(name,outputs) in definitions().items():
                code,data=await session.getter(operation)
                record['queries'].append({'name':name,'operation':list(operation),'result':code,
                    'values':decode(outputs,data) if code==0 else None,
                    'observed_at':datetime.now(timezone.utc).isoformat()})
                path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            record['status']='PUBLIC_START_REQUIREMENTS_CAPTURED'
        finally:
            await session.close_link()
            await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--address')
    parser.add_argument('--serial',type=int)
    args=parser.parse_args()
    methods=definitions()
    if not args.execute:
        print('OFFLINE_PUBLIC_START_REQUIREMENTS_VALIDATED_'+str(len(methods)))
        return 0
    if not args.address or not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address):
        parser.error('A public Bluetooth address is required.')
    if type(args.serial) is not int or not 0<args.serial<=0xffffffff:
        parser.error('The expected mower serial is required.')
    root=ROOT.parent/'app/private/start-requirements/captures'
    root.mkdir(parents=True,exist_ok=True)
    path=root/datetime.now(timezone.utc).strftime('start-%Y%m%dT%H%M%S%fZ.json')
    record={'status':'PREPARED_PUBLIC_START_REQUIREMENTS','schema_sha256':SCHEMA_SHA256,
            'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
            'captured_at':datetime.now(timezone.utc).isoformat(),'queries':[]}
    try:
        asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial),timeout=50))
        code=0
    except Exception as error:
        record.update(status='PUBLIC_START_REQUIREMENTS_STOPPED',error=type(error).__name__+': '+str(error))
        code=1
    record['finished_at']=datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}))
    return code


if __name__=='__main__':
    raise SystemExit(main())
