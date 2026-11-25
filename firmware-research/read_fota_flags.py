"""Read four exact cached FOTA bytes, preserving native validity failures.

Requires the owned, retired diagnostic and fingerprints its full image twice.
One Service login; no settings/endpoint write, FOTA check, PIN, stage or motion.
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
from ble_status import Session as WireSession, READ, frame
from ble_service_read import service_key
from stock_wifi_service_connection import ConnectionSession, PrivatePackets
import no_keypad_startup as access

require = host.require
ZERO = {(96,0), (4698,10), (4106,20), (4586,2), (4586,6), (5000,25),
        (4736,1), (4674,1), (4674,2)} | {(5296,n) for n in (6,7,31,38)} | {
        (4664,n) for n in (0,8,12,15,22)}
FINGERPRINTS = frozenset(b'\1\1\0cxu-fw-sha256-'+f'{offset:06x}'.encode()+b'\0'
                         for offset in range(0,0x200000,0x4000))


def audit(operation, data):
    allowed = (operation in ZERO and not data
               or operation == (4664,10) and data == b'\2'
               or operation == (4664,11) and len(data) == 256
               or operation == (5826,1) and data in FINGERPRINTS
               or operation == host.patch.OPERATION and data in host.patch.READ_ARGUMENTS)
    require(allowed, 'Outside exact four-byte read/auth/fingerprint scope')


class ReadSession(access.Session):
    def __init__(self, client):
        super().__init__(client)
        self.auth_started = self.authenticating = False
        self.counts = {}
        for name in ('sent_packets', 'received_chunks'):
            self.report[name] = PrivatePackets(self)

    def prepare_request(self, packet):
        if packet[8] == 1:
            require(len(packet) >= 20 and packet[10] == 0, 'Native read frame required')
            operation, data = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            require(len(data) == int.from_bytes(packet[16:18], 'little'), 'Native request length differs')
            audit(operation, data)
            key = (operation, data if operation == host.patch.OPERATION else b'')
            if operation in ((4664,10), (4664,11), (4664,15), host.patch.OPERATION):
                require(self.counts.get(key,0) == 0, 'One-shot read/auth request cannot be replayed')
            self.counts[key] = self.counts.get(key,0)+1
            require(sum(self.counts.values()) <= 400, 'Four-byte capture RPC budget exceeded')
        else:
            require(packet[10:11] in (b'\x14',b'\x08',b'\x02'), 'Only native link setup/close permitted')
        return WireSession.prepare_request(self, packet)

    async def request(self, *args, **kwargs):
        raise RuntimeError('Operator/PIN helper disabled')

    check = request
    authenticate_service = ConnectionSession.authenticate_service


def decode(result, raw):
    if result == 1:
        require(not raw, 'Invalid-cache reply must contain no bytes')
        return {'valid':False, 'value':None, 'native_result':1}
    require(result == 0 and len(raw) == 40 and not any(raw[1:]),
            'Native one-byte settings result/width/padding differs')
    return {'valid':True, 'value':raw[0], 'native_result':0}


async def read_flags(get, record, persist):
    for offset in host.patch.OFFSETS:
        payload = struct.pack('<III',600,offset,1)
        audit(host.patch.OPERATION,payload)
        result, raw = await get(host.patch.OPERATION,payload)
        row = dict(offset=offset, width=1, result=result, payload_hex=raw.hex())
        record['settings_reads'].append(row)
        persist()
        row['decoded'] = decode(result,raw)
        persist()


async def capture(run, record):
    runner = host.adapter()
    spec, kernel = runner.bundle('diagnostic',signed=True), runner.make_kernel(record)
    persist = lambda: runner.save(run/'result.json',record)
    async with access.BleakClient(access.BLEDevice(access.startup.ADDRESS,'AM440 iQ',None), timeout=12,
                                 pair=False, winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session = ReadSession(client)
        await client.start_notify(READ,session.receive)
        primary = None
        try:
            async with asyncio.timeout(180):
                await asyncio.sleep(5)
                await session.read_status('Main',40,queries=access.startup.QUERIES)
                access.startup.admit(session.report['queries'])
                record['initial_queries'] = session.report['queries']
                await kernel.fresh_status(session,record)
                require(record['live_queries'][2]['value'] >= 25, 'Owner25% minimum required')
                await kernel.fingerprint_image(session,spec['target'],record,'before_blocks',persist)
                record['service_authentication_started'] = True
                persist()
                await session.authenticate_service(service_key(host.ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                require(await session.service(4664,0) == b'\2', 'Exact Service login required')
                await kernel.fresh_status(session,record)

                async def get(operation,payload):
                    audit(operation,payload)
                    packet = frame(session.channel,b'\0\xaf'+struct.pack('<HHH',*operation,len(payload))+payload)
                    response = await session.exchange(packet,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*operation))
                    require(len(response)==int.from_bytes(response[17:19],'little')+21, 'Native reply length differs')
                    return response[16],response[19:-2]

                await read_flags(get,record,persist)
                await kernel.fresh_status(session,record)
                await kernel.fingerprint_image(session,spec['target'],record,'after_blocks',persist)
                record['status'] = 'FOUR_NATIVE_FOTA_CACHE_VALIDITY_RESULTS_CAPTURED'
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                level = await session.service(4664,0)
                require(level in (b'\0',b'\2'), 'Unexpected final authorization')
                if level == b'\2':
                    require(record.get('service_authentication_started'), 'Unowned Service login')
                    await session.service(4664,15)
                require(await session.service(4664,0) == b'\0', 'Final logout failed')
                record['final_login_level'] = 0
            except Exception as error:
                record['logout_error'] = type(error).__name__+': '+str(error)
                if primary is None:
                    raise
            finally:
                record['rpc_counts'] = {str(k):v for k,v in session.counts.items()}
                await access.startup.close(client,session,record)
                persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture',action='store_true')
    for flag in ('owner-ready','assembled-safe-space','pico-detached'):
        parser.add_argument('--'+flag,action='store_true')
    args = parser.parse_args(argv)
    if not args.capture:
        print('OFFLINE_FOUR_BYTE_NATIVE_READER_NO_HARDWARE')
        return 0
    require(args.owner_ready and args.assembled_safe_space and args.pico_detached, 'Current detached safe-space readiness required')
    require(Path(sys.executable).resolve() == host.PYTHON.resolve(), 'Fixed BLE interpreter required')
    with host.NativeOperationGate(threading.Lock(),host.ReadOnlyJobs(host.APP_PRIVATE/'observations.sqlite3'),host.APP_PRIVATE/'native-activity.lock'):
        host.preparation()
        kernel = host.adapter().make_kernel({})
        kernel.no_debugger()
        kernel.startup.pico_absent()
        kernel.require_diagnostic('detached')
        run = host.PRIVATE/('four-byte-read-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        host.frozen.frozen.durable_claim(host.PRIVATE/'four-byte-read-attempt.json',
                                         {'run':str(run),'plan_sha256':host.sha(host.PLAN.read_bytes())})
        record = dict(status='FOUR_BYTE_READ_PENDING',settings_reads=[],operator_pin_requests_sent=0,
                      plan_sha256=host.sha(host.PLAN.read_bytes()))
        try:
            asyncio.run(capture(run,record))
            code = 0
        except Exception as error:
            record.update(status='FOUR_BYTE_READ_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error))
            code = 1
        host.adapter().save(run/'result.json',record)
        print(record['status'],flush=True)
        print('RUN_DIRECTORY='+str(run),flush=True)
        return code


if __name__ == '__main__':
    raise SystemExit(main())
