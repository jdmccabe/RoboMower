"""Check the existing fixed firmware pair and mower; never stage, reset or install."""
import argparse
import asyncio
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import READ,Session,frame
from capture_map_locations import IDENTITY,MODEL,VERSION,require
from capture_native_telemetry import TelemetrySession
import prepare_verified_workers as package
import wireless_verifier_host as verifier
from ram_flash_host import keep_awake

ROOT=Path(__file__).resolve().parent
SCHEMA_SHA256='267f7981f2ee9eb56e514210b4cd5a914cdd69cbc87dd6d8fdc4e8ac64aa4ed4'


def now():return datetime.now(timezone.utc).isoformat()


def definitions():
    raw=(ROOT/'firmware_preflight_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The fixed firmware preflight schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION and document['block_bytes']==0x4000 and document['image_bytes']==0x200000,
            'Unsupported preflight geometry or Main version.')
    for row in document['methods']:
        require(not row['inputs'] and row['arguments_hex']=='','Only fixed status getters are permitted.')
        for spec in row['outputs']:spec[4]={int(key):value for key,value in spec[4].items()}
    return document


def audit_metadata():
    declared=definitions()
    if not MODEL.is_file():return
    raw=MODEL.read_bytes();require(sha256(raw).hexdigest()==declared['metadata_sha256'],'The original metadata changed.')
    body=json.loads(raw)['body'];types={row['name']:row for row in body['types']}
    methods={row['family']+'.'+row['command']:row for row in body['methods']}
    for row in declared['methods']:
        method=methods[row['name']];protocol={item['key']:item['value'] for item in method['protocol']}
        require('IAUTHENTICAITON_LEVEL_NONE' in method['loginLevels'] and not method.get('inParams'),'A status getter is not public.')
        require(row['operation']==[int(protocol['msgType']),int(protocol['subCmd'])],'A status operation differs.')
        outputs=[];labels={}
        for field in method['outParams']:
            kind=field['type'];units='';enums={};seen=set()
            while kind in types:
                require(kind not in seen,'Recursive native type.');seen.add(kind);definition=types[kind]
                units=units or definition.get('postfix','')
                if definition.get('enums'):
                    enums={int(item['value'],0):item['key'] for item in definition['enums']}
                    labels[field['name']]={str(int(item['value'],0)):item.get('description') or item['key'] for item in definition['enums']}
                kind=definition['type']
            outputs.append([field['name'],kind,{'bool':1,'uint8':1,'uint16':2,'uint32':4}[kind],units,enums])
        require(row['outputs']==outputs and row['enum_labels']==labels,'A status type or enum differs.')
    method=methods['SystemPower.KeepAlive'];protocol={item['key']:item['value'] for item in method['protocol']}
    require('IAUTHENTICAITON_LEVEL_NONE' in method['loginLevels'] and not method.get('inParams') and not method.get('outParams')
            and [int(protocol['msgType']),int(protocol['subCmd'])]==[4674,2],'Temporary keep-alive metadata differs.')


def local_packages():
    """Use the existing signed-bundle verifier; read no private signing/login key."""
    declared=definitions()
    for name,field in (('prepare_verified_workers.py','package_reader_sha256'),('wireless_verifier_host.py','fingerprint_reader_sha256')):
        require(sha256((ROOT/name).read_bytes()).hexdigest()==declared[field],'An accepted reader source changed.')
    proof=declared['qualification'];path=ROOT.parent/proof['path']
    require(sha256(path.read_bytes()).hexdigest()==proof['sha256'],'The historical fixed-pair qualification changed.')
    require(package.PUBLIC_SHA==declared['owner_public_key_sha256'],'Owner public signing identity differs.')
    summary={}
    for mode in ('diagnostic','restore'):
        spec=package.bundle(mode,signed=True)
        summary[mode]={'name':spec['name'],'before_sha256':spec['before_sha'],'after_sha256':spec['after_sha'],
            'changed_sectors':[6,23],'files':{name:{'bytes':len(data),'sha256':sha256(data).hexdigest()} for name,data in spec['files'].items()}}
    require(summary==declared['packages'],'The local signed package pair differs from the qualified pair.')
    return summary


def eligible(queries):
    declared=definitions()['methods']
    if len(queries)!=len(declared):return False
    for row,spec in zip(queries,declared):
        gate=spec['gate'];data=(row.get('values') or {}).get(gate['field'],{});value=data.get('value')
        kind=spec['outputs'][0][1]
        if row.get('name')!=spec['name'] or type(row.get('result')) is not int or row['result']!=0:return False
        if type(value) is not (bool if kind=='bool' else int):return False
        if 'equals' in gate and value!=gate['equals']:return False
        if 'minimum' in gate and not gate['minimum']<=value<=gate['maximum']:return False
    return True


def image_match(blocks):
    for name,image in definitions()['images'].items():
        if len(blocks)==128 and all(row.get('offset')==expected['offset'] and row.get('sha256')==expected['sha256']
                for row,expected in zip(blocks,image['blocks'])):return name
    return None


class PreflightSession(TelemetrySession):
    def __init__(self,client):
        Session.__init__(self,client)
        self.allowed={(tuple(row['operation']),b'') for row in definitions()['methods']}
        self.allowed.update((op,b'') for op in IDENTITY+((4674,2),))
        self.allowed.update(((5826,1),b'\1\1\0cxu-fw-sha256-'+f'{offset:06x}'.encode()+b'\0')
            for offset in range(0,0x200000,0x4000))


async def status_snapshot(session):
    result={'captured_at':now(),'queries':[]}
    for row in definitions()['methods']:result['queries'].append(await session.getter(row))
    result['finished_at']=now();return result


async def identity_again(session,serial):
    values=[]
    for operation in IDENTITY:
        packet=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*operation,0))
        response=await session.exchange(packet,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*operation))
        require(len(response)==int.from_bytes(response[17:19],'little')+21 and response[16]==0,'Final identity read failed.')
        values.append(response[19:-2])
    require(values[0].rstrip(b'\0')==VERSION.encode() and len(values[1])==4 and int.from_bytes(values[1],'little')==serial,
            'Final expected serial and Main version differ.')
    return {'serial_number':serial,'version':VERSION,'observed_at':now()}


async def capture(record,path,address,serial):
    def persist():path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    device=BLEDevice(address,'Automower',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=PreflightSession(client);record['transport']=session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity) and identity[0]['text']==VERSION
                and len(identity[1]['payload_hex'])==8 and identity[1]['value']==serial,'Expected serial and exact Main version are required.')
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION},identity_observed_at=now())
            record['before']=await status_snapshot(session);persist()
            if eligible(record['before']['queries']):
                for index,offset in enumerate(range(0,0x200000,0x4000)):
                    if index%16==0:
                        at=now();await keep_awake(session)
                        record['keep_alive'].append({'before_block':index,'started_at':at,'observed_at':now(),'result':0})
                    at=now();digest=await verifier.read_fingerprint(session,offset)
                    record['blocks'].append({'offset':offset,'sha256':digest.hex(),'started_at':at,'observed_at':now()})
                    if (index+1)%16==0:persist()
                record['identity_after']=await identity_again(session,serial)
                record['after']=await status_snapshot(session)
            record['status']='FIRMWARE_PREFLIGHT_CAPTURED'
        finally:
            await session.close_link()
            await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--check-model',action='store_true')
    parser.add_argument('--address');parser.add_argument('--serial',type=int)
    args=parser.parse_args();definitions()
    if args.check_model:audit_metadata()
    if not args.execute:
        local_packages();print('OFFLINE_FIXED_FIRMWARE_PAIR_AND_PREFLIGHT_VALIDATED');return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address)
            and type(args.serial) is int and 0<args.serial<=0xffffffff,'Configured Bluetooth address and expected serial required.')
    root=ROOT.parent/'app/private/firmware-preflight/captures';root.mkdir(parents=True,exist_ok=True)
    path=root/datetime.now(timezone.utc).strftime('firmware_preflight-%Y%m%dT%H%M%S%fZ.json')
    record={'status':'PREPARED_FIRMWARE_PREFLIGHT','schema_sha256':SCHEMA_SHA256,'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
        'captured_at':now(),'identity_verified':False,'local_packages_verified':False,'blocks':[],'keep_alive':[],'before':None,'after':None,'identity_after':None}
    try:
        record['packages']=local_packages();record['local_packages_verified']=True
        asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial),timeout=100));code=0
    except Exception as error:
        record.update(status='FIRMWARE_PREFLIGHT_STOPPED',error=type(error).__name__+': '+str(error));code=1
    record['finished_at']=now();path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}));return code


if __name__=='__main__':raise SystemExit(main())
