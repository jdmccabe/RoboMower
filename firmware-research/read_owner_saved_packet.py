"""Read one owner collector packet over public BLE, without acknowledging it.

Offline by default. Exact identity and all installed-image fingerprints precede
the fixed virtual read. No login, update, restart, settings, motion or file write.
This diagnoses recording independently of the outbound Wi-Fi connection.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import threading

import native_delivery_install as install
from native_delivery_ble_complete import FileSession,flow_control
from ble_status import READ,WRITE,frame,valid_frame
from record_json import save

sys.path.insert(0,str(install.ROOT.parent))
from app.server.collector_link import TOKEN,STATUS
from app.server.collector_protocol import MAX_PACKET,decode_file,PROFILE_SHA256
from app.server.collector_decode import decode
from app.server.onboard_host import read_profile

OWNER = install.owner
GET = (4826,4)


class PacketSession(OWNER.CycleSession):
    def __init__(self,client,flow):
        super().__init__(client)
        self.flow,self.inspection,self.packet_reads = flow,set(),0

    def prepare_request(self,packet):
        if valid_frame(packet) and packet[8] == 1 and len(packet) >= 20:
            op,raw = tuple(struct.unpack_from('<HH',packet,12)),packet[18:-2]
            OWNER.require(op not in ((4664,4),(4664,10),(4664,11),(4664,15),
                                     (4842,1),(4842,2),OWNER.CYCLE),'Public packet reads only.')
            if op == GET:
                OWNER.require(self.identity_verified and self.image_verified and len(raw) == 8,
                              'Complete owner image proof is required before custom data.')
                handle,packed = struct.unpack('<2I',raw)
                OWNER.require(handle == TOKEN and packed&65535 <= MAX_PACKET and 1 <= packed>>16 <= 240,
                              'Only bounded reads of the fixed collector handle are allowed.')
                OWNER.require(self.packet_reads < 256,'Saved-packet read budget exhausted.')
                self.packet_reads += 1
                self.allowed.add((op,raw))
                try: return super().prepare_request(packet)
                finally: self.allowed.discard((op,raw))
        return super().prepare_request(packet)

    async def exchange(self,packet,predicate):
        return await FileSession.exchange(self,packet,predicate)


async def get(session,offset=0):
    raw = await session.rpc(GET,struct.pack('<2I',TOKEN,offset|(240<<16)))
    OWNER.require(len(raw) >= 40 and int.from_bytes(raw[:4],'little') == len(raw)-4,
                  'Virtual read length differs.')
    state = STATUS.unpack_from(raw,4)
    phase,error,number,size,loaded,cursor,total,acked = state
    OWNER.require(phase in range(1,6) and error <= 3 and size <= 32768 and loaded <= size
                  and total <= MAX_PACKET and acked in (0,1)
                  and struct.unpack_from('<I',raw,36)[0] == offset,'Invalid virtual source status.')
    if phase == 3:
        OWNER.require(error == 0 and 0 < size == loaded and total == size+148 and offset <= total
                      and len(raw) == 40+min(240,total-offset),'Inconsistent saved collector packet.')
    else: OWNER.require(len(raw) == 40 and total == 0,'Unready source supplied bytes.')
    return state,raw[40:]


async def packet(session,observe=lambda state:None):
    for _ in range(80):
        state,part = await get(session)
        observe(state)
        if state[0] == 4: return state,None
        OWNER.require(state[0] != 5,'Native saved-file source refused the read.')
        if state[0] == 3: break
    else: raise TimeoutError('Saved source did not become ready within its read bound.')
    result = bytearray(part)
    while len(result) < state[6]:
        current,part = await get(session,len(result))
        observe(current)
        OWNER.require(current == state,'Pending packet changed during diagnosis; no acknowledgement sent.')
        result.extend(part)
    return state,bytes(result)


async def capture(run,record,item,profile):
    persist = lambda:save(run/'result.json',record)
    record['bluetooth_attempted'] = True; persist()
    device = install.BLEDevice(OWNER.ADDRESS,'AM440 iQ',None)
    async with install.BleakClient(device,timeout=12,pair=False,
                                  winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session = PacketSession(client,flow_control(client.services.get_characteristic(WRITE).properties))
        record['transport'] = session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await OWNER.identity(session)
            record['hardware_contacted'] = True
            await session.rpc((4674,2))
            record['before'] = await OWNER.snapshot(session); record['blocks'] = []
            await OWNER.fingerprints(session,item['before'],record['blocks'],persist)
            record['source_observations']=[]
            def observe(state):
                value=list(state);record['source_status']=value
                if not record['source_observations'] or record['source_observations'][-1]!=value:
                    record['source_observations'].append(value);persist()
            state,raw = await packet(session,observe); record['source_status'] = list(state)
            if raw is None:
                record['status'] = 'PUBLIC_BLE_SAVED_SOURCE_EMPTY_NO_ACK'
            else:
                received = decode_file(raw,lambda device:profile.secret if device == profile.device else None)
                OWNER.require(received.serial == OWNER.SERIAL and received.profile_sha256 == PROFILE_SHA256,
                              'The saved packet belongs to another owner/profile.')
                capture = decode(received.raw)
                capture['source'] = 'authenticated_native_ble_diagnostic'
                (run/'packet.bin').write_bytes(raw); (run/'log.cbor.gzip').write_bytes(received.raw)
                save(run/'decoded.json',capture)
                record.update(status='OWNER_SAVED_PACKET_BLE_VERIFIED_NOT_IMPORTED_OR_ACKNOWLEDGED',
                    packet_sha256=sha256(raw).hexdigest(),gzip_sha256=sha256(received.raw).hexdigest(),
                    sample_count=len(capture['samples']),maximum_step_ms=capture['maximum_raw_ms_step'],
                    boot_identities=sorted({tuple(s['boot_identity']) for s in capture['samples'] if s['boot_identity']}))
        finally:
            await session.close_link()
            response = bytes.fromhex(session.report.get('close_link_response',''))
            record['link_close_verified'] = (valid_frame(response) and response[8] == 0 and
                response[10:-2] == b'\3\1'+session.channel.to_bytes(4,'little'))
            if client.is_connected: await client.stop_notify(READ)
            persist()
            if sys.exc_info()[0] is None:
                OWNER.require(record['link_close_verified'],'Logical link close is unconfirmed; no retry.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true'); parser.add_argument('--run',type=Path)
    args = parser.parse_args(); install.audit(); item = install.package.bundle('restore')
    if not args.execute:
        print('OFFLINE_PUBLIC_OWNER_PACKET_READER_NO_HARDWARE'); return 0
    run = args.run.resolve() if args.run else None
    OWNER.require(run is not None and run.is_relative_to((install.PRIVATE/'data-read').resolve()) and not run.exists(),
                  'A new private diagnostic directory is required.')
    profile = read_profile(OWNER.APP_PRIVATE/'onboard')
    OWNER.require(profile.transport == 'native-file' and profile.serial == OWNER.SERIAL,'Commissioned owner profile required.')
    run.mkdir(parents=True)
    record = dict(status='PUBLIC_PACKET_DIAGNOSIS_PENDING',started_at=install.now(),bluetooth_attempted=False,
                  hardware_contacted=False,imported_to_app=False,pin_requests=0,ack_requests=0,
                  stage_requests=0,cycle_requests=0,settings_requests=0,motion_requests=0,encryption_added=False,
                  source_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    save(run/'result.json',record)
    try:
        with OWNER.NativeOperationGate(threading.Lock(),OWNER.ReadOnlyJobs(OWNER.APP_PRIVATE/'observations.sqlite3'),
                                       OWNER.APP_PRIVATE/'native-activity.lock'):
            asyncio.run(asyncio.wait_for(capture(run,record,item,profile),240))
    except Exception as error:
        record.update(status='PUBLIC_PACKET_DIAGNOSIS_STOPPED_NO_CONTROL_REPLAY',error_type=type(error).__name__)
        if isinstance(error,(ValueError,RuntimeError)): record['error_message'] = str(error)[:180]
    record['finished_at'] = install.now(); save(run/'result.json',record)
    print(json.dumps(dict(status=record['status'],result=str(run/'result.json'))))
    return int(record['status'] not in ('PUBLIC_BLE_SAVED_SOURCE_EMPTY_NO_ACK',
        'OWNER_SAVED_PACKET_BLE_VERIFIED_NOT_IMPORTED_OR_ACKNOWLEDGED'))


if __name__ == '__main__': raise SystemExit(main())
