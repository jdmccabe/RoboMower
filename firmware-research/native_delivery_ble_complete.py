"""Complete the fixed owner-signed files using flow-controlled public BLE APIs.

Offline by default. Live preflight reads identity, state and the full image.
Execution also remeasures the whole retained prefix before appending its tail.
No login, staging, restart, settings, endpoint, encryption or motion operation.
An uncertain write is never replayed. Only acknowledged handles are closed.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading
import time

import native_delivery_install as install
from native_delivery_wifi_upload import PrefixFiles, complete_files
from native_delivery_inspect import stat
from owner_package_transfer import FS
from ble_status import READ, WRITE, frame, valid_frame
from record_json import save

OWNER, PACKAGE = install.owner, install.package
WRITE_BYTES = 240


def flow_control(properties):
    properties = sorted(set(properties))
    OWNER.require('write' in properties or 'write-without-response' in properties,
                  'The discovered characteristic does not permit ordinary writes.')
    response = 'write' in properties
    return dict(properties=properties, response=response, fragment_bytes=17,
                fragment_delay_seconds=0 if response else 0.005)


class FileSession(OWNER.CycleSession):
    def __init__(self, client, gate, flow):
        super().__init__(client)
        self.files, self.flow = gate, flow
        self.file_calls = 0
        name = gate.retained.encode()
        self.inspection = {((4826,9),b'\0'+name+b'\0'),
                           ((5826,1),b'\1\0\0'+name+b'\0')}

    def prepare_request(self, request):
        if valid_frame(request) and request[8] == 1 and len(request) >= 20:
            op, data = tuple(struct.unpack_from('<HH',request,12)), request[18:-2]
            OWNER.require(op not in ((4664,4),(4664,10),(4664,11),(4664,15),
                                     (4842,1),(4842,2),OWNER.CYCLE), 'Public fixed-file access only.')
            file_call = op in FS or (op,data) in self.inspection
            if file_call:
                OWNER.require(self.identity_verified and self.image_verified and
                              request[10] == 0 and int.from_bytes(request[4:8],'little') == self.channel,
                              'The exact owner and complete running image must be verified first.')
                OWNER.require((op,data) in self.inspection or
                              (self.files.pending is not None and self.files.pending[:2] == (op,data)),
                              'Only the serialized fixed-package request is allowed.')
                self.allowed.add((op,data))
                try:
                    return super().prepare_request(request)
                finally:
                    self.allowed.discard((op,data))
        return super().prepare_request(request)

    async def exchange(self, request, predicate):
        request = self.prepare_request(request)
        linked = request[8] == 1 and len(request) >= 20
        op = tuple(struct.unpack_from('<HH',request,12)) if linked else None
        row = dict(operation=list(op) if op else None, frame_bytes=len(request),
                   transaction_id=request[11] if linked else None,
                   acknowledged=False, payload='NOT_RETAINED')
        self.report['sent_packets'].append(row)
        started = time.monotonic()
        # Include fragment transmission in the deadline. ATT write responses
        # provide flow control when supported; otherwise pace every fragment.
        async with asyncio.timeout(60 if op in FS or (linked and (op,request[18:-2]) in self.inspection) else 12):
            for offset in range(0,len(request),17):
                await self.client.write_gatt_char(WRITE,request[offset:offset+17],response=self.flow['response'])
                if self.flow['fragment_delay_seconds']:
                    await asyncio.sleep(self.flow['fragment_delay_seconds'])
            while True:
                response = await self.queue.get()
                if self.response_matches(request,response,predicate):
                    row.update(acknowledged=True,elapsed_ms=round((time.monotonic()-started)*1000,3))
                    return response

    async def file_rpc(self, op, data):
        if self.file_calls % 16 == 0:
            OWNER.require(await self.rpc((4674,2)) == b'', 'Temporary KeepAlive refused.')
        if self.file_calls % 64 == 0:
            install.admit(await OWNER.snapshot(self),0,files_only=True)
        packet = frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*op,len(data))+data)
        response = await self.exchange(packet,lambda p:len(p) >= 21 and
                                       p[10:16] == b'\1\xaf'+struct.pack('<HH',*op))
        OWNER.require(len(response) == 21+int.from_bytes(response[17:19],'little'), 'Exact file response required.')
        self.file_calls += 1
        return response[16],response[19:-2]


async def verify_prefix(session, gate, item, record, persist):
    name = gate.retained.encode()
    before = await session.rpc((4826,9),b'\0'+name+b'\0')
    info = stat(before,gate.retained)
    OWNER.require(gate.prefix <= info['bytes'] <= len(item['payload']), 'Retained size is outside the preserved bounds.')
    digest = await session.rpc((5826,1),b'\1\0\0'+name+b'\0')
    OWNER.require(digest == struct.pack('<I',32)+sha256(item['payload'][:info['bytes']]).digest(),
                  'The current complete retained prefix differs from the signed local file.')
    OWNER.require(await session.rpc((4826,9),b'\0'+name+b'\0') == before,
                  'Retained file changed during prefix verification.')
    gate.prefix = info['bytes']
    record['fresh_prefix'] = dict(**info,sha256=digest[4:].hex())
    persist()


async def capture(run,record,item,prefix,execute):
    persist = lambda:save(run/'result.json',record)
    gate = PrefixFiles(item['files'],item['name'],prefix)
    record['hardware_contacted'] = True; persist()
    device = install.BLEDevice(OWNER.ADDRESS,'AM440 iQ',None)
    async with install.BleakClient(device,timeout=12,pair=False,
                                  winrt={'use_cached_services':False,'address_type':'public'}) as client:
        characteristic = client.services.get_characteristic(WRITE)
        OWNER.require(characteristic is not None,'Fixed mower write characteristic is missing.')
        flow = flow_control(characteristic.properties)
        record['flow_control'] = flow
        session = FileSession(client,gate,flow)
        record['transport'] = session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            record['phase'] = 'public_identity_and_readiness'; persist()
            await OWNER.identity(session); await session.rpc((4674,2))
            record['before'] = await OWNER.snapshot(session)
            install.admit(record['before'],0,files_only=True)
            record['phase'] = 'complete_current_image'; record['blocks'] = []; persist()
            await OWNER.fingerprints(session,item['before'],record['blocks'],persist)
            record['fresh_before_files'] = await OWNER.snapshot(session)
            install.admit(record['fresh_before_files'],0,files_only=True)
            if not execute:
                record['status'] = 'PUBLIC_BLE_FILE_PREFLIGHT_VERIFIED_NO_FILE_ACCESS'
                return
            install.claim(run,'file-completion-claim.json',dict(at=install.now(),name=item['name'],
                          minimum_prefix_bytes=prefix,release_sha256=item['release_sha256'],replay_allowed=False))
            record['phase'] = 'remeasure_prefix_and_complete_signed_files'; persist()
            try:
                record['transfer'] = await complete_files(gate,session.file_rpc,
                    lambda:verify_prefix(session,gate,item,record,persist),persist,write_maximum=WRITE_BYTES)
            finally:
                record['transfer'] = gate.report(); persist()
            record['after'] = await OWNER.snapshot(session)
            install.admit(record['after'],0,files_only=True)
            record['status'] = 'SIGNED_LOGGING_AND_RESTORE_FILES_BLE_BYTE_VERIFIED_NOT_STAGED'
        finally:
            await session.close_link()
            reply = bytes.fromhex(session.report.get('close_link_response',''))
            record['link_close_verified'] = (valid_frame(reply) and reply[8] == 0 and
                reply[10:-2] == b'\3\1'+session.channel.to_bytes(4,'little'))
            if client.is_connected: await client.stop_notify(READ)
            persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--preflight',action='store_true')
    action.add_argument('--execute',action='store_true')
    parser.add_argument('--run',type=Path)
    args = parser.parse_args()
    install.audit(); item = PACKAGE.bundle('diagnostic')
    inspection_path = PACKAGE.PRIVATE/'inspection/prefix-01/result.json'
    inspection = json.loads(inspection_path.read_bytes())
    prefix = inspection['file_before']['bytes']
    OWNER.require(inspection['file_before'] == inspection['file_after'] and inspection['link_close_verified']
                  and len(inspection['blocks']) == 128
                  and inspection['actual_sha256'] == sha256(item['payload'][:prefix]).hexdigest(),
                  'Preserved independent exact-prefix evidence is required.')
    if not args.execute and not args.preflight:
        print('OFFLINE_FLOW_CONTROLLED_OWNER_FILE_COMPLETION_NO_HARDWARE'); return 0
    run = args.run.resolve() if args.run else None
    OWNER.require(run is not None and run.is_relative_to((PACKAGE.PRIVATE/'ble-completion').resolve()) and not run.exists(),
                  'A new private BLE completion run is required.')
    run.mkdir(parents=True)
    record = dict(status='BLE_FILE_COMPLETION_PENDING',phase='native_lease',started_at=install.now(),
                  hardware_contacted=False,execute=args.execute,pin_requests=0,stage_requests=0,cycle_requests=0,
                  settings_requests=0,motion_requests=0,encryption_added=False,write_chunk_bytes=WRITE_BYTES,
                  release_sha256=item['release_sha256'],inspection_sha256=sha256(inspection_path.read_bytes()).hexdigest(),
                  source_sha256={name:sha256((PACKAGE.ROOT/name).read_bytes()).hexdigest() for name in
                                 ('native_delivery_ble_complete.py','native_delivery_wifi_upload.py')})
    save(run/'result.json',record)
    try:
        with OWNER.NativeOperationGate(threading.Lock(),OWNER.ReadOnlyJobs(OWNER.APP_PRIVATE/'observations.sqlite3'),
                                       OWNER.APP_PRIVATE/'native-activity.lock'):
            asyncio.run(asyncio.wait_for(capture(run,record,item,prefix,args.execute),timeout=1800))
    except Exception as error:
        record.update(status='BLE_FILE_COMPLETION_STOPPED_REVIEW_NO_REPLAY',error_type=type(error).__name__)
        if isinstance(error,(ValueError,RuntimeError)): record['error_message'] = str(error)[:180]
    record['finished_at'] = install.now(); save(run/'result.json',record)
    print(json.dumps(dict(status=record['status'],result=str(run/'result.json'))))
    return int(record['status'] not in ('SIGNED_LOGGING_AND_RESTORE_FILES_BLE_BYTE_VERIFIED_NOT_STAGED',
                                       'PUBLIC_BLE_FILE_PREFLIGHT_VERIFIED_NO_FILE_ACCESS'))


if __name__ == '__main__': raise SystemExit(main())
