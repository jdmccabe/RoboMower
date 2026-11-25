"""Remove only four obsolete, locally archived files from the completed cycle.

Reads every byte first, checks the exact restored image and quiescent state,
then removes each known file once. No firmware, GC, format or setting command.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
import sys
import threading

import fota_flag_snapshot_install as host
import paused_wifi_service_install as old
import no_keypad_startup as access
from ble_status import Session as WireSession, READ
from owner_inert_stage import verify_files
from read_fota_flags import ReadSession, audit as read_audit, ZERO

ROOT = host.PRIVATE/'obsolete-source-retirement'


def contents():
    old.preparation()
    return {n:data for mode in old.SPECS for n,data in old.adapter().bundle(mode,signed=True)['files'].items()}


def ownership():
    proof = json.loads((host.ROOT.parent/'docs/verification/wifi-service-live-denial-2026-11-14.json').read_text())
    witness = proof['trials']['restore']
    path = host.ROOT.parent/witness['run']/'result.json'
    host.require(host.sha(path.read_bytes()) == witness['result_sha256'], 'Prior restore witness differs')
    result = json.loads(path.read_text())
    host.require(result['status'] == 'SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED'
                 and result['stage_retirement_acknowledged'] is True and result['final_login_level'] == '00'
                 and witness['after_image_sha256'] == host.BASE_SHA, 'Completed owned baseline restore required')
    failed = json.loads((host.PRIVATE/'upload-result.json').read_text())
    host.require(failed['status'] == 'DELIVERY_STOPPED_NOT_STAGED_NO_RETRY'
                 and failed['delivery']['failure_files_removed_verified'] is True
                 and failed['delivery']['installer_staged'] is False and failed['delivery']['reset_requested'] is False
                 and not any(host.adapter().claim(m).exists() for m in host.SPECS),
                 'New pair must be unactivated and its failed delivery cleaned')
    return {'prior_restore_result_sha256':witness['result_sha256'],
            'failed_delivery_sha256':host.sha((host.PRIVATE/'upload-result.json').read_bytes())}


def verified_sources(record, expected):
    items = record.get('file_readbacks',[])
    host.require(len(items) == len(expected) and {x['name'] for x in items} == set(expected),
                 'Every exact archived source must be read back before removal')
    for item in items:
        raw = expected[item['name']]
        host.require(item['bytes'] == len(raw) and item['sha256'] == host.sha(raw),
                     'Archived source bytes differ; no removal')


class SourceSession(ReadSession):
    def __init__(self, client, expected):
        super().__init__(client)
        self.expected, self.removal_armed, self.remove_attempts, self.file_calls = expected, False, set(), 0

    def prepare_request(self, packet):
        if packet[8] == 1:
            host.require(len(packet)>=20 and packet[10]==0, 'Native request required')
            op,data = struct.unpack_from('<HH',packet,12),packet[18:-2]
            host.require(len(data)==int.from_bytes(packet[16:18],'little'), 'Native request length differs')
            names = {n.encode() for n in self.expected}
            read_opens = {b'\0\1\0\0\0'+n+b'\0' for n in names}
            listings = {b'\0'+n+b'\0' for n in names}
            file_read = (op==(4826,2) and data in read_opens
                         or op==(4826,3) and len(data)==4
                         or op==(4826,4) and len(data)==8 and 1<=int.from_bytes(data[4:],'little')<=1800
                         or op==(4826,11) and data in listings
                         or op in ((4826,12),(4826,13)) and len(data)==4
                         or op in ((4956,0),(4956,3)) and data==b'\0')
            if op==(4826,7):
                host.require(self.removal_armed and data in listings and data not in self.remove_attempts,
                             'Only verified obsolete source may be removed once')
                self.remove_attempts.add(data)
            elif not file_read:
                host.require(op in ZERO or op==(5826,1), 'Only public status/image reads outside known sources')
                read_audit(op,data)
        else:
            host.require(packet[10:11] in (b'\x14',b'\x08',b'\x02'), 'Native link control only')
        return WireSession.prepare_request(self,packet)

    async def rpc(self, major, minor, data):
        if self.file_calls%32==0:
            await access.startup.keep_awake(self)
        self.file_calls += 1
        return await super().rpc(major,minor,data)


async def volume(session):
    result,raw = await session.rpc(4956,0,b'\0')
    host.require(result==0 and len(raw)==28, 'Volume query malformed')
    value = dict(zip(('total','used','blocks','free_blocks','allocated_pages','deleted_pages','retval'),struct.unpack('<6Ii',raw)))
    host.require(value['retval']==0, 'Native capacity query failed')
    return value


async def remove_once(session, name, record, persist):
    path = b'\0'+name.encode()+b'\0'
    record.setdefault('removal_attempts',[]).append(name)
    persist()
    result,raw = await session.rpc(4826,7,path)
    host.require(result==0 and not raw, 'Removal not acknowledged; no retry')
    result,handle = await session.rpc(4826,11,path)
    host.require(result==0 and len(handle)==4, 'Absence listing open failed')
    try:
        result,raw = await session.rpc(4826,13,handle)
        host.require(result==1 and not raw, 'Removed source still listed')
    finally:
        result,raw = await session.rpc(4826,12,handle)
        host.require(result==0 and not raw, 'Absence listing close failed')
    record.setdefault('removed_verified',[]).append(name)
    persist()


async def execute(record):
    expected = contents()
    persist = lambda: (ROOT/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    runner = host.adapter()
    kernel = runner.make_kernel(record)
    device = await access.BleakScanner.find_device_by_address(access.startup.ADDRESS,timeout=10)
    host.require(device is not None, 'Expected mower unavailable')
    async with access.BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session = SourceSession(client,expected)
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status('Main',40,queries=access.startup.QUERIES)
            access.startup.admit(session.report['queries'])
            await kernel.fresh_status(session,record)
            host.require(await session.service(4664,0)==b'\0', 'Public login required')
            await kernel.fingerprint_image(session,runner.bundle('diagnostic')['before'],record,'baseline_blocks',persist)
            record['volume_before'] = await volume(session)
            await verify_files(session,expected,record)
            verified_sources(record,expected)
            await kernel.fresh_status(session,record)
            session.removal_armed = True
            for name in expected:
                await remove_once(session,name,record,persist)
            await asyncio.sleep(5)
            record['volume_after'] = await volume(session)
            host.require(await session.service(4664,0)==b'\0', 'Public cleanup must end unauthenticated')
            record.update(status='FOUR_OBSOLETE_ARCHIVED_SOURCES_REMOVED_VERIFIED',final_login_level=0)
        finally:
            await access.startup.close(client,session,record)
            persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    args = parser.parse_args(argv)
    if not args.execute:
        print('OFFLINE_KNOWN_OBSOLETE_SOURCE_RETIREMENT_NO_ACTION')
        return 0
    host.require(Path(sys.executable).resolve()==host.PYTHON.resolve(), 'Fixed BLE interpreter required')
    with host.NativeOperationGate(threading.Lock(),host.ReadOnlyJobs(host.APP_PRIVATE/'observations.sqlite3'),host.APP_PRIVATE/'native-activity.lock'):
        host.preparation()
        witness = ownership()
        ROOT.mkdir(exist_ok=False)
        record = dict(status='KNOWN_OBSOLETE_SOURCE_RETIREMENT_PENDING',owner_witness=witness,
                      source_sha256=host.sha(Path(__file__).read_bytes()),started_at=datetime.now(timezone.utc).isoformat(),
                      firmware_actions=0,service_authentication_attempts=0,settings_writes=0,operator_pin_requests_sent=0)
        try:
            asyncio.run(asyncio.wait_for(execute(record),timeout=360))
            code = 0
        except Exception as error:
            record.update(status='OBSOLETE_SOURCE_RETIREMENT_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error))
            code = 1
        (ROOT/'result.json').write_text(json.dumps(record,indent=2)+'\n')
        print({k:record.get(k) for k in ('status','removed_verified','volume_before','volume_after','error')})
        return code


if __name__=='__main__':
    raise SystemExit(main())
