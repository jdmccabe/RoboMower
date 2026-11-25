"""One bounded, public read of native collector files. No settings or firmware.

Default mode is offline. Execution verifies exact Main version and owner serial,
copies one existing config, and optionally one older closed-looking channel-4
log from a fresh filtered listing. No authentication, creation or deletion.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import re
import struct
from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_files import FilesSession
from ble_status import READ
from capture_map_locations import ROOT,MODEL,VERSION,IDENTITY,require

CONFIG='Configs/LonaTimerData_emb.jbor'
LOG_DIRECTORY='GenericDataCollector/Channel4/'
LOG=re.compile(r'GenericDataCollector/Channel4/multiChannel_([0-9]{1,10})\.cbor\.gzip\Z')
CONFIG_LIMIT=16*1024
LOG_LIMIT=32*1024
CAPTURE_SECONDS=75
MODEL_SHA='02854e2f6a71734f86e19d0a6849434e6bc3e3fe7ef35f8717ed7166df9753b6'
CONFIG_SETS={
    'lona':((CONFIG,'lona-timer.jbor',CONFIG_LIMIT),),
    'mower-position':(
        ('Configs/MowerCyclePositionData_emb.jbor','mower-position.jbor',CONFIG_LIMIT),
        ('Configs/MowerCycleSlowPositionData_emb.jbor','mower-slow-position.jbor',CONFIG_LIMIT)),
    'mower-details':(
        ('Configs/MowerCyclePeriodicData_emb.jbor','mower-periodic.jbor',24*1024),
        ('Configs/MowerCycleMowerStateData_emb.jbor','mower-state.jbor',24*1024)),
}


def audit():
    raw=MODEL.read_bytes();require(hashlib.sha256(raw).hexdigest()==MODEL_SHA,'Exact collector metadata required.')
    methods=json.loads(raw)['body']['methods'];wanted={(4826,i) for i in (2,3,4,11,12,13)}|set(IDENTITY)
    found=set()
    for method in methods:
        protocol={p['key']:int(p['value']) for p in method['protocol']};op=(protocol['msgType'],protocol['subCmd'])
        if op in wanted:
            require('IAUTHENTICAITON_LEVEL_NONE' in method['loginLevels'],'A file survey operation is not public.')
            found.add(op)
    require(found==wanted,'Fixed collector read schema incomplete.')


class CollectorFiles(FilesSession):
    def __init__(self,client,config_set='lona'):
        super().__init__(client);self.identity_verified=False;self.file_handle=None;self.listing_handle=None
        require(config_set in CONFIG_SETS,'Unknown fixed config set.')
        self.configs=CONFIG_SETS[config_set]
        self.allowed_paths={path for path,_,_ in self.configs};self.downloads=[]

    def prepare_request(self,packet):
        if packet[8]==1:
            require(len(packet)>=20 and packet[10]==0,'Only read requests allowed.')
            op=struct.unpack_from('<HH',packet,12);args=packet[18:-2]
            require(int.from_bytes(packet[16:18],'little')==len(args),'Malformed read arguments.')
            allowed=op in IDENTITY and not args
            if self.identity_verified and op[0]==4826:
                minor=op[1]
                if minor==2 and self.file_handle is None:
                    allowed=args in {b'\0\1\0\0\0'+p.encode('ascii')+b'\0' for p in self.allowed_paths}
                elif minor==3:allowed=self.file_handle is not None and args==self.file_handle
                elif minor==4:
                    allowed=self.file_handle is not None and len(args)==8 and args[:4]==self.file_handle and 1<=int.from_bytes(args[4:],'little')<=128
                elif minor==11:allowed=self.listing_handle is None and args==b'\0'+LOG_DIRECTORY.encode()+b'\0'
                elif minor in (12,13):allowed=self.listing_handle is not None and args==self.listing_handle
            require(allowed,'Outside fixed collector-file read allowlist.')
        else:require(packet[10:11] in (b'\x14',b'\x08',b'\x02'),'Only Main link setup/close allowed.')
        return super().prepare_request(packet)

    async def read_file(self,*args,**kwargs):
        raise RuntimeError('Use the bounded EOF-checked collector read_complete method.')

    async def read_complete(self,path,destination,maximum):
        require(path in self.allowed_paths and self.identity_verified and self.file_handle is None,'Verified fixed file required.')
        require(type(maximum) is int and 0<maximum<=LOG_LIMIT,'Invalid read byte budget.')
        result,handle=await self.filesystem(2,b'\0\1\0\0\0'+path.encode('ascii')+b'\0')
        require(result==0 and len(handle)==4,'Read-only collector file open failed.')
        self.file_handle=handle;content=bytearray()
        try:
            while True:
                requested=min(128,maximum+1-len(content))
                result,data=await self.filesystem(4,handle+struct.pack('<I',requested))
                require(result==0 and len(data)>=4,'Collector file read failed.')
                count=int.from_bytes(data[:4],'little')
                require(count==len(data)-4 and count<=requested,'Collector read count mismatch.')
                if not count:break
                require(len(content)+count<=maximum,'Collector file exceeds its byte budget.')
                content.extend(data[4:])
        finally:
            try:
                result,data=await self.filesystem(3,handle)
                require(result==0 and not data,'Collector file close failed.')
            finally:self.file_handle=None
        with destination.open('xb') as target:target.write(content)
        record={'mower_path':path,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest(),'local_path':str(destination)}
        self.downloads.append(record);return record

    async def select_saved_log(self):
        require(self.identity_verified and self.listing_handle is None,'Verified Main identity required.')
        result,handle=await self.filesystem(11,b'\0'+LOG_DIRECTORY.encode()+b'\0')
        require(result==0 and len(handle)==4,'Filtered collector listing failed.')
        self.listing_handle=handle;rows=[]
        try:
            for _ in range(64):
                result,data=await self.filesystem(13,handle)
                if result==1 and not data:break
                require(result==0 and len(data)>=18 and data[-1]==0,'Invalid collector listing response.')
                size,checksum,kind,created,modified=struct.unpack('<IIBII',data[:17]);path=data[17:-1].decode('ascii')
                match=LOG.fullmatch(path)
                if match and kind==0 and 0<size<=LOG_LIMIT:rows.append((int(match[1]),path,size))
            else:raise RuntimeError('Collector listing exceeded 64 entries; no log selected.')
        finally:
            try:
                result,data=await self.filesystem(12,handle)
                require(result==0 and not data,'Collector listing close failed.')
            finally:self.listing_handle=None
        require(len({p for _,p,_ in rows})==len(rows),'Duplicate collector listing entries.')
        rows.sort()
        if len(rows)<2:return None
        # Avoid the newest file. This is a selection precaution, not proof that
        # a log is immutable; decoding must still verify the compressed stream.
        selected=rows[-2];self.allowed_paths.add(selected[1]);return selected


async def capture(args,directory,record):
    device=BLEDevice(args.address,'AM440 iQ',None)
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=CollectorFiles(client,args.config_set);record['downloads']=session.downloads
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=(('node_version',96,0),('serial',4698,10)))
            identity=session.report['queries']
            require(len(identity)==2 and all(q['result']==0 for q in identity) and identity[0]['text']==VERSION and identity[1]['value']==args.serial,
                'Expected serial and exact Main version required.')
            session.identity_verified=True;record['identity_verified']=True
            for path,name,maximum in session.configs:
                await session.read_complete(path,directory/name,maximum)
            if args.include_log:
                selected=await session.select_saved_log()
                record['saved_log_selected']=selected is not None
                if selected:await session.read_complete(selected[1],directory/'native-collector.cbor.gzip',LOG_LIMIT)
            record['status']='NATIVE_COLLECTOR_FILES_COPIED'
        finally:
            record['transport']=session.report
            await session.close_link();await client.stop_notify(READ)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--execute',action='store_true');parser.add_argument('--include-log',action='store_true')
    parser.add_argument('--config-set',choices=CONFIG_SETS,default='lona')
    parser.add_argument('--address');parser.add_argument('--serial',type=int);args=parser.parse_args();audit()
    if not args.execute:
        print(json.dumps({'status':'OFFLINE_PUBLIC_COLLECTOR_FILE_ALLOWLIST_CHECKED','configs':[p for p,_,_ in CONFIG_SETS[args.config_set]],'optional_log_directory':LOG_DIRECTORY,'timeout_seconds':CAPTURE_SECONDS}));return 0
    require(args.address is not None and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',args.address) is not None and args.serial is not None and 0<args.serial<=0xffffffff,
        'Execution requires configured Bluetooth address and expected serial.')
    directory=ROOT/'private/onboard-logging-20261103'/datetime.now(timezone.utc).strftime('collector-read-%Y%m%dT%H%M%S%fZ');directory.mkdir(parents=True,exist_ok=False)
    record={'status':'PREPARED','identity_verified':False,'metadata_sha256':MODEL_SHA,'reader_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'config_set':args.config_set,'downloads':[],
        'scope':'Public fixed read-only existing files; no authentication, configuration, create, delete, firmware, restart or movement request.'}
    try:asyncio.run(asyncio.wait_for(capture(args,directory,record),timeout=CAPTURE_SECONDS));code=0
    except Exception as error:record.update(status='NATIVE_COLLECTOR_READ_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
    record['finished_at']=datetime.now(timezone.utc).isoformat();(directory/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps({'status':record['status'],'files_copied':len(record['downloads']),'output':str(directory/'result.json'),'error':record.get('error')}));return code


if __name__=='__main__':raise SystemExit(main())
