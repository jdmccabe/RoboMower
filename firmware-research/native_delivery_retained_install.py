"""Install the fixed signed release after its four files were fully verified.

The original qualified owner installer is reused in verify-only file mode:
it reads all retained bytes again, uses one normal Operator login, stages once,
activates once, verifies the complete image and retires its owned installer.
No vendor credential, extra encryption, file creation or motion command.
Default is offline; a fresh private directory is mandatory for each live run.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import threading
import time

import native_delivery_install as install
from ble_status import READ,WRITE
from native_delivery_ble_complete import flow_control
from record_json import save

ROOT,PRIVATE,owner,package = install.ROOT,install.PRIVATE,install.owner,install.package
RECEIPT = PRIVATE/'ble-completion/session-01/result.json'


def receipt(item):
    document = json.loads(RECEIPT.read_bytes())
    owner.require(document['status'] == 'SIGNED_LOGGING_AND_RESTORE_FILES_BLE_BYTE_VERIFIED_NOT_STAGED'
                  and document['release_sha256'] == item['release_sha256']
                  and document['link_close_verified'] and len(document['blocks']) == 128
                  and document['pin_requests'] == document['stage_requests'] == document['cycle_requests'] == 0,
                  'Complete closed signed-file receipt is required before activation preparation.')
    report = document['transfer']
    expected = {name:(len(raw),sha256(raw).hexdigest()) for name,raw in item['files'].items()}
    actual = {row['name']:(row['bytes'],row['sha256']) for row in report['files']}
    owner.require(actual == expected and len(report['files']) == 4 and not report['failed']
                  and not report['known_open_files'] and not report['known_open_listings']
                  and not report['uncertain_opens'] and not report['uncertain_closes']
                  and all(row['verified'] and row['closed'] and row['readback_bytes'] == row['bytes']
                          for row in report['files']), 'Both complete signed pairs must have matched through EOF.')
    return sha256(RECEIPT.read_bytes()).hexdigest()


class RetainedSession(install.InstallSession):
    def __init__(self,client,item,flow):
        super().__init__(client,item,verify_only=True)
        self.flow = flow

    async def exchange(self,request,predicate):
        owner.require(not(len(request) >= 20 and request[8] == 1 and
                          tuple(struct.unpack_from('<HH',request,12)) == (4664,4)),
                      'The owner PIN must use the existing redacted exchange.')
        request = self.prepare_request(request)
        linked = request[8] == 1 and len(request) >= 20
        op = tuple(struct.unpack_from('<HH',request,12)) if linked else None
        row = dict(operation=list(op) if op else None,frame_bytes=len(request),
                   transaction_id=request[11] if linked else None,payload='NOT_RETAINED',acknowledged=False)
        self.report['sent_packets'].append(row)
        started = time.monotonic()
        async with asyncio.timeout(90 if op == install.STAGE else 60 if op in install.FS else 12):
            for offset in range(0,len(request),17):
                await self.client.write_gatt_char(WRITE,request[offset:offset+17],response=self.flow['response'])
                if self.flow['fragment_delay_seconds']: await asyncio.sleep(self.flow['fragment_delay_seconds'])
            while True:
                response = await self.queue.get()
                if self.response_matches(request,response,predicate):
                    row.update(acknowledged=True,elapsed_ms=round((time.monotonic()-started)*1000,3))
                    return response


async def capture(run,record,item,pin):
    persist = lambda:save(run/'result.json',record)
    record['hardware_contacted'] = True; persist()
    device = install.BLEDevice(owner.ADDRESS,'AM440 iQ',None)
    async with install.BleakClient(device,timeout=12,pair=False,
                                  winrt={'use_cached_services':False,'address_type':'public'}) as client:
        characteristic = client.services.get_characteristic(WRITE)
        owner.require(characteristic is not None,'Fixed mower write characteristic is missing.')
        record['flow_control'] = flow_control(characteristic.properties)
        session = RetainedSession(client,item,record['flow_control'])
        record['transport'] = session.report
        await client.start_notify(READ,session.receive)
        try:
            await asyncio.sleep(5)
            await install.program(session,item,run,record,pin,persist)
        finally:
            pin = None
            record.update(pin_submitted_once=session.login_attempted,stage_request_prepared=session.stage_sent,
                          cycle_request_prepared=session.cycle_sent,transfer=session.files.report())
            if client.is_connected and not record['cycle_may_have_been_sent']:
                if session.login_attempted:
                    try:
                        owner.require(await session.rpc((4664,15)) == b'' and await session.rpc((4664,0)) == b'\0',
                                      'Ordinary owner logout was not confirmed.')
                        record['logout_verified'] = True
                    except Exception as error: record['logout_error_type'] = type(error).__name__
                await session.close_link()
                record['link_close_verified'] = 'close_link_response' in session.report
            if client.is_connected:
                try: await client.stop_notify(READ)
                except Exception: pass
            persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--preflight',action='store_true')
    action.add_argument('--execute',action='store_true')
    parser.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic')
    parser.add_argument('--run',type=Path)
    args = parser.parse_args(); install.audit(); item = package.bundle(args.mode)
    if not args.execute and not args.preflight:
        print('OFFLINE_RETAINED_OWNER_INSTALLER_NO_HARDWARE'); return 0
    proof = receipt(item)
    run = args.run.resolve() if args.run else None
    owner.require(run is not None and run.is_relative_to((PRIVATE/'retained-execution').resolve()) and not run.exists(),
                  'A new private retained-installation directory is required.')
    pin = owner.parse_pin(sys.stdin.readline(32).rstrip('\r\n')) if args.execute else None
    run.mkdir(parents=True)
    record = dict(status='RETAINED_OWNER_LOGGING_INSTALL_PENDING',phase='native_lease',mode=args.mode,
                  started_at=install.now(),hardware_contacted=False,before_sha256=item['before_sha256'],
                  after_sha256=item['after_sha256'],release_sha256=item['release_sha256'],receipt_sha256=proof,
                  source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),vendor_credentials_used=False,
                  encryption_added=False,motion_requests=0,settings_requests=0,stage_may_have_been_sent=False,
                  cycle_may_have_been_sent=False,retirement_may_have_been_sent=False)
    save(run/'result.json',record)
    try:
        with owner.NativeOperationGate(threading.Lock(),owner.ReadOnlyJobs(owner.APP_PRIVATE/'observations.sqlite3'),
                                       owner.APP_PRIVATE/'native-activity.lock'):
            asyncio.run(asyncio.wait_for(capture(run,record,item,pin),1500))
            pin = None
            if record['cycle_may_have_been_sent']:
                asyncio.run(asyncio.wait_for(install.observe(run,record,item),240))
    except Exception as error:
        record.update(status='RETAINED_OWNER_LOGGING_STOPPED_REVIEW_NO_REPLAY',error_type=type(error).__name__)
        if isinstance(error,(RuntimeError,ValueError)): record['error_message'] = str(error)[:180]
    finally:
        pin = None; record['finished_at'] = install.now(); save(run/'result.json',record)
    print(json.dumps(dict(status=record['status'],result=str(run/'result.json'))))
    return int(record['status'] not in ('OWNER_LOGGING_PUBLIC_PREFLIGHT_VERIFIED_NOT_SENT',
                                       'OWNER_LOGGING_IMAGE_VERIFIED_SCREEN_AND_FIELD_CHECKS_PENDING'))


if __name__ == '__main__': raise SystemExit(main())
