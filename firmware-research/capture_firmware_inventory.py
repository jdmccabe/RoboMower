"""Read public version and inventory fields through one verified Main link."""
import argparse
import asyncio
from datetime import datetime,timezone
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import READ,Session,frame
from capture_map_locations import IDENTITY,LocationSession,VERSION,require

ROOT=Path(__file__).resolve().parent
SCHEMA_SHA256='6a0ac1bf7d2ebb5637fb882c554a89a9b4064511eaaa19fca2beaa85b09192e7'
OPS=((4698,22),(5794,0),(5794,1),(5794,2),(5794,3),(5794,4),(5794,5),(5794,6),(5794,8))
NODE_FIELDS=('name','node_type','board_type','serial_number','boot_version','application_version')
NODE_IDENTITY=('name','node_type','serial_number')
MAX_NODES=32


async def settle_count(session,inventory,count):
    """Observe bounded discovery progress; never repeat the cache refresh."""
    inventory.update(settle_counts=[],discovery_stable=False)
    consecutive=1 if count is not None and count>0 else 0
    for _ in range(7):
        await asyncio.sleep(2)
        row=await session.read_field('count')
        inventory['settle_counts'].append(row)
        value=row['value']
        if value is None:
            return None
        require(type(value) is int and 0<=value<=MAX_NODES,'Unsupported inventory node count.')
        consecutive=consecutive+1 if value>0 and value==count else 1 if value>0 else 0
        count=value
        if consecutive>=3:
            inventory['discovery_stable']=True
            return count
    return None


@lru_cache(maxsize=1)
def definitions():
    raw=(ROOT/'firmware_inventory_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public inventory schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION,'Unsupported inventory schema.')
    require({tuple(row['operation']) for row in document['methods']}==set(OPS),'Unexpected inventory operation.')
    return {method['key']:method for method in document['methods']}


def decode(kind,data):
    if kind=='uint32':
        require(len(data)==4,'Invalid inventory integer width.')
        return int.from_bytes(data,'little')
    if kind=='version':
        require(len(data)==2,'Invalid board version width.')
        return f'{data[1]}.{data[0]}'
    if kind=='none':
        require(not data,'Unexpected refresh output.')
        return None
    require(kind in ('ascii','ascii64'),'Unsupported inventory output.')
    require(kind!='ascii64' or len(data)==64,'Invalid package-version width.')
    value=data.rstrip(b'\0').decode('ascii')
    require(len(value)<=4096 and all(32<=ord(char)<=126 for char in value),'Invalid inventory text.')
    return value


class InventorySession(LocationSession):
    node_count=0
    allow_refresh=False

    def prepare_request(self,packet):
        if packet[8]!=1:
            return super().prepare_request(packet)
        require(len(packet)>=20 and packet[10]==0,'Only fixed inventory request frames are allowed.')
        operation=struct.unpack_from('<HH',packet,12)
        arguments=packet[18:-2]
        require(operation in OPS+IDENTITY and len(arguments)==int.from_bytes(packet[16:18],'little'),
                'Outside the public inventory allowlist.')
        if operation[0]==5794 and operation[1] in (2,3,4,5,6,8):
            require(len(arguments)==4 and 0<=int.from_bytes(arguments,'little')<self.node_count<=MAX_NODES,
                    'Inventory index outside the observed node count.')
        else:
            require(not arguments,'Unexpected inventory arguments.')
        if operation==(5794,0):
            require(self.allow_refresh,'A refresh requires an observed empty cache.')
            self.allow_refresh=False
        return Session.prepare_request(self,packet)

    async def read_field(self,key,index=None):
        method=definitions()[key]
        operation=tuple(method['operation'])
        arguments=b'' if index is None else struct.pack('<I',index)
        packet=frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*operation,len(arguments))+arguments)
        response=await self.exchange(packet,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*operation))
        self.report.setdefault('inventory_replies',[]).append({'operation':list(operation),'index':index,'frame_hex':response.hex()})
        require(len(response)==int.from_bytes(response[17:19],'little')+21,'Malformed inventory response.')
        code=response[16]
        return {'operation':list(operation),'index':index,'result':code,
                'value':decode(method['output'],response[19:-2]) if code==0 else None,
                'observed_at':datetime.now(timezone.utc).isoformat()}


async def capture(record,path,address,serial):
    def persist():
        path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    device=BLEDevice(address,'Automower',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=InventorySession(client)
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(row['result']==0 for row in identity)
                    and len(identity[1]['payload_hex'])==8 and identity[1]['value']==serial,
                    'The expected mower serial is required.')
            version=identity[0]['text']
            require(version and all(32<=ord(char)<=126 for char in version),'Invalid reported Main version.')
            record.update(identity_verified=True,identity={'serial_number':serial,'version':version},
                          identity_observed_at=datetime.now(timezone.utc).isoformat())
            record.update(package=None,inventory=None)
            if version==VERSION:
                record['package']=await session.read_field('package')
                inventory={'count_before':await session.read_field('count'),'refresh':None,
                           'count_after':None,'count_final':None,'nodes':[]}
                record['inventory']=inventory
                count=inventory['count_before']['value']
                if count==0:
                    session.allow_refresh=True
                    inventory['refresh']=await session.read_field('refresh')
                    if inventory['refresh']['result']==0:
                        await asyncio.sleep(5)
                        inventory['count_after']=await session.read_field('count')
                        count=inventory['count_after']['value']
                if count is not None and (count>0 or inventory['refresh'] and inventory['refresh']['result']==0):
                    count=await settle_count(session,inventory,count)
                if count is not None and count>0:
                    require(type(count) is int and count<=MAX_NODES,'Unsupported inventory node count.')
                    session.node_count=count
                    for index in range(count):
                        fields={key:await session.read_field(key,index) for key in NODE_FIELDS}
                        check={key:await session.read_field(key,index) for key in NODE_IDENTITY}
                        inventory['nodes'].append({'index':index,'fields':fields,'identity_after':check})
                        persist()
                    inventory['count_final']=await session.read_field('count')
            record['status']='PUBLIC_FIRMWARE_INVENTORY_CAPTURED'
        finally:
            await session.close_link()
            await client.stop_notify(READ)
            record['transport']=session.report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--address')
    parser.add_argument('--serial',type=int)
    args=parser.parse_args()
    methods=definitions()
    if not args.execute:
        print('OFFLINE_PUBLIC_FIRMWARE_INVENTORY_VALIDATED_'+str(len(methods)))
        return 0
    if not args.address or not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address):
        parser.error('A public Bluetooth address is required.')
    if type(args.serial) is not int or not 0<args.serial<=0xffffffff:
        parser.error('The expected mower serial is required.')
    root=ROOT.parent/'app/private/firmware-inventory/captures'
    root.mkdir(parents=True,exist_ok=True)
    path=root/datetime.now(timezone.utc).strftime('inventory-%Y%m%dT%H%M%S%fZ.json')
    record={'status':'PREPARED_PUBLIC_FIRMWARE_INVENTORY','schema_sha256':SCHEMA_SHA256,
            'reader_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
            'captured_at':datetime.now(timezone.utc).isoformat()}
    try:
        asyncio.run(asyncio.wait_for(capture(record,path,args.address,args.serial),timeout=90))
        code=0
    except Exception as error:
        record.update(status='PUBLIC_FIRMWARE_INVENTORY_STOPPED',error=type(error).__name__+': '+str(error))
        code=1
    record['finished_at']=datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({'status':record['status'],'output':str(path)}))
    return code


if __name__=='__main__':
    raise SystemExit(main())
