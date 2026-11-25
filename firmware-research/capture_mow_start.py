"""Bounded read-only snapshot for the owner's intermittent start refusal.

Offline by default. No PIN, service login, keep-awake, movement, reset, firmware
or settings command. A BLE link can itself wake the mower; that observation
limit is retained in every report. Failed captures are never retried or replaced.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import struct
from bleak import BleakClient,BleakScanner
from bleak.backends.device import BLEDevice
from ble_files import FilesSession
from ble_status import READ
from ble_tls_trust_test import ADDRESS
import startup_no_pico as startup

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'private/restart-analysis-20261024'
MODEL=ROOT/'private/main-p21na-112-3-model.json'
PUBLIC='IAUTHENTICAITON_LEVEL_NONE' # Exact spelling in the inspected112.3 schema.
GETTERS=(('mower_mode','MowerApp','GetMode',4586,1),('mower_state','MowerApp','GetState',4586,2),
 ('mower_activity','MowerApp','GetActivity',4586,3),('mower_error','MowerApp','GetError',4586,6),
 ('error_confirmable','MowerApp','IsErrorConfirmable',4586,8),('inactive_reason','MowerApp','GetInactiveReason',4586,19),
 ('driver_owner','Driver','GetDriverOwner',5000,25),('planner_restriction','Planner','GetRestrictionReason',4658,0),
 ('planner_next_start','Planner','GetNextStartTime',4658,1),('local_operator','Authentication','IsLocalOperatorLoggedIn',4664,12),
 ('power_mode','SystemPower','GetPowerMode',4674,1),('fota_state','Fota','GetState',5296,6),('fota_connection','Fota','GetConnectionStatus',5296,7))
LOG=re.compile(r'LogMultiFile/debug_(\d+)\.log\.gzip\Z')
UI_GETTERS=(('hmi_state','Hmi','GetInternalState',5100,4),('hmi_view','Hmi','GetActiveView',5100,5),
            ('trusted_safety_pin','Authentication','IsTrustedToEnterSafetyPin',4664,8))

def require(condition,message):
    if not condition:raise RuntimeError(message)
def sha(data):return hashlib.sha256(data).hexdigest()
def save(path,record):path.write_text(json.dumps(record,indent=2),encoding='utf-8')

def queries(ui_status=False):
    methods={(x['family'],x['command']):x for x in json.loads(MODEL.read_text())['body']['methods']}
    result=[('node_version',96,0),('serial',4698,10),('battery_percent',4106,20)]
    for name,family,command,major,minor in GETTERS+(UI_GETTERS if ui_status else ()):
        method=methods[(family,command)]
        require(not method.get('inParams') and PUBLIC in method['loginLevels'],'Public zero-argument getter required')
        protocol={x['key']:int(x['value']) for x in method['protocol']}
        require((protocol['msgType'],protocol['subCmd'])==(major,minor),'Inspected read-only protocol identity changed')
        result.append((name,major,minor))
    return result

def admitted(values):
    require(len(values)>=3 and all(x.get('result')==0 for x in values[:3]),'Complete identity read required')
    require(values[0].get('text')==startup.VERSION and values[1].get('value')==123456789,'Recorded owner mower/version required')
    # This is not a programming gate: preserve even a low-battery failure state.
    require(1<=len(bytes.fromhex(values[2].get('payload_hex','')))<=4 and 0<=values[2].get('value',-1)<=100,'Battery field malformed')

class FastLogSession(FilesSession):
    """Log-prefix listing and the already-qualified 1800-byte read size.

    This does not change the shared filesystem implementation or any firmware
    installation source seal. No broad-list fallback or partial-file overwrite.
    """
    async def list_files(self):
        node=next(q for q in self.report['queries'] if q['name']=='node_version')
        require(node.get('result')==0 and node.get('text')==self.expected_node,'Exact log schema required')
        result,data=await self.filesystem(0)
        require(result==0 and data==b'\1','Filesystem unavailable')
        result,data=await self.filesystem(11,b'\0LogMultiFile/\0')
        self.report['open_listing_result']=result
        require(result==0 and len(data)==4,'Filtered log listing failed')
        handle=data;self.report['files']=[]
        try:
            for _ in range(256):
                result,data=await self.filesystem(13,handle)
                if result!=0:
                    self.report['listing_terminal_result']=result
                    require(result==1 and not data,'Unexpected filtered-list termination')
                    return
                require(len(data)>=18 and data[-1]==0,'Malformed filtered log entry')
                size,checksum,kind,created,modified=struct.unpack('<IIBII',data[:17])
                path=data[17:-1].decode('ascii')
                require(path.startswith('LogMultiFile/'),'Native prefix filter returned unrelated entry')
                self.report['files'].append(dict(size=size,crc32=checksum,type=kind,created=created,modified=modified,path=path))
            raise RuntimeError('Filtered log listing exceeds256 entries')
        finally:
            result,data=await self.filesystem(12,handle)
            self.report['close_listing_result']=result
            require(result==0 and not data,'Filtered-list close unconfirmed; no replay')

    async def read_file(self,path,expected_size,output):
        require(LOG.fullmatch(path) is not None and 0<expected_size<=65536,'One bounded closed log required')
        require(not output.exists(),'Never overwrite a captured log')
        result,handle=await self.filesystem(2,b'\0\1\0\0\0'+path.encode('ascii')+b'\0')
        require(result==0 and len(handle)==4,'Closed log read-open failed')
        content=bytearray()
        try:
            while len(content)<expected_size:
                count=min(1800,expected_size-len(content))
                result,data=await self.filesystem(4,handle+struct.pack('<I',count))
                require(result==0 and len(data)==count+4 and int.from_bytes(data[:4],'little')==count,'Closed log length changed')
                content.extend(data[4:])
            result,data=await self.filesystem(4,handle+struct.pack('<I',1))
            require(result==0 and data==bytes(4),'Closed log has unexpected trailing bytes')
        finally:
            result,data=await self.filesystem(3,handle)
            self.report['close_file_result']=result
            require(result==0 and not data,'Closed log close unconfirmed; no replay')
        with output.open('xb') as f:f.write(content)

def select_logs(files,before=None,count=4):
    require(type(count) is int and 1<=count<=16,'Closed-log count must be1..16')
    require(before is None or type(before) is int and before>0,'Positive exclusive log boundary required')
    selected=sorted((x for x in files if x['type']==0 and LOG.fullmatch(x['path'])
        and (before is None or int(LOG.fullmatch(x['path'])[1])<before)),
        key=lambda x:int(LOG.fullmatch(x['path'])[1]))[-count:]
    require(selected and all(0<x['size']<=65536 for x in selected)
        and sum(x['size'] for x in selected)<=128*1024,'Closed-log budget exceeded')
    return selected


async def capture(run,record,definition,logs,known_device=False,fast_logs=False,log_before=None,log_count=4):
    # WinRT accepts a previously identified BLEDevice by public address without
    # a new discovery scan. No private backend fields are changed. Identity is
    # still read and checked before other status/log requests.
    device=BLEDevice(ADDRESS,'AM440 iQ',None) if known_device else await BleakScanner.find_device_by_address(ADDRESS,timeout=8)
    require(device is not None,'Mower radio unavailable; preserve physical state before changing PIN or power')
    async with BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=(FastLogSession if fast_logs else FilesSession)(client);await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            # Read identity before the remaining public status getters.
            await session.read_status('Main',40,queries=definition[:3]);admitted(session.report['queries'])
            record['progress']='IDENTITY_VERIFIED';save(run/'result.json',record)
            for name,major,minor in definition[3:]:
                from ble_status import frame
                request=frame(session.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,0))
                reply=await session.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',major,minor))
                require(len(reply)==int.from_bytes(reply[17:19],'little')+21,'Status reply length differs')
                data=reply[19:-2];item=dict(name=name,result=reply[16],payload_hex=data.hex())
                require(reply[16]!=0 or 1<=len(data)<=4,'Public status field width differs')
                if reply[16]==0:item['value']=int.from_bytes(data,'little')
                session.report['queries'].append(item)
                record['queries']=session.report['queries'];save(run/'result.json',record)
            record['progress']='PUBLIC_STATUS_CAPTURED';save(run/'result.json',record)
            if logs:
                await session.list_files()
                require(session.report.get('listing_terminal_result')==1 and session.report.get('close_listing_result')==0,'Complete closed listing required')
                files=session.report['files'];save(run/'files.json',files)
                selected=select_logs(files,log_before,log_count)
                record['logs']=[]
                for item in selected:
                    destination=run/item['path'].replace('/','__');await session.read_file(item['path'],item['size'],destination)
                    content=destination.read_bytes()
                    with gzip.GzipFile(fileobj=io.BytesIO(content)) as decoded:text=decoded.read(256*1024+1)
                    require(len(text)<=256*1024,'Decoded log budget exceeded')
                    destination.with_suffix('.txt').write_bytes(text)
                    record['logs'].append(dict(name=item['path'],bytes=len(content),sha256=sha(content)));save(run/'result.json',record)
            record['status']='READ_ONLY_START_SNAPSHOT_COMPLETE'
        finally:
            record['queries']=session.report['queries']
            record['link_established']='connect_response' in session.report
            await startup.close(client,session,record);save(run/'result.json',record)

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true')
    parser.add_argument('--phase',choices=('bench','before-charge','after-charge','start-refused','manual-action'),default='bench')
    parser.add_argument('--logs',action='store_true',help='Also read closed logs, total128KiB; default four')
    parser.add_argument('--log-before',type=int,help='Read only closed debug logs below this numeric file ID (exclusive)')
    parser.add_argument('--log-count',type=int,default=4,help='Maximum closed logs,1..16; default4')
    parser.add_argument('--known-device',action='store_true',help='WinRT: use the verified public mower address directly instead of requiring a new advertisement scan')
    parser.add_argument('--ui-status',action='store_true',help='Also read three public HMI/authentication status getters')
    parser.add_argument('--fast-logs',action='store_true',help='With --logs: restrict listing to LogMultiFile/ and use proven1800-byte reads, with EOF checks')
    args=parser.parse_args(argv);require(not args.fast_logs or args.logs,'--fast-logs requires --logs')
    require(args.logs or args.log_before is None and args.log_count==4,'Log selection requires --logs')
    require(1<=args.log_count<=16 and (args.log_before is None or args.log_before>0),'Invalid closed-log range')
    definition=queries(args.ui_status)
    if not args.execute:
        print(json.dumps(dict(status='OFFLINE_FIXED_READ_ONLY_CAPTURE_VALIDATED',queries=definition,logs=args.logs),indent=2));return 0
    run=PRIVATE/('start-'+args.phase+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
    record=dict(status='PREPARED_READ_ONLY_START_SNAPSHOT',phase=args.phase,started_utc=datetime.now(timezone.utc).isoformat(),
        source_sha256=sha(Path(__file__).read_bytes()),model_sha256=sha(MODEL.read_bytes()),query_definition=definition,
        connection_mode='known-public-device' if args.known_device else 'discovery',
        log_read_mode='filtered-prefix-1800-byte-with-EOF' if args.fast_logs else 'original-full-list-128-byte',
        log_before=args.log_before,log_count=args.log_count,
        scope='Read-only; no PIN, service login, keep-awake, movement, reset, firmware or settings command.',
        limits='BLE link establishment may wake a processor. Compare log sequence, not mower wall clock. Bench capture is not a field start test.')
    save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
    async def bounded():
        async with asyncio.timeout(90):await capture(run,record,definition,args.logs,args.known_device,args.fast_logs,args.log_before,args.log_count)
    try:asyncio.run(bounded());code=0
    except Exception as error:record.update(status='READ_ONLY_CAPTURE_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));code=1
    record['finished_utc']=datetime.now(timezone.utc).isoformat();save(run/'result.json',record)
    print(json.dumps(dict(status=record['status'],error=record.get('error'),queries=record.get('queries',[])),indent=2));return code

if __name__=='__main__':raise SystemExit(main())
