"""Read fixed public mowing and accessory settings; no login or settings changes."""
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
SCHEMA_SHA256='b405bceaa00fef64bff26ff2db6d40fc9d5228eb4be62ca4c35de8c51424504b'
OPS={(4722,5),(4460,8),(4710,5),(4692,6),(4692,4)}


def now():return datetime.now(timezone.utc).isoformat()


def definitions():
    raw=(ROOT/'native_settings_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public native_settings schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION and {tuple(row['operation']) for row in document['methods']}==OPS,
            'Unsupported public native_settings schema.')
    require(all(not row['inputs'] and row['arguments_hex']=='' for row in document['methods']),
            'Only fixed no-argument native_settings getters are allowed.')
    for row in document['methods']:
        for spec in row['outputs']:
            spec[4]={int(key):value for key,value in spec[4].items()}
    return document


class SettingsSession(TelemetrySession):
    def __init__(self,client):
        Session.__init__(self,client)
        self.allowed={(operation,b'') for operation in OPS|set(IDENTITY)}


async def capture(record,path,address,serial):
    device=BLEDevice(address,'Automower',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=SettingsSession(client)
        record['transport']=session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity)
                    and identity[0]['text']==VERSION and len(identity[1]['payload_hex'])==8 and identity[1]['value']==serial,
                    'The expected mower serial and exact Main version are required.')
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION})
            for row in definitions()['methods']:
                record['queries'].append(await session.getter(row))
                path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            record['status']='PUBLIC_NATIVE_SETTINGS_CAPTURED'
        finally:
            await session.close_link()
            await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--address')
    parser.add_argument('--serial',type=int)
    args=parser.parse_args()
    declared=definitions()
    if not args.execute:
        print('OFFLINE_PUBLIC_NATIVE_SETTINGS_SCHEMA_VALIDATED_'+str(len(declared['methods'])))
        return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address)
            and type(args.serial) is int and 0<args.serial<=0xffffffff,'A configured address and expected serial are required.')
    root=ROOT.parent/'app/private/native-settings/captures'
    root.mkdir(parents=True,exist_ok=True)
    path=root/datetime.now(timezone.utc).strftime('native_settings-%Y%m%dT%H%M%S%fZ.json')
    record={'status':'PREPARED_PUBLIC_NATIVE_SETTINGS','schema_sha256':SCHEMA_SHA256,'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
            'captured_at':now(),'identity_verified':False,'queries':[]}
    try:
        asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial),timeout=45))
        code=0
    except Exception as error:
        record.update(status='PUBLIC_NATIVE_SETTINGS_STOPPED',error=type(error).__name__+': '+str(error))
        code=1
    record['finished_at']=now()
    path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}))
    return code


if __name__=='__main__':raise SystemExit(main())
