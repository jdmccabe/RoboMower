"""Apply one reviewed native setting through one ordinary owner login."""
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
from ble_status import Session,READ,frame
from owner_operator_session import OwnerOperatorSession,definitions as auth_definitions,parse_pin,SCHEMA_SHA256 as AUTH_SHA256
from capture_native_settings import definitions as read_definitions,SCHEMA_SHA256 as READ_SHA256
from capture_map_locations import ROOT,VERSION,MODEL,require

SCHEMA_SHA256='a55418709fb235170f74c3681ed50fdc46fdab84681bd209b8c1d3d65001ea10'
SETTERS={(4722,1),(4722,3),(4460,5),(4460,7),(4692,5),(4692,3)}


def now():return datetime.now(timezone.utc).isoformat()


def definitions():
    raw=(ROOT/'native_operator_settings_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The native operator settings contract changed.')
    doc=json.loads(raw)
    require(doc['version']==VERSION and doc['owner_schema_sha256']==AUTH_SHA256 and doc['read_schema_sha256']==READ_SHA256
        and {tuple(row['method']['operation']) for row in doc['settings'].values()}==SETTERS,'Unsupported native operator contract.')
    context=doc['context_method']
    require(context['operation']==[4586,2] and not context['inputs'],'Unexpected native context getter.')
    for field in context['outputs']:field[4]={int(key):value for key,value in field[4].items()}
    reads={row['name']:row for row in read_definitions()['methods']};auth_definitions()
    for spec in doc['settings'].values():
        method=spec['method']
        require(len(method['inputs'])==1 and method['inputs'][0][1] in ('bool','uint8') and method['inputs'][0][2]==1
            and not method['outputs'] and 'IAUTHENTICATION_LEVEL_OPERATOR' in method['login_levels'],
            'Only fixed ordinary operator scalar settings are allowed.')
        method['inputs'][0][4]={int(key):value for key,value in method['inputs'][0][4].items()}
        output=next(field for field in reads[spec['getter']]['outputs'] if field[0]==spec['field'])
        require(method['inputs'][0][1:]==output[1:],'The native setter and readback types differ.')
    return doc


def audit_metadata():
    raw=MODEL.read_bytes();doc=definitions()
    require(sha256(raw).hexdigest()==doc['metadata_sha256'],'The native operator source metadata differs.')
    body=json.loads(raw)['body'];methods={row['family']+'.'+row['command']:row for row in body['methods']}
    types={row['name']:row for row in body['types']}
    def signature(fields):
        result=[]
        for field in fields:
            kind=field['type'];unit='';enums={}
            while kind in types:
                definition=types[kind];unit=unit or definition.get('postfix','')
                if definition.get('enums'):enums={int(row['value'],0):row['key'] for row in definition['enums']}
                kind=definition['type']
            require(kind in ('bool','uint8'),'Unexpected native scalar width.')
            result.append([field['name'],kind,1,unit,enums])
        return result
    for method in [spec['method'] for spec in doc['settings'].values()]+[doc['context_method']]:
        source=methods[method['name']];protocol={r['key']:r['value'] for r in source['protocol']}
        require(method['operation']==[int(protocol['msgType']),int(protocol['subCmd'])]
            and method.get('login_levels',source['loginLevels'])==source['loginLevels']
            and method['inputs']==signature(source.get('inParams',[])) and method['outputs']==signature(source.get('outParams',[])),
            'Native operator signature, width, units or enum differs.')


def validate_params(params):
    require(isinstance(params,dict) and set(params)=={'setting','expected_value','value'},'Unsupported native setting parameters.')
    settings=definitions()['settings'];require(isinstance(params['setting'],str) and params['setting'] in settings,'Unsupported native setting.')
    field=settings[params['setting']]['method']['inputs'][0]
    for key in ('expected_value','value'):
        value=params[key]
        require(type(value) is bool if field[1]=='bool' else type(value) is int and value in field[4],
            'Choose an exact declared boolean or enum value.')
    return params


class OperatorEditSession(OwnerOperatorSession):
    def __init__(self,client,params):
        super().__init__(client)
        self.params=validate_params(params);self.spec=definitions()['settings'][params['setting']]
        self.write_payload=bytes((int(params['value']),))
        self.allowed.update((tuple(row['operation']),b'') for row in read_definitions()['methods'])
        self.allowed.add(((4586,2),b''))
        self.operator_verified=False;self.setting_observed_at=0;self.change_armed=False;self.setting_sent=False

    def arm_change(self,current):
        require(self.identity_verified and self.operator_verified and not self.setting_sent
            and 0<=time.monotonic()-self.setting_observed_at<=5,'Fresh mower, operator access and configuration are required.')
        available=self.spec['availability_field'];value=current.get(self.spec['field'])
        require(not available or current.get(available) is True,'The mower does not report this native feature available.')
        require(type(value) is type(self.params['expected_value']) and value==self.params['expected_value'],
            'The native setting changed. Read its current value and review the edit.')
        self.change_armed=True

    def prepare_request(self,packet):
        if len(packet)>=20 and packet[8]==1 and tuple(struct.unpack_from('<HH',packet,12))==tuple(self.spec['method']['operation']):
            require(packet[10]==0 and packet[4:8]==self.channel.to_bytes(4,'little') and packet[16:18]==b'\1\0'
                and packet[18:-2]==self.write_payload and self.identity_verified and self.operator_verified and self.change_armed
                and not self.setting_sent and 0<=time.monotonic()-self.setting_observed_at<=5,'Only the one freshly reviewed native scalar write is allowed.')
            prepared=Session.prepare_request(self,packet);self.change_armed=False;self.setting_sent=True
            return prepared
        return super().prepare_request(packet)

    async def write_setting(self):
        operation=self.spec['method']['operation']
        response=await self.exchange(frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*operation,1)+self.write_payload),
            lambda p:len(p)==21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*operation))
        require(response[17:19]==b'\0\0','The native setter response length differs.')
        return response[16]


async def capture(record,path,address,serial,params,pin,require_stopped):
    def persist():path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    declared=definitions();auth={row['key']:row for row in auth_definitions()['methods']}
    async with BleakClient(BLEDevice(address,'Automower',None),timeout=12,pair=False,
            winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=OperatorEditSession(client,params);record['transport']=session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5);record['phase']='identity'
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity) and identity[0]['text']==VERSION
                and len(identity[1]['payload_hex'])==8 and identity[1]['value']==serial,'The expected mower and exact Main version are required.')
            session.identity_verified=True
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION},phase='initial_snapshot')
            rows=read_definitions()['methods'];target=next(row for row in rows if row['name']==session.spec['getter'])
            ordered=[row for row in rows if row is not target]+[target]
            async def snapshot():
                sample={'status':'PUBLIC_NATIVE_SETTINGS_CAPTURED','schema_sha256':READ_SHA256,'identity_verified':True,
                    'identity':record['identity'],'captured_at':now(),'queries':[],
                    'source_command_id':record['request_id'],'origin':'explicit_operator_setting_edit'}
                for row in ordered:
                    sample['queries'].append(await session.getter(row))
                    if row is target:session.setting_observed_at=time.monotonic()
                sample['finished_at']=now();return sample
            def current(sample):
                row=sample['queries'][-1]
                require(row['result']==0 and row.get('values') is not None,'The target setting could not be read.')
                values={key:item['value'] for key,item in row['values'].items()}
                flag=session.spec['availability_field']
                require(not flag or values.get(flag) is True,'The target feature is unavailable.')
                value=values[session.spec['field']]
                validate_params({**params,'expected_value':value})
                return values,value
            def same_reviewed(value):
                return type(value) is type(params['expected_value']) and value==params['expected_value']
            def stopped(context):
                require(not require_stopped or context['result']==0 and context['values']['mowerState']['value']==2,
                    'The owner qualification requires Stopped state.')
            record['initial_snapshot']=await snapshot()
            record['context_initial']=await session.getter(declared['context_method'])
            _,initial=current(record['initial_snapshot']);persist()
            if type(initial) is type(params['value']) and initial==params['value']:
                record.update(already_set=True,after_snapshot=record['initial_snapshot']);return
            require(same_reviewed(initial),'The native setting changed before login. Review its fresh value.')
            stopped(record['context_initial'])
            record['phase']='owner_preflight';record['auth']={};details=record['auth']
            details['level_before']=await session.getter(auth['level'])
            details['attempts_before']=await session.getter(auth['attempts']);session.counter_observed_at=time.monotonic()
            require(details['level_before']['result']==details['attempts_before']['result']==0,'Owner login preflight failed.')
            session.arm(pin,details['attempts_before']['values']['operatorPin']['value'],details['level_before']['values']['loginLevel']['value'])
            record.update(phase='owner_login',pin_may_be_submitted=True);persist()
            try:
                details['login_result']=await session.enter_pin();pin=None
                require(details['login_result']==0,'The mower refused owner login; no retry.')
                details['level_authenticated']=await session.getter(auth['level'])
                require(details['level_authenticated']['result']==0 and details['level_authenticated']['values']['loginLevel']['value']==1,
                    'Ordinary Operator access was not verified.')
                session.operator_verified=True;record['phase']='reviewed_snapshot'
                record['before_snapshot']=await snapshot()
                record['context_before']=await session.getter(declared['context_method'])
                values,_=current(record['before_snapshot']);stopped(record['context_before'])
                session.arm_change(values);record.update(phase='setting_submission',write_may_be_sent=True,write_prepared_at=now());persist()
                try:record['setter_result']=await session.write_setting()
                except Exception as error:record['write_error_type']=type(error).__name__
                record['write_attempted']=session.setting_sent;persist();record['phase']='readback'
                try:
                    record['after_snapshot']=await snapshot()
                    record['context_after']=await session.getter(declared['context_method'])
                except Exception as error:record['readback_error_type']=type(error).__name__
            finally:
                if session.login_attempted:
                    session.operator_verified=False;record['phase']='logout'
                    try:
                        details['logout']=await session.getter(auth['logout'])
                        details['level_after_logout']=await session.getter(auth['level'])
                    except Exception as error:details['logout_error_type']=type(error).__name__
            record['phase']='finished'
        finally:
            pin=None;record['pin_submitted_once']=session.login_attempted;record['logout_sent_once']=session.logout_sent
            record['write_attempted']=session.setting_sent
            await session.close_link();await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--require-stopped',action='store_true')
    parser.add_argument('--address');parser.add_argument('--serial',type=int);parser.add_argument('--request-id')
    args=parser.parse_args();definitions()
    if not args.execute:print('OFFLINE_OPERATOR_NATIVE_SETTINGS_VALIDATED_6');return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address)
        and type(args.serial) is int and 0<args.serial<=0xffffffff,'A configured Bluetooth address and expected mower serial are required.')
    require(args.request_id is not None and str(UUID(args.request_id))==args.request_id,'A canonical request UUID is required.')
    payload=json.loads(sys.stdin.read(2049))
    require(isinstance(payload,dict) and set(payload)=={'params','pin'},'Only reviewed parameters and a private PIN are accepted.')
    params=validate_params(payload['params']);pin=parse_pin(payload['pin']);payload.clear()
    root=ROOT.parent/'app/private/native-settings/operator-changes';root.mkdir(parents=True,exist_ok=True)
    path=root/f'change-{args.request_id}.json'
    record={'status':'PREPARED_NATIVE_OPERATOR_EDIT','phase':'connecting','schema_sha256':SCHEMA_SHA256,
        'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
        'session_sha256':sha256((ROOT/'owner_operator_session.py').read_bytes()).hexdigest(),
        'request_id':args.request_id,'params':params,'captured_at':now(),'identity_verified':False,'pin_submitted_once':False,
        'write_attempted':False,'setter_result':None,'require_stopped':args.require_stopped}
    with path.open('x',encoding='utf-8') as stream:json.dump(record,stream,indent=2)
    try:asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial,params,pin,args.require_stopped),timeout=65))
    except Exception as error:record['error_type']=type(error).__name__
    finally:pin=None
    record.update(status='NATIVE_OPERATOR_EDIT_FINISHED',finished_at=now());path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}));return 0


if __name__=='__main__':raise SystemExit(main())
