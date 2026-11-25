"""Apply one reviewed public sensitivity value and collect fresh readback."""
import argparse
import asyncio
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys
import time
from uuid import UUID

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import READ,Session,frame
from capture_map_locations import IDENTITY,VERSION,require
from capture_native_telemetry import TelemetrySession
from capture_native_settings import definitions as read_definitions,SCHEMA_SHA256 as READ_SCHEMA_SHA256

ROOT=Path(__file__).resolve().parent
SCHEMA_SHA256='d3e401cb8350b9ef982bb6cf6002e5fffccef689bbbdc16d4753b73602ed85c0'


def now():return datetime.now(timezone.utc).isoformat()


def definitions():
    raw=(ROOT/'native_spot_sensitivity_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The spot sensitivity write contract changed.')
    doc=json.loads(raw)
    require(doc['version']==VERSION and doc['read_schema_sha256']==READ_SCHEMA_SHA256
        and doc['method']['operation']==[4710,4] and doc['context_method']['operation']==[4586,2]
        and doc['public_login_level']=='IAUTHENTICAITON_LEVEL_NONE','Unexpected spot write contract.')
    for row in (doc['method'],doc['context_method']):
        for spec in row['inputs']+row['outputs']:spec[4]={int(key):value for key,value in spec[4].items()}
    require(set(doc['method']['inputs'][0][4])==set(range(5)) and not doc['method']['outputs'],'Unsupported sensitivity values.')
    read_definitions()
    return doc


def validate_params(params):
    require(isinstance(params,dict) and set(params)=={'expected_value','expected_enabled','value'},'Invalid spot-edit parameters.')
    choices=definitions()['method']['inputs'][0][4]
    require(type(params['expected_enabled']) is bool and all(type(params[key]) is int and params[key] in choices
        for key in ('expected_value','value')),'Choose a declared sensitivity and a boolean expected enabled state.')
    return params


class ChangeSession(TelemetrySession):
    def __init__(self,client,params):
        Session.__init__(self,client)
        self.params=validate_params(params)
        self.allowed={(tuple(row['operation']),b'') for row in read_definitions()['methods']}
        self.allowed.update((operation,b'') for operation in set(IDENTITY)|{(4586,2)})
        self.identity_verified=False;self.observed_at=0;self.armed=False;self.sent=False

    def arm(self,spot):
        require(self.identity_verified and not self.sent and 0<=time.monotonic()-self.observed_at<=5,'The write identity or preflight is unavailable.')
        require(spot.get('available') is True,'The mower does not report automatic spot cutting available.')
        require(type(spot.get('sensitivity')) is int and spot['sensitivity']==self.params['expected_value']
            and type(spot.get('enabled')) is bool and spot['enabled']==self.params['expected_enabled'],
            'The spot-cutting configuration changed. Read its current values and review the edit.')
        self.armed=True

    def prepare_request(self,packet):
        if len(packet)>=20 and packet[8]==1 and tuple(struct.unpack_from('<HH',packet,12))==(4710,4):
            require(packet[10]==0 and packet[4:8]==self.channel.to_bytes(4,'little') and packet[16:18]==b'\1\0'
                and packet[18:-2]==bytes((self.params['value'],)) and self.identity_verified and self.armed
                and not self.sent and 0<=time.monotonic()-self.observed_at<=5,'Only one freshly reviewed sensitivity write is allowed.')
            prepared=Session.prepare_request(self,packet)
            self.armed=False;self.sent=True
            return prepared
        return super().prepare_request(packet)

    async def write_value(self):
        packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4710,4,1)+bytes((self.params['value'],)))
        response=await self.exchange(packet,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',4710,4))
        require(len(response)==21 and response[17:19]==b'\0\0','Malformed sensitivity setter response.')
        return response[16]


async def capture(record,path,address,serial,params,require_dormant):
    def persist():path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    device=BLEDevice(address,'Automower',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=ChangeSession(client,params);record['transport']=session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity) and identity[0]['text']==VERSION
                and len(identity[1]['payload_hex'])==8 and identity[1]['value']==serial,'The expected mower identity and exact Main version are required.')
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION})
            session.identity_verified=True
            spec=definitions();rows=read_definitions()['methods']
            target=next(row for row in rows if row['name']=='SpotCutting.GetAllSettings')
            ordered=[row for row in rows if row is not target]+[target]
            async def snapshot():
                sample={'status':'PUBLIC_NATIVE_SETTINGS_CAPTURED','schema_sha256':READ_SCHEMA_SHA256,
                    'identity_verified':True,'identity':record['identity'],'captured_at':now(),'queries':[],
                    'source_command_id':record['request_id'],'origin':'explicit_sensitivity_edit'}
                for row in ordered:
                    reply=await session.getter(row);sample['queries'].append(reply)
                    if row is target:session.observed_at=time.monotonic()
                sample['finished_at']=now()
                return sample
            record['before_snapshot']=await snapshot()
            record['context_before']=await session.getter(spec['context_method']);persist()
            target_reply=record['before_snapshot']['queries'][-1]
            require(target_reply['result']==0,'The current spot-cutting settings could not be read.')
            spot={key:value['value'] for key,value in target_reply['values'].items()}
            require(spot.get('available') is True and type(spot.get('sensitivity')) is int
                and spot['sensitivity'] in spec['method']['inputs'][0][4],'The current spot-cutting configuration is unsupported.')
            if spot['sensitivity']==params['value']:
                record['already_set']=True;record['after_snapshot']=record['before_snapshot'];return
            if require_dormant:
                context=record['context_before']
                require(context['result']==0 and context['values']['mowerState']['value']==2 and spot['enabled'] is False,
                    'The qualification guard requires Stopped state and disabled spot cutting.')
            session.arm(spot)
            record['write_prepared_at']=now();record['write_attempted']=True;persist()
            try:record['setter_result']=await session.write_value()
            except Exception as error:record['write_error']=type(error).__name__+': '+str(error)
            record['write_attempted']=session.sent;persist()
            try:
                record['after_snapshot']=await snapshot()
                record['context_after']=await session.getter(spec['context_method'])
            except Exception as error:record['readback_error']=type(error).__name__+': '+str(error)
        finally:
            record['write_attempted']=session.sent
            await session.close_link()
            await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--address');parser.add_argument('--serial',type=int)
    parser.add_argument('--request-id');parser.add_argument('--require-dormant',action='store_true')
    args=parser.parse_args();definitions()
    if not args.execute:
        print('OFFLINE_NATIVE_SPOT_CHANGE_VALIDATED_NO_WRITE');return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address)
        and type(args.serial) is int and 0<args.serial<=0xffffffff,'A configured address and expected serial are required.')
    require(args.request_id is not None and str(UUID(args.request_id))==args.request_id,'A canonical request UUID is required.')
    params=validate_params(json.loads(sys.stdin.read(2049)))
    root=ROOT.parent/'app/private/native-settings/changes';root.mkdir(parents=True,exist_ok=True)
    path=root/f'change-{args.request_id}.json'
    record={'status':'PREPARED_NATIVE_SPOT_CHANGE','schema_sha256':SCHEMA_SHA256,'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
        'request_id':args.request_id,'params':params,'captured_at':now(),'identity_verified':False,'write_attempted':False,
        'require_dormant':args.require_dormant,'before_snapshot':None,'after_snapshot':None,'setter_result':None}
    with path.open('x',encoding='utf-8') as stream:json.dump(record,stream,indent=2)
    try:asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial,params,args.require_dormant),timeout=60))
    except Exception as error:record['error']=type(error).__name__+': '+str(error)
    record.update(status='NATIVE_SPOT_CHANGE_FINISHED',finished_at=now())
    path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}));return 0


if __name__=='__main__':raise SystemExit(main())
