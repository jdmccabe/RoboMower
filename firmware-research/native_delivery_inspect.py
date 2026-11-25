"""Read only the first retained logging package after its interrupted upload.

No PIN, login, file open/write, removal, staging, restart or motion operation.
The complete current image and owner identity are verified first. Offline by
default; execution observes size/hash twice without replaying the failed write.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading

import native_delivery_install as install
from ble_status import frame, valid_frame, READ, WRITE
from record_json import save

OWNER, PRIVATE = install.owner, install.PRIVATE


class InspectSession(OWNER.CycleSession):
    def __init__(self,client,name):
        super().__init__(client)
        OWNER.require(name == install.package.assets('diagnostic')['name'],'Only the retained first package may be inspected.')
        self.name = name
        self.inspection = {((4826,9),b'\0'+name.encode()+b'\0'),
                           ((5826,1),b'\1\0\0'+name.encode()+b'\0')}
        self.allowed.update(self.inspection)

    def prepare_request(self,request):
        if valid_frame(request) and request[8] == 1 and len(request) >= 20:
            op,raw = tuple(struct.unpack_from('<HH',request,12)),request[18:-2]
            OWNER.require(op not in ((4664,4),(4664,10),(4664,11),(4664,15),OWNER.CYCLE), 'Public reads only.')
            if (op,raw) in self.inspection:
                OWNER.require(self.identity_verified and self.image_verified,'Verify the owner and full current image first.')
        return super().prepare_request(request)

    async def exchange(self,request,predicate):
        request = self.prepare_request(request)
        op = tuple(struct.unpack_from('<HH',request,12)) if request[8] == 1 and len(request) >= 20 else None
        self.report['sent_packets'].append(dict(operation=list(op) if op else None,frame_bytes=len(request),payload='NOT_RETAINED'))
        for offset in range(0,len(request),17):
            await self.client.write_gatt_char(WRITE,request[offset:offset+17],response=False)
        async with asyncio.timeout(60 if op in ((4826,9),(5826,1)) else 10):
            while True:
                response = await self.queue.get()
                if self.response_matches(request,response,predicate): return response


def stat(raw,name):
    OWNER.require(len(raw) == 13+len(name)+1 and raw[0] == 0 and raw[13:] == name.encode()+b'\0',
                  'Exact retained-file stat response required.')
    size,created,modified = struct.unpack_from('<III',raw,1)
    return dict(bytes=size,created_raw=created,modified_raw=modified)


async def capture(run,record,item):
    persist = lambda:save(run/'result.json',record)
    record['hardware_contacted'] = True; persist()
    device = install.BLEDevice(OWNER.ADDRESS,'AM440 iQ',None)
    async with install.BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        s = InspectSession(client,item['name'])
        record['transport'] = s.report
        await client.start_notify(READ,s.receive)
        try:
            await asyncio.sleep(5)
            await OWNER.identity(s); await s.rpc((4674,2))
            record['before'] = await OWNER.snapshot(s); OWNER.admit(record['before'],0)
            record['blocks'] = []
            await OWNER.fingerprints(s,item['before'],record['blocks'],persist)
            before = await s.rpc((4826,9),b'\0'+item['name'].encode()+b'\0')
            record['file_before'] = stat(before,item['name']); persist()
            digest = await s.rpc((5826,1),b'\1\0\0'+item['name'].encode()+b'\0')
            OWNER.require(len(digest) == 36 and digest[:4] == struct.pack('<I',32),'Full retained-file SHA256 required.')
            record['actual_sha256'] = digest[4:].hex(); persist()
            after = await s.rpc((4826,9),b'\0'+item['name'].encode()+b'\0')
            record['file_after'] = stat(after,item['name'])
            size = record['file_after']['bytes']
            OWNER.require(before == after and 0 < size <= len(item['payload']) and
                          digest[4:] == sha256(item['payload'][:size]).digest(),'Retained bytes are not a stable exact prefix.')
            record['after'] = await OWNER.snapshot(s); OWNER.admit(record['after'],0)
            record.update(status='RETAINED_PACKAGE_STABLE_EXACT_PREFIX_NO_WRITES',prefix_bytes=size,
                          prefix_sha256=digest[4:].hex(),image_sha256=item['before_sha256'])
        finally:
            await s.close_link()
            record['link_close_verified'] = 'close_link_response' in s.report
            if client.is_connected: await client.stop_notify(READ)
            persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true'); parser.add_argument('--run',type=Path)
    args = parser.parse_args(); OWNER.audit(); item = install.package.bundle('diagnostic')
    if not args.execute:
        print('OFFLINE_FIXED_RETAINED_PACKAGE_INSPECTOR_NO_HARDWARE'); return 0
    run = args.run.resolve() if args.run else None
    OWNER.require(run is not None and run.is_relative_to((PRIVATE/'inspection').resolve()) and not run.exists(),'New private inspection run required.')
    prior = json.loads((PRIVATE/'execution/session-01/result.json').read_bytes())
    OWNER.require(prior['status']=='OWNER_LOGGING_STOPPED_REVIEW_REQUIRED_NO_REPLAY' and
                  not prior['stage_may_have_been_sent'] and not prior['cycle_may_have_been_sent'] and
                  prior['logout_verified'] and prior['link_close_verified'] and
                  prior['transfer']['created']==[item['name']],'The exact closed interrupted first upload is required.')
    run.mkdir(parents=True)
    record = dict(status='RETAINED_PACKAGE_INSPECTION_PENDING',started_at=install.now(),hardware_contacted=False,
                  file_name=item['name'],source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),writes=0,logins=0,
                  stage_requests=0,cycle_requests=0,encryption_added=False)
    save(run/'result.json',record)
    try:
        with OWNER.NativeOperationGate(threading.Lock(),OWNER.ReadOnlyJobs(OWNER.APP_PRIVATE/'observations.sqlite3'),OWNER.APP_PRIVATE/'native-activity.lock'):
            asyncio.run(asyncio.wait_for(capture(run,record,item),240))
    except Exception as error:
        record.update(status='RETAINED_PACKAGE_INSPECTION_STOPPED_NO_REPLAY',error_type=type(error).__name__)
    record['finished_at'] = install.now(); save(run/'result.json',record)
    print(json.dumps(dict(status=record['status'],result=str(run/'result.json'))))
    return int(record['status']!='RETAINED_PACKAGE_STABLE_EXACT_PREFIX_NO_WRITES')


if __name__ == '__main__':
    raise SystemExit(main())
