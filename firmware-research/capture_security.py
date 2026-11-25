"""Fixed public security/name/clock reads; no PIN, login, setters or security code."""
import argparse
import asyncio
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import time

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import READ,Session,frame
from capture_map_locations import IDENTITY,MODEL,VERSION,decode,require
from capture_native_telemetry import TelemetrySession

ROOT=Path(__file__).resolve().parent
SCHEMA_SHA256='040f3d0949cfcb3dc5c6eda880a4955ebe8bca73393849d9db2190dd514dc0db'
OPS={(4736,22),(4736,21),(4734,13),(4734,10),(4734,100),(4734,9),(4690,2),(4698,3),(4664,2)}


def now():return datetime.now(timezone.utc).isoformat()


def definitions():
    raw=(ROOT/'security_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public security schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION and {tuple(row['operation']) for row in document['methods']}==OPS,
            'Unsupported public security schema.')
    require(all(not row['inputs'] and row['arguments_hex']=='' for row in document['methods']),
            'Only fixed no-argument security getters are allowed.')
    for row in document['methods']:
        for spec in row['outputs']:spec[4]={int(key):value for key,value in spec[4].items()}
    return document


def audit_metadata():
    """Audit exact private inputs when available; they are not distributed."""
    if not MODEL.is_file():return
    declared=definitions();raw=MODEL.read_bytes()
    require(sha256(raw).hexdigest()==declared['metadata_sha256'],'The private metadata changed.')
    body=json.loads(raw)['body'];types={row['name']:row for row in body['types']}
    methods={row['family']+'.'+row['command']:row for row in body['methods']}
    for row in declared['methods']:
        original=methods[row['name']];protocol={item['key']:item['value'] for item in original['protocol']}
        require('IAUTHENTICAITON_LEVEL_NONE' in original['loginLevels'] and not original.get('inParams'),
                'A security getter is not public or has inputs.')
        require(row['operation']==[int(protocol['msgType']),int(protocol['subCmd'])],'Security operation differs.')
        outputs=[];labels={};ranges={}
        for field in original['outParams']:
            kind=field['type'];units='';enums={};seen=set()
            while kind in types:
                require(kind not in seen,'Recursive metadata type.');seen.add(kind);definition=types[kind]
                units=units or definition.get('postfix','')
                if definition.get('enums'):
                    enums={int(item['value'],0):item['key'] for item in definition['enums']}
                    labels[field['name']]={str(int(item['value'],0)):item.get('description') or item['key'] for item in definition['enums']}
                if definition.get('range'):ranges[field['name']]=definition['range']
                kind=definition['type']
            if kind=='tUnixTime':kind='uint32';units='s'
            if kind=='tUCS2':kind='utf16le';width=2*int(field['length'])
            else:width={'bool':1,'uint8':1,'uint16':2,'sint16':2,'uint32':4,'sint32':4}[kind]
            outputs.append([field['name'],kind,width,units,enums])
        require(row['outputs']==outputs and row['enum_labels']==labels and row['valid_ranges']==ranges,
                'Security field types, ranges or enums differ from exact metadata.')
    coordinate=types['tIGeoFence_MicroDegree']
    require('0.1 micro degrees' in coordinate['description'] and declared['geofence_coordinate_scale']==10000000,
            'GeoFence coordinate scale differs.')
    for name,digest in declared['codec_source_sha256'].items():
        path=ROOT/'private/tif-decompiled'/name
        if path.is_file():require(sha256(path.read_bytes()).hexdigest()==digest,'A builtin codec source changed.')


def decode_values(row,payload):
    if row['name']!='System.GetUserMowerName':return decode(row['outputs'],payload)
    require(len(payload)==42,'The mower name must contain exactly 21 UTF-16 code units.')
    end=next((index for index in range(0,42,2) if payload[index:index+2]==b'\0\0'),42)
    try:value=payload[:end].decode('utf-16-le',errors='strict')
    except UnicodeDecodeError:raise RuntimeError('Invalid UTF-16 mower name.') from None
    return {'name':{'value':value,'units':''}}


class SecuritySession(TelemetrySession):
    def __init__(self,client):
        Session.__init__(self,client)
        self.allowed={(operation,b'') for operation in OPS|set(IDENTITY)}

    async def getter(self,row):
        op=row['operation'];packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*op,0))
        started=now();mono=time.monotonic_ns()
        reply=await self.exchange(packet,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*op))
        finished=now();duration=(time.monotonic_ns()-mono)/1e6
        require(len(reply)==int.from_bytes(reply[17:19],'little')+21,'Malformed security reply.')
        code=reply[16];values=decode_values(row,reply[19:-2]) if code==0 else None
        return {'key':row['key'],'name':row['name'],'operation':op,'arguments_hex':'',
                'started_at':started,'observed_at':finished,'elapsed_ms':round(duration,3),'result':code,'values':values}


async def capture(record,path,address,serial):
    device=BLEDevice(address,'Automower',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=SecuritySession(client);record['transport']=session.report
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
            record['status']='PUBLIC_SECURITY_CAPTURED'
        finally:
            await session.close_link()
            await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--check-model',action='store_true')
    parser.add_argument('--address');parser.add_argument('--serial',type=int)
    args=parser.parse_args();declared=definitions()
    if args.check_model:audit_metadata()
    if not args.execute:
        print('OFFLINE_PUBLIC_SECURITY_SCHEMA_VALIDATED_'+str(len(declared['methods'])));return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address)
            and type(args.serial) is int and 0<args.serial<=0xffffffff,'A configured address and expected serial are required.')
    root=ROOT.parent/'app/private/security/captures';root.mkdir(parents=True,exist_ok=True)
    path=root/datetime.now(timezone.utc).strftime('security-%Y%m%dT%H%M%S%fZ.json')
    record={'status':'PREPARED_PUBLIC_SECURITY','schema_sha256':SCHEMA_SHA256,'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
            'captured_at':now(),'identity_verified':False,'queries':[]}
    try:
        asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial),timeout=45));code=0
    except Exception as error:
        record.update(status='PUBLIC_SECURITY_STOPPED',error=type(error).__name__+': '+str(error));code=1
    record['finished_at']=now();path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}));return code


if __name__=='__main__':raise SystemExit(main())
