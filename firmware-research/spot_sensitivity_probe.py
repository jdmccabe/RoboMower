"""Bounded public sensitivity 2 -> 3 -> 2 test while spot cutting is disabled."""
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
from capture_map_locations import IDENTITY,VERSION,require
from capture_native_telemetry import TelemetrySession

ROOT=Path(__file__).resolve().parent
SCHEMA_SHA256='6e813a6cd3f0e82c715c8447b445af5320a7839a06c7abe8d66ff2837c767916'


def now():return datetime.now(timezone.utc).isoformat()


def definitions():
    raw=(ROOT/'spot_sensitivity_test_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The sensitivity probe schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION and document['original_sensitivity']==2 and document['probe_sensitivity']==3
        and document['required_mower_state']==2,'Unexpected sensitivity probe bounds.')
    require({tuple(row['operation']) for row in document['methods']}=={(4586,2),(4710,5),(4710,4)},'Unexpected probe operation.')
    for row in document['methods']:
        for spec in row['inputs']+row['outputs']:spec[4]={int(key):value for key,value in spec[4].items()}
    return document


class ProbeSession(TelemetrySession):
    def __init__(self,client):
        Session.__init__(self,client)
        self.allowed={(operation,b'') for operation in set(IDENTITY)|{(4586,2),(4710,5)}}
        self.identity_verified=False
        self.phase='observe'
        self.observed_at=0
        self.armed_value=None

    def arm(self,phase,state,spot):
        require(self.identity_verified and state==2 and type(state) is int,'Verified mower identity and fresh Stopped state are required.')
        require(spot.get('available') is True and spot.get('enabled') is False,'Spot cutting must remain available and disabled.')
        require(0<=time.monotonic()-self.observed_at<=5,'The preflight observation expired.')
        expected=2 if phase=='apply' else 3
        require(phase in ('apply','restore') and self.phase==('observe' if phase=='apply' else 'apply_sent'),
            'The probe phase cannot be repeated.')
        require(type(spot.get('sensitivity')) is int and spot['sensitivity']==expected,'The sensitivity differs from the expected value.')
        self.armed_value=3 if phase=='apply' else 2
        self.phase='armed_'+phase

    def prepare_request(self,packet):
        if len(packet)>=20 and packet[8]==1 and tuple(struct.unpack_from('<HH',packet,12))==(4710,4):
            require(packet[10]==0 and packet[4:8]==self.channel.to_bytes(4,'little') and packet[16:18]==b'\1\0'
                and self.phase in ('armed_apply','armed_restore') and packet[18:-2]==bytes((self.armed_value,)),
                'Only the currently armed sensitivity write is allowed.')
            require(self.identity_verified and 0<=time.monotonic()-self.observed_at<=5,'The write preflight expired.')
            prepared=Session.prepare_request(self,packet)
            self.phase='apply_sent' if self.phase=='armed_apply' else 'restore_sent'
            self.armed_value=None
            return prepared
        return super().prepare_request(packet)

    async def observe(self,rows):
        state=await self.getter(rows['state'])
        spot=await self.getter(rows['spot'])
        require(state['result']==0 and spot['result']==0,'A preflight getter failed.')
        self.observed_at=time.monotonic()
        return state,spot

    async def write(self,value):
        packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4710,4,1)+bytes((value,)))
        response=await self.exchange(packet,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',4710,4))
        require(len(response)==21 and response[17:19]==b'\0\0','Malformed setter response.')
        return response[16]


def unpack_observation(observation):
    state,spot=observation
    return state['values']['mowerState']['value'],{key:value['value'] for key,value in spot['values'].items()}


async def capture(record,path,address,serial):
    def persist():path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    device=BLEDevice(address,'Automower',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=ProbeSession(client);record['transport']=session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity) and identity[0]['text']==VERSION
                and len(identity[1]['payload_hex'])==8 and identity[1]['value']==serial,'The expected mower identity and exact Main version are required.')
            session.identity_verified=True
            record.update(identity_verified=True,identity={'serial_number':serial,'version':VERSION},observations=[])
            rows={row['key']:row for row in definitions()['methods']}
            async def observe(phase):
                observation=await session.observe(rows)
                record['observations'].append({'phase':phase,'state':observation[0],'spot':observation[1]})
                persist()
                return unpack_observation(observation)
            state,spot=await observe('before')
            session.arm('apply',state,spot)
            record['apply_prepared_at']=now();persist()
            apply_code=None
            try:
                apply_code=await session.write(3)
                record['apply_result']=apply_code
            except Exception as error:record['apply_error']=type(error).__name__+': '+str(error)
            persist()
            state,spot=await observe('after_apply')
            if spot['sensitivity']==2:
                require(state==2 and spot['available'] is True and spot['enabled'] is False,'Unexpected unchanged-state observation.')
                record['status']='PUBLIC_SPOT_PROBE_UNCHANGED_NOT_QUALIFIED'
                return
            require(apply_code in (None,0),'A rejected write was followed by an unexpected change; no restore was attempted.')
            session.arm('restore',state,spot)
            record['restore_prepared_at']=now();persist()
            try:record['restore_result']=await session.write(2)
            except Exception as error:record['restore_error']=type(error).__name__+': '+str(error)
            persist()
            state,spot=await observe('after_restore')
            require(state==2 and spot['available'] is True and spot['enabled'] is False and spot['sensitivity']==2,
                'The original dormant configuration was not verified after restore.')
            record['status']='PUBLIC_SPOT_SENSITIVITY_WRITE_RESTORE_VERIFIED'
        finally:
            record['last_phase']=session.phase
            await session.close_link()
            await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--address');parser.add_argument('--serial',type=int)
    args=parser.parse_args();definitions()
    if not args.execute:
        print('OFFLINE_SPOT_PROBE_SCHEMA_VALIDATED_NO_WRITE')
        return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address)
        and type(args.serial) is int and 0<args.serial<=0xffffffff,'A configured address and expected serial are required.')
    root=ROOT.parent/'app/private/native-settings/write-tests';root.mkdir(parents=True,exist_ok=True)
    path=root/datetime.now(timezone.utc).strftime('spot-%Y%m%dT%H%M%S%fZ.json')
    record={'status':'PREPARED_PUBLIC_SPOT_PROBE','schema_sha256':SCHEMA_SHA256,'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
        'captured_at':now(),'identity_verified':False,'planned_sensitivity':[2,3,2],
        'scope':'Exact dormant sensitivity test. No PIN, authentication, enabled-flag, motion or firmware request.'}
    try:asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial),timeout=60))
    except Exception as error:record.update(status='PUBLIC_SPOT_PROBE_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error))
    record['finished_at']=now();path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}))
    return 0 if record['status']=='PUBLIC_SPOT_SENSITIVITY_WRITE_RESTORE_VERIFIED' else 2


if __name__=='__main__':raise SystemExit(main())
