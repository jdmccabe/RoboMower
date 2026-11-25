"""Bounded ordinary owner-PIN login; current transaction IDs and redacted frames."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import time

from ble_status import Session,READ,WRITE,frame
from capture_map_locations import IDENTITY,VERSION,MODEL,require
from capture_native_telemetry import TelemetrySession

ROOT=Path(__file__).resolve().parent
SCHEMA_SHA256='f2ab6be22b5bf5006f59c46c656e244cc839ee0f3e6031f5dc646f17c94bbcd5'


def parse_pin(text):
    if not isinstance(text,str) or not re.fullmatch('[0-9]{4}',text):raise ValueError('Enter exactly four ASCII digits.')
    return text


def definitions():
    raw=(ROOT/'owner_operator_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The owner login contract changed.')
    doc=json.loads(raw)
    require(doc['version']==VERSION and {tuple(row['operation']) for row in doc['methods']}==
        {(4664,0),(4664,4),(4664,15),(4664,22)},'Unexpected owner login contract.')
    for row in doc['methods']:
        for spec in row['inputs']+row['outputs']:spec[4]={int(key):value for key,value in spec[4].items()}
    return doc


def audit_metadata():
    raw=MODEL.read_bytes();doc=definitions()
    require(sha256(raw).hexdigest()==doc['metadata_sha256'],'The original owner login metadata differs.')
    body=json.loads(raw)['body'];methods={row['family']+'.'+row['command']:row for row in body['methods']}
    types={row['name']:row for row in body['types']}
    def specs(fields):
        out=[]
        for field in fields:
            kind=field['type'];units='';enums={}
            while kind in types:
                definition=types[kind];units=units or definition.get('postfix','')
                if definition.get('enums'):enums={int(item['value'],0):item['key'] for item in definition['enums']}
                kind=definition['type']
            out.append([field['name'],kind,{'uint8':1,'uint16':2,'uint32':4}[kind],units,enums])
        return out
    for row in doc['methods']:
        original=methods[row['name']];protocol={item['key']:item['value'] for item in original['protocol']}
        require(row['operation']==[int(protocol['msgType']),int(protocol['subCmd'])]
            and row['inputs']==specs(original.get('inParams',[])) and row['outputs']==specs(original.get('outParams',[]))
            and row['login_levels']==original['loginLevels'],'The exact owner login signature differs.')


class OwnerOperatorSession(TelemetrySession):
    def __init__(self,client):
        Session.__init__(self,client)
        self.allowed={(operation,b'') for operation in set(IDENTITY)|{(4664,0),(4664,22),(4664,15)}}
        self.identity_verified=False;self.counter_observed_at=0
        self.pin_payload=None;self.armed=False;self.login_attempted=False;self.logout_sent=False

    def receive(self,sender,data):
        # Authentication responses are parsed and correlated, but raw inbound
        # bytes are never retained in this session's saved transport report.
        try:super().receive(sender,data)
        finally:self.report['received_chunks']=[]

    def arm(self,pin,remaining,level):
        parse_pin(pin)
        require(self.identity_verified and not self.login_attempted and not self.armed
            and 0<=time.monotonic()-self.counter_observed_at<=5,'Owner identity, fresh counters or one-shot login is unavailable.')
        require(type(remaining) is int and 0<remaining<=0xffffffff and type(level) is int and level==0,
            'The owner attempt counter or initial login level does not allow this check.')
        self.pin_payload=struct.pack('<H',int(pin));self.armed=True

    def prepare_request(self,packet):
        if len(packet)>=20 and packet[8]==1:
            operation=tuple(struct.unpack_from('<HH',packet,12))
            if operation in ((4664,0),(4664,22)):
                require(self.identity_verified,'The expected owner mower identity is required before authentication reads.')
            if operation==(4664,4):
                require(packet[10]==0 and packet[4:8]==self.channel.to_bytes(4,'little') and packet[16:18]==b'\2\0'
                    and self.pin_payload is not None and packet[18:-2]==self.pin_payload and self.armed
                    and not self.login_attempted and self.identity_verified
                    and 0<=time.monotonic()-self.counter_observed_at<=5,'Only one freshly authorized owner-PIN request is allowed.')
                prepared=Session.prepare_request(self,packet)
                self.login_attempted=True;self.armed=False
                return prepared
            if operation==(4664,15):
                require(self.login_attempted and not self.logout_sent,'Only one logout of this attempted owner login is allowed.')
                prepared=super().prepare_request(packet);self.logout_sent=True
                return prepared
        return super().prepare_request(packet)

    async def exchange(self,request,predicate):
        require(not(len(request)>=20 and request[8]==1 and tuple(struct.unpack_from('<HH',request,12))==(4664,4)),
            'PIN requests require the private redacted exchange.')
        return await super().exchange(request,predicate)

    async def close_link(self):
        await Session.close_link(self)
        if 'close_link_error' in self.report:self.report['close_link_error']='Control link close failed.'

    async def enter_pin(self):
        try:
            require(self.pin_payload is not None,'No fresh owner PIN is armed.')
            request=self.prepare_request(frame(self.channel,b'\0\xaf'+struct.pack('<HHH',4664,4,2)+self.pin_payload))
            self.report['sent_packets'].append({'operation':[4664,4],'transaction_id':request[11],'payload':'REDACTED'})
            for offset in range(0,len(request),17):
                await self.client.write_gatt_char(WRITE,request[offset:offset+17],response=False)
            async with asyncio.timeout(10):
                while True:
                    response=await self.queue.get()
                    if self.response_matches(request,response,lambda p:len(p)==21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',4664,4)):
                        require(response[17:19]==b'\0\0','The owner login response has an unexpected length.')
                        return response[16]
        finally:self.pin_payload=None;self.armed=False
