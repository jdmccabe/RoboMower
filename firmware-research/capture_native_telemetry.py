"""Bounded native sensor reads; fixed public getters, no authentication or controls."""
import argparse
import asyncio
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import time
from uuid import uuid4
from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import Session,READ,frame
from capture_map_locations import VERSION,MODEL,IDENTITY,decode,require

ROOT=Path(__file__).resolve().parent
sys.path.append(str(ROOT.parent/'app'))
from server import wheel_study
SCHEMA_SHA256='ec94f821f22655486646fea398dafb1627bc122f1624316e3c1be5479fc6d175'

def now():return datetime.now(timezone.utc).isoformat()

def definitions():
    raw=(ROOT/'native_telemetry_schema.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest()==SCHEMA_SHA256,'Native telemetry schema changed; review its fixed getters before running.')
    result=json.loads(raw)
    require(result['version']==VERSION,'Unsupported telemetry version')
    for row in result['context']+result['sample']:
        for spec in row['outputs']+row['inputs']:spec[4]={int(k):v for k,v in spec[4].items()}
    return result

def audit_metadata():
    if not MODEL.is_file():return
    declared=definitions();raw=MODEL.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==declared['metadata_sha256'],'The private metadata changed')
    body=json.loads(raw)['body'];types={t['name']:t for t in body['types']}
    methods={m['family']+'.'+m['command']:m for m in body['methods']}
    def specs(params):
        result=[]
        for p in params:
            name=p['type'];seen=set();units='';enums={}
            while name in types:
                require(name not in seen,'Recursive metadata type');seen.add(name);t=types[name]
                units=units or t.get('postfix','')
                if t.get('enums'):enums={int(e['value'],0):e['key'] for e in t['enums']}
                name=t['type']
            result.append([p['name'],name,{'bool':1,'uint8':1,'uint16':2,'sint16':2,'uint32':4,'sint32':4}[name],units,enums])
        return result
    for row in declared['context']+declared['sample']:
        m=methods[row['name']];protocol={p['key']:p['value'] for p in m['protocol']}
        require('IAUTHENTICAITON_LEVEL_NONE' in m['loginLevels'],'A getter is not public')
        require(row['operation']==[int(protocol['msgType']),int(protocol['subCmd'])] and row['outputs']==specs(m['outParams']) and row['inputs']==specs(m.get('inParams',[])),'Telemetry schema differs from exact metadata')
        require(sum(p[2] for p in row['inputs'])==len(bytes.fromhex(row['arguments_hex'])),'Fixed argument length mismatch')

class TelemetrySession(Session):
    def __init__(self,client):
        super().__init__(client)
        schema=definitions()
        self.allowed={(tuple(r['operation']),bytes.fromhex(r['arguments_hex'])) for r in schema['context']+schema['sample']}
        self.allowed.update((op,b'') for op in IDENTITY)

    def prepare_request(self,packet):
        if packet[8]==1:
            require(len(packet)>=20 and packet[10]==0,'Only getter request frames allowed')
            op=struct.unpack_from('<HH',packet,12);args=packet[18:-2]
            require(int.from_bytes(packet[16:18],'little')==len(args) and (op,args) in self.allowed,'Outside fixed native telemetry getter allowlist')
        else:require(packet[10:11] in (b'\x14',b'\x08',b'\x02'),'Only link setup/close allowed')
        return super().prepare_request(packet)

    async def getter(self,row):
        op=row['operation'];args=bytes.fromhex(row['arguments_hex'])
        packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(args))+args)
        started=now();mono=time.monotonic_ns()
        reply=await self.exchange(packet,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*op))
        finished=now();duration=(time.monotonic_ns()-mono)/1e6
        require(len(reply)==int.from_bytes(reply[17:19],'little')+21,'Malformed telemetry reply')
        code=reply[16]
        values=decode(row['outputs'],reply[19:-2]) if code==0 else None
        for name,_,_,_,_ in row['inputs']:
            if values and name in values:require(values[name]['value']==int(row['arguments_hex'],16),'A different motor or sensor index was returned')
        return {'key':row['key'],'name':row['name'],'operation':op,'arguments_hex':row['arguments_hex'],
                'started_at':started,'observed_at':finished,'elapsed_ms':round(duration,3),'result':code,
                'values':values}

async def capture(record,path,address,serial,samples,interval):
    device=BLEDevice(address,'AM440 iQ',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=TelemetrySession(client)
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(q['result']==0 for q in identity) and identity[0]['text']==VERSION and identity[1]['value']==serial,'Expected mower serial and exact Main version required')
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION})
            declared=definitions()
            for row in declared['context']:record['context'].append(await session.getter(row))
            wheels=record['format']==wheel_study.FORMAT
            rows=wheel_study.profile(declared) if wheels else declared['sample']
            deadline=time.monotonic()+wheel_study.SECONDS
            for index in range(wheel_study.MAX_SAMPLES if wheels else samples):
                if wheels and index and time.monotonic()>=deadline:break
                sample={'index':index,'started_at':now(),'queries':[]};start=time.monotonic_ns()
                for row in rows:sample['queries'].append(await session.getter(row))
                sample.update(finished_at=now(),elapsed_ms=round((time.monotonic_ns()-start)/1e6,3))
                record['samples'].append(sample);path.write_text(json.dumps(record,indent=2),encoding='utf-8')
                if wheels:
                    require(all(q['result']==0 for q in sample['queries']),'Wheel study stopped after a failed getter')
                    await asyncio.sleep(max(0,.5-(time.monotonic_ns()-start)/1e9))
                elif index+1<samples:await asyncio.sleep(interval)
            record['status']='NATIVE_TELEMETRY_CAPTURED'
        finally:
            await session.close_link()
            await client.stop_notify(READ)
            record['transport']=session.report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--execute',action='store_true');p.add_argument('--check-model',action='store_true')
    p.add_argument('--address');p.add_argument('--serial',type=int);p.add_argument('--samples',type=int,choices=range(1,11),default=3);p.add_argument('--interval',type=int,choices=range(1,11),default=1)
    p.add_argument('--wheel-study',action='store_true',help='One bounded read-only wheel capture')
    args=p.parse_args();d=definitions()
    if args.wheel_study:d['sample']=wheel_study.profile(d)
    if args.check_model:audit_metadata()
    if not args.execute:print(json.dumps({'status':'OFFLINE_NATIVE_GETTERS_VALIDATED','context':len(d['context']),'per_sample':len(d['sample'])}));return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address) is not None and args.serial is not None and 0<args.serial<=0xffffffff,'Execution needs the configured Bluetooth address and expected serial')
    root=ROOT.parent/'app/private/telemetry';root.mkdir(parents=True,exist_ok=True);path=root/(datetime.now(timezone.utc).strftime('native-%Y%m%dT%H%M%S%fZ')+'.json')
    record={'format':'robomower-native-telemetry-v1','capture_id':str(uuid4()),'captured_at':now(),'status':'PREPARED','identity_verified':False,
            'schema_sha256':SCHEMA_SHA256,'context':[],'samples':[],'scope':'Fixed public sensor getters only; no authentication, motion, setting, clear, file or firmware requests.'}
    if args.wheel_study:record['format']=wheel_study.FORMAT
    try:asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial,args.samples,args.interval),timeout=55));code=0
    except Exception as error:
        record.update(status='NATIVE_TELEMETRY_PARTIAL' if record['samples'] else 'NATIVE_TELEMETRY_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
    record['finished_at']=now();path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path),'samples':len(record['samples']),'error':record.get('error')}))
    return code

if __name__=='__main__':raise SystemExit(main())
