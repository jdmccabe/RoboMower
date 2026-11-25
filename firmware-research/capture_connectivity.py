"""One fixed public connection-status capture. No auth, scans or network edits."""
import argparse
import asyncio
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import READ,Session
from capture_map_locations import IDENTITY,VERSION,require
from capture_native_telemetry import TelemetrySession

ROOT=Path(__file__).resolve().parent
SCHEMA_SHA256='5d166f1f9484184a79e05fefe9eb0f054a9ac8a9e6db103a31d14d44e7a4daf7'
OPS={(5916,n) for n in (0,2,7,8,17,20,52)}|{(4738,n) for n in (9,10,16)}


def definitions():
    raw=(ROOT/'connectivity_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public connectivity schema changed.')
    doc=json.loads(raw)
    require(doc['version']==VERSION and len(doc['methods'])==10
        and {tuple(row['operation']) for row in doc['methods']}==OPS
        and all(row['inputs']==[] and row['arguments_hex']=='' for row in doc['methods']),
        'Only the ten fixed public no-argument connection getters are admitted.')
    return doc


class ConnectivitySession(TelemetrySession):
    def __init__(self,client):
        Session.__init__(self,client);self.allowed={(op,b'') for op in OPS|set(IDENTITY)}

    async def getter(self,row):
        # JSON object keys are strings; the sealed wire decoder uses numeric
        # enum lookup. Normalize this reader's copy without changing that helper.
        wire={**row,'outputs':[[name,kind,width,units,{int(code):label for code,label in enums.items()}]
            for name,kind,width,units,enums in row['outputs']]}
        return await super().getter(wire)


async def capture(record,path,address,serial):
    async with BleakClient(BLEDevice(address,'Automower',None),timeout=12,pair=False,
            winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=ConnectivitySession(client);record['transport']=session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity)
                and identity[0]['text']==VERSION and len(identity[1]['payload_hex'])==8 and identity[1]['value']==serial,
                'The exact Main version and expected mower serial are required.')
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION})
            for row in definitions()['methods']:
                record['queries'].append(await session.getter(row))
                path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            record['status']='PUBLIC_CONNECTIVITY_CAPTURED'
        finally:
            await session.close_link();await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--address');parser.add_argument('--serial',type=int)
    args=parser.parse_args();definitions()
    if not args.execute:print('OFFLINE_PUBLIC_CONNECTIVITY_SCHEMA_VALIDATED_10');return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address)
        and type(args.serial) is int and 0<args.serial<=0xffffffff,'Configured address and expected serial required.')
    root=ROOT.parent/'app/private/connectivity/captures';root.mkdir(parents=True,exist_ok=True)
    stamp=lambda:datetime.now(timezone.utc).isoformat()
    path=root/datetime.now(timezone.utc).strftime('connectivity-%Y%m%dT%H%M%S%fZ.json')
    record={'status':'PREPARED_PUBLIC_CONNECTIVITY','captured_at':stamp(),'identity_verified':False,'queries':[],
        'schema_sha256':SCHEMA_SHA256,'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest()}
    try:asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial),timeout=45));code=0
    except Exception as error:record.update(status='PUBLIC_CONNECTIVITY_STOPPED',error=type(error).__name__+': '+str(error));code=1
    record['finished_at']=stamp();path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}));return code


if __name__=='__main__':raise SystemExit(main())
