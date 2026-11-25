"""Fixed public location getters; no PIN, authentication, motion or setting writes."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import hashlib
from pathlib import Path
import re
import struct

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import Session, READ, frame

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / 'private/main-p21na-112-3-model.json'
VERSION = '40.16_Main-App-P21NA_112.3'
OPS = ((5242,8),(5242,9),(5242,0),(5242,11),(5242,16),
       (4692,19),(4692,20),(4692,23),(5650,5),(5650,6),(5264,0))
IDENTITY = ((96,0),(4698,10))
QUALITY_OPS=((4950,1),(4950,3),(4950,8),(4950,10),(4950,16),(6170,1),(6170,2),(5336,3),(5336,9),
             (6778,4),(6778,6),(6778,7),(6778,11),(6778,19),(5650,4),(5650,15),(5650,17))


def require(condition, message):
    if not condition: raise RuntimeError(message)


def definitions(quality=False):
    document=json.loads((ROOT/'map_location_schema.json').read_text(encoding='utf-8'))
    require(document['version']==VERSION,'Schema version mismatch')
    result={tuple(row['operation']):(row['name'],row['outputs']) for row in document['quality_methods' if quality else 'methods']}
    for _,specs in result.values():
        for spec in specs:
            spec[4]={int(k):v for k,v in spec[4].items()}
    require(set(result)==set(QUALITY_OPS if quality else OPS),'Only the fixed getter schema is supported')
    return result


def check_original_metadata(include_quality=False):
    """Optional audit against the private exact-version input; not needed to run."""
    require(MODEL.is_file(),'The private exact-version model is unavailable')
    raw=MODEL.read_bytes()
    declared=json.loads((ROOT/'map_location_schema.json').read_text(encoding='utf-8'))
    require(hashlib.sha256(raw).hexdigest()==declared['metadata_sha256'],'Private model hash changed')
    body = json.loads(raw)['body']
    types = {t['name']:t for t in body['types']}
    methods = {}
    wanted=OPS+QUALITY_OPS if include_quality else OPS
    for method in body['methods']:
        protocol = {p['key']:p['value'] for p in method.get('protocol',[])}
        op = (int(protocol.get('msgType',-1)),int(protocol.get('subCmd',-1)))
        if op not in wanted: continue
        require(not method.get('inParams') and 'IAUTHENTICAITON_LEVEL_NONE' in method.get('loginLevels',[]), 'Only public zero-input getters allowed')
        specs = []
        for param in method['outParams']:
            name, seen, units, enums = param['type'], set(), '', {}
            while name in types:
                require(name not in seen,'Recursive metadata type')
                seen.add(name); t = types[name]
                units = units or t.get('postfix','')
                if t.get('enums'): enums={int(e['value'],0):e['key'] for e in t['enums']}
                name = t['type']
            require(name in ('bool','uint8','uint16','uint32','sint32'), 'Unsupported public location scalar')
            specs.append((param['name'],name,{'bool':1,'uint8':1,'uint16':2,'uint32':4,'sint32':4}[name],units,enums))
        methods[op] = (method['family']+'.'+method['command'],specs)
    require(len(methods)==len(wanted),'Every declared getter must match the exact model')
    specs=definitions() | (definitions(quality=True) if include_quality else {})
    require(methods=={op:(name,[tuple(s) for s in specs]) for op,(name,specs) in specs.items()},'Public schema differs from inspected metadata')


def decode(specs, data):
    require(len(data)==sum(s[2] for s in specs),'Location payload length differs from metadata')
    result, offset = {}, 0
    for name,kind,width,units,enums in specs:
        value=int.from_bytes(data[offset:offset+width],'little',signed=kind.startswith('sint'))
        require(kind!='bool' or value in (0,1),'Noncanonical boolean')
        result[name]={'value':bool(value) if kind=='bool' else value,'units':units}
        if enums: result[name]['enum']=enums.get(value,'UNKNOWN_NATIVE_VALUE')
        offset+=width
    return result


class LocationSession(Session):
    operations=OPS
    def prepare_request(self, packet):
        if packet[8]==1:
            require(len(packet)>=20 and packet[10]==0,'Only getter request frames allowed')
            op=struct.unpack_from('<HH',packet,12)
            require(op in self.operations+IDENTITY and packet[16:-2]==b'\0\0','Outside public location getter allowlist')
        else:
            payload=packet[10:-2]
            require(payload[:1] in (b'\x14',b'\x08',b'\x02'),'Only link setup/close frames allowed')
        return super().prepare_request(packet)

    async def getter(self, op):
        packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*op,0))
        reply=await self.exchange(packet,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*op))
        require(len(reply)==int.from_bytes(reply[17:19],'little')+21,'Malformed location response')
        return reply[16],reply[19:-2]


class QualityLocationSession(LocationSession):
    operations=OPS+QUALITY_OPS


async def capture(record, path, address, serial, quality=False):
    device=BLEDevice(address,'AM440 iQ',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=(QualityLocationSession if quality else LocationSession)(client)
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(i['result']==0 for i in identity) and identity[0]['text']==VERSION and identity[1]['value']==serial,'Expected mower serial and exact Main version required')
            record['identity_verified']=True
            record['identity']={'serial_number':serial,'version':VERSION}
            for op,(name,specs) in definitions().items():
                code,data=await session.getter(op)
                record['queries'].append({'name':name,'operation':list(op),'result':code,
                    'observed_at':datetime.now(timezone.utc).isoformat(),'values':decode(specs,data) if code==0 else None})
                path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            if quality:
                record['quality_queries']=[]
                for op,(name,specs) in definitions(quality=True).items():
                    code,data=await session.getter(op)
                    record['quality_queries'].append({'name':name,'operation':list(op),'result':code,
                        'observed_at':datetime.now(timezone.utc).isoformat(),'values':decode(specs,data) if code==0 else None})
                    path.write_text(json.dumps(record,indent=2),encoding='utf-8')
            record['status']='PUBLIC_LOCATIONS_CAPTURED'
        finally:
            await session.close_link()
            await client.stop_notify(READ)
            record['transport']=session.report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--address',help='Owner mower public Bluetooth address')
    parser.add_argument('--serial',type=int,help='Expected owner mower serial number')
    parser.add_argument('--check-model',action='store_true',help='Audit schema against the private original model when available')
    parser.add_argument('--quality',action='store_true',help='Also read fixed public GNSS and correction-link quality getters')
    args=parser.parse_args()
    methods=definitions()
    if args.check_model: check_original_metadata(include_quality=args.quality)
    if not args.execute:
        print('OFFLINE_PUBLIC_LOCATION_GETTERS_VALIDATED_'+str(len(methods)))
        if args.quality: print('OFFLINE_PUBLIC_QUALITY_GETTERS_VALIDATED_'+str(len(definitions(quality=True))))
        return 0
    if not args.address or not args.serial: parser.error('Execution needs --address and --serial')
    require(re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address) is not None,'Invalid Bluetooth address')
    require(0<args.serial<=0xffffffff,'Invalid expected mower serial')
    root=ROOT.parent/'app/private/locations';root.mkdir(parents=True,exist_ok=True)
    path=root/(datetime.now(timezone.utc).strftime('locations-%Y%m%dT%H%M%S%fZ')+'.json')
    record={'status':'PREPARED','captured_at':datetime.now(timezone.utc).isoformat(),'queries':[],
            'scope':'Fixed public getters only; no login, PIN, motion, state clear, origin setter, configuration or firmware requests.'}
    try:
        asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial,quality=args.quality),timeout=50));code=0
    except Exception as error:
        record.update(status='PUBLIC_LOCATION_CAPTURE_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
    record['finished_at']=datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path),'queries':len(record['queries']),'error':record.get('error')}))
    return code


if __name__=='__main__': raise SystemExit(main())
