"""Back up recent closed channel8 logs using ordinary public read-only APIs.

Exact owner/image proof first; fixed namespace, bounded handles/bytes/calls.
No login, write, ACK, acquisition, settings, restart or mower control.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import threading

import logging_network_status_host as host
from native_delivery_ble_complete import FileSession,flow_control
from app.server.collector_decode import decode
from record_json import save

h,owner=host.install,host.owner
PRIVATE=host.package.ROOT/'private/owner-closed-logs-20261124'
DIRECTORY='GenericDataCollector/Channel8/'
LOG=re.compile(re.escape(DIRECTORY+'Configs/RoboMowerTelemetry1_')+r'([1-9][0-9]{0,9})\.cbor\.gzip\Z')

class Session(owner.CycleSession):
    def __init__(self,client):
        super().__init__(client)
        self.flow=flow_control(client.services.get_characteristic(h.WRITE).properties)
        self.inspection={entry for entry in self.allowed if entry[0]==(5826,1)}
        self.pending=None;self.listing=None;self.file=None;self.selected=set();self.calls=0
        self.preserve_state=False

    def check(self,minor,data):
        owner.require(self.identity_verified and self.image_verified,'Exact owner image required')
        owner.require(self.pending is None and self.calls<(2202 if minor in (3,12) else 2200),'Serialized bounded log reads required')
        if minor==11:okay=self.listing is None and data==b'\0'+DIRECTORY.encode()+b'\0'
        elif minor in (12,13):okay=self.listing is not None and data==self.listing
        elif minor==2:
            prefix=b'\0\1\0\0\0'
            okay=self.file is None and data.startswith(prefix) and data.endswith(b'\0')
            if okay:
                try:name=data[len(prefix):-1].decode('ascii')
                except UnicodeError:name=''
                okay=bool(LOG.fullmatch(name)) and name in self.selected
        elif minor==3:okay=self.file is not None and data==self.file
        elif minor==4:
            okay=self.file is not None and len(data)==8 and data[:4]==self.file and 1<=int.from_bytes(data[4:],'little')<=240
        else:okay=False
        owner.require(okay,'Outside fixed read-only closed-log operations')

    def prepare_request(self,packet):
        if h.valid_frame(packet) and packet[8]==1 and len(packet)>=20:
            op=tuple(struct.unpack_from('<HH',packet,12));raw=packet[18:-2]
            if self.preserve_state and op==(4674,2):
                raise RuntimeError('State-preserving capture cannot send power requests')
            if op in ((4664,4),(4664,10),(4664,11),(4664,15),(4842,1),(4842,2),owner.CYCLE):
                raise RuntimeError('Public log backup cannot authenticate or control the mower')
            if op[0]==4826:
                owner.require(self.pending==(op,raw),'Only the pending bounded read is allowed')
                self.allowed.add((op,raw))
                try:return super().prepare_request(packet)
                finally:self.allowed.discard((op,raw))
        return super().prepare_request(packet)

    async def exchange(self,*args):return await FileSession.exchange(self,*args)

    async def file_rpc(self,minor,data):
        self.check(minor,data);self.calls+=1;op=(4826,minor);self.pending=(op,data)
        # Consume known close handles before sending: an uncertain close is never replayed.
        if minor==12:self.listing=None
        if minor==3:self.file=None
        try:
            response=await self.exchange(h.frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data),
                lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*op))
            owner.require(len(response)==21+int.from_bytes(response[17:19],'little'),'Exact file reply width required')
            code,raw=response[16],response[19:-2]
            if minor in (2,11) and code==0:
                owner.require(len(raw)==4,'Exact read/list handle required')
                if minor==2:self.file=raw
                else:self.listing=raw
            return code,raw
        finally:self.pending=None


async def listing(session):
    code,handle=await session.file_rpc(11,b'\0'+DIRECTORY.encode()+b'\0')
    owner.require(code==0,'Owned log listing refused');rows={}
    try:
        for _ in range(128):
            code,raw=await session.file_rpc(13,handle)
            if code==1 and raw==b'':return rows
            owner.require(code==0 and len(raw)>=18 and raw[-1:]==b'\0','Bounded log listing row required')
            name=raw[17:-1].decode('ascii')
            owner.require(name.startswith(DIRECTORY) and name not in rows,'Unexpected/repeated listing path')
            rows[name]=list(struct.unpack_from('<IIBII',raw))
        raise RuntimeError('Listing limit exceeded')
    finally:owner.require(await session.file_rpc(12,handle)==(0,b''),'Listing close uncertain')


async def read_file(session,name,size):
    owner.require(0<size<=8192,'Bounded closed log size required')
    code,handle=await session.file_rpc(2,b'\0\1\0\0\0'+name.encode()+b'\0')
    owner.require(code==0,'Read-only log open refused');result=bytearray()
    try:
        while len(result)<size:
            count=min(240,size-len(result));code,raw=await session.file_rpc(4,handle+struct.pack('<I',count))
            owner.require(code==0 and len(raw)==count+4 and int.from_bytes(raw[:4],'little')==count,'Short/changed log read')
            result.extend(raw[4:])
        owner.require(await session.file_rpc(4,handle+struct.pack('<I',1))==(0,bytes(4)),'Exact EOF required')
    finally:owner.require(await session.file_rpc(3,handle)==(0,b''),'Read close uncertain')
    return bytes(result)


async def fingerprints_without_power(session,image,rows,persist):
    session.image_verified=False
    for offset in range(0,len(image),0x4000):
        argument=b'\1\1\0cxu-fw-sha256-'+f'{offset:06x}'.encode()+b'\0'
        expected=sha256(image[offset:offset+0x4000]).digest()
        owner.require(await session.rpc((5826,1),argument)==struct.pack('<I',32)+expected,'Current firmware differs')
        rows.append(dict(offset=offset,sha256=expected.hex()))
        if len(rows)%16==0:persist()
    owner.require(len(rows)==128,'Complete exact image proof required')
    session.image_verified=True


async def capture(run,record,preserve_state=False):
    image=host.package.assets('diagnostic')['before'];persist=lambda:save(run/'result.json',record)
    async with h.BleakClient(h.BLEDevice(owner.ADDRESS,'AM440 iQ',None),timeout=12,pair=False,
        winrt={'use_cached_services':False,'address_type':'public'}) as client:
        s=Session(client);s.preserve_state=preserve_state;record['transport']=s.report;record['hardware_contacted']=True
        await client.start_notify(h.READ,s.receive)
        try:
            await asyncio.sleep(5);await owner.identity(s)
            if not preserve_state:await s.rpc((4674,2))
            record['before']=await owner.snapshot(s);owner.require(record['before']['level']==0,'Public role required')
            record['blocks']=[]
            if preserve_state:await fingerprints_without_power(s,image,record['blocks'],persist)
            else:await owner.fingerprints(s,image,record['blocks'],persist)
            rows=await listing(s);record['listing_before']=rows;persist()
            candidates=sorted((int(LOG.fullmatch(n)[1]),n,v[0]) for n,v in rows.items()
                if LOG.fullmatch(n) and v[2]==0 and 0<v[0]<=8192)
            owner.require(len(candidates)>=2,'Two owned files required to hold back newest')
            chosen=candidates[:-1][-48:]
            owner.require(sum(size for _,_,size in chosen)<=131072,'Closed-log backup byte ceiling exceeded')
            s.selected={name for _,name,_ in chosen};record['files']=[]
            for number,name,size in chosen:
                raw=await read_file(s,name,size);capture=decode(raw)
                capture['source']='native_ble_read_only_file_backup'
                path=run/(str(number)+'.cbor.gzip');path.write_bytes(raw)
                save(run/(str(number)+'.decoded.json'),capture)
                record['files'].append(dict(number=number,name=name,bytes=size,sha256=sha256(raw).hexdigest(),samples=len(capture['samples'])))
                persist()
            after=await listing(s);record['listing_after']=after
            owner.require(all(rows[n]==after.get(n) for n in s.selected),'A selected file rotated/changed; backup remains provisional')
            record['after']=await owner.snapshot(s)
            record['status']='CLOSED_OWNER_LOGS_READ_ONLY_BACKUP_VERIFIED_NOT_WIFI_DELIVERY'
        finally:
            if s.file is not None:await s.file_rpc(3,s.file)
            if s.listing is not None:await s.file_rpc(12,s.listing)
            await s.close_link();record['close_verified']='close_link_response' in s.report
            await client.stop_notify(h.READ);persist()


def backup(run,preserve_state=False):
    record=dict(status='CLOSED_LOG_BACKUP_PENDING',started_at=h.now(),hardware_contacted=False,
        pin_requests=0,ack_requests=0,settings_writes=0,firmware_requests=0,motion_requests=0,preserve_state=preserve_state,source_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    try:
        with owner.NativeOperationGate(threading.Lock(),owner.ReadOnlyJobs(owner.APP_PRIVATE/'observations.sqlite3'),owner.APP_PRIVATE/'native-activity.lock'):
            asyncio.run(asyncio.wait_for(capture(run,record,preserve_state),360))
    except Exception as error:record.update(status='CLOSED_LOG_BACKUP_STOPPED_PRESERVE_PARTIAL',error_type=type(error).__name__,error_message=str(error)[:180])
    record['finished_at']=h.now();save(run/'result.json',record);print(record['status'])
    return int(record['status']!='CLOSED_OWNER_LOGS_READ_ONLY_BACKUP_VERIFIED_NOT_WIFI_DELIVERY')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--run',type=Path)
    parser.add_argument('--preserve-state',action='store_true',help='No power/keep-awake requests; a BLE link can itself wake Main')
    args=parser.parse_args();h.audit();host.package.assets('diagnostic')
    if not args.execute:print('OFFLINE_CLOSED_LOG_BACKUP_NO_HARDWARE');return 0
    owner.require(args.run is not None,'Fresh private run required')
    run=args.run.resolve();private=h.ROOT/'private/owner-closed-logs-20261124'
    owner.require(run.is_relative_to(private.resolve()) and not run.exists(),'Preserve previous reads')
    run.mkdir(parents=True);return backup(run,args.preserve_state)


if __name__=='__main__':raise SystemExit(main())
