"""Upload both fixed signed workers; never stage, reset or program firmware."""
import argparse
import asyncio
import json
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time
from bleak import BleakClient, BleakScanner
from ble_service_read import service_key
from ble_status import READ
from ble_tls_trust_test import TrustSession, ADDRESS
import wifi_transport_capture as capture
from wifi_file_probe import Wire, absent, require
import ram_worker_package as package

ROOT, PRIVATE = package.ROOT, package.PRIVATE

def files():
    return {name: data for mode in package.SPECS for name, data in package.bundle(mode)['files'].items()}

def transfer_one(rpc, name, content, chunk, report, verify_readback=True):
    require(name in files() and content == files()[name], 'Only fixed signed worker files allowed')
    handle = None
    report.update(name=name, sha256=package.sha(content), bytes=len(content), written=0, read=0, closed=False)
    try:
        result, handle = rpc(4826, 2, b'\0\0\1\1\1' + name.encode() + b'\0')
        require(result == 0 and len(handle) == 4, 'Create failed')
        for offset in range(0, len(content), chunk):
            part = content[offset:offset + chunk]
            result, body = rpc(4826, 5, handle + struct.pack('<I', len(part)) + part)
            require(result == 0 and body == struct.pack('<I', len(part)), 'Write acknowledgement differs; no retry')
            report['written'] += len(part)
        closing, handle = handle, None
        result, body = rpc(4826, 3, closing)
        require(result == 0 and not body, 'Write close failed; no replay')
        report['closed'] = True
        if not verify_readback:
            return
        report['closed'] = False
        result, handle = rpc(4826, 2, b'\0\1\0\0\0' + name.encode() + b'\0')
        require(result == 0 and len(handle) == 4, 'Read open failed')
        while report['read'] < len(content):
            offset = report['read']; count = min(chunk, len(content) - offset)
            result, body = rpc(4826, 4, handle + struct.pack('<I', count))
            require(result == 0 and body == struct.pack('<I', count) + content[offset:offset+count], 'Readback differs')
            report['read'] += count
        result, body = rpc(4826, 4, handle + struct.pack('<I', 1))
        require(result == 0 and body == bytes(4), 'Trailing bytes differ')
        report['verified'] = True
    finally:
        if handle is not None and len(handle) == 4:
            closing, handle = handle, None
            result, body = rpc(4826, 3, closing)
            require(result == 0 and not body, 'Read/cleanup close failed; no replay')
            report['closed'] = True

def upload(rpc, contents, report, cleanup_window, verify_readback=True):
    require(any(contents == candidate for candidate in [files(), *[package.bundle(m)['files'] for m in package.SPECS]]),
            'Only the fixed signed worker files are allowed')
    report.update(files=[], retained_files=[], installer_staged=False, reset_requested=False)
    for minor, expected in ((0, b'\1'), (1, b'\1\0\0\0\0')):
        result, body = rpc(4826, minor, b'')
        require(result == 0 and body == expected, 'Filesystem/volume differs')
    result, body = rpc(4956, 0, b'\0')
    require(result == 0 and len(body) == 28, 'Capacity unavailable')
    total, used, blocks, free, pages, deleted, retval = struct.unpack('<6Ii', body)
    require(retval == 0 and 0 < used <= total and total-used >= sum(map(len, contents.values())) + 512*1024 and free >= 4,
            'Insufficient verified filesystem capacity')
    result, body = rpc(4826, 26, b'')
    require(result == 0 and len(body) == 4 and 256 <= int.from_bytes(body, 'little') <= 4096, 'Write limit differs')
    chunk = min(1800, int.from_bytes(body, 'little'))
    for name in contents: absent(rpc, name.encode())
    attempted = []
    try:
        for name, content in contents.items():
            attempted.append(name); item = {}; report['files'].append(item)
            transfer_one(rpc, name, content, chunk, item, verify_readback=verify_readback)
        report['retained_files'] = list(contents)
    except Exception:
        cleanup_window(); errors = []
        for name in attempted:
            try:
                result, body = rpc(4826, 7, b'\0' + name.encode() + b'\0')
                require(result == 0 and not body, 'Partial file removal failed')
                absent(rpc, name.encode())
            except Exception as error: errors.append(name + ': ' + str(error))
        report.update(cleanup_errors=errors, failure_files_removed_verified=not errors)
        raise

class WorkerServer(capture.RawServer):
    def serve(self):
        report = {'status': 'STARTING', 'files': [], 'retained_files': [], 'rounds': [],
                  'installer_staged': False, 'reset_requested': False}
        try:
            with socket.socket() as listener:
                listener.bind((self.bind, self.port)); listener.listen(1); listener.settimeout(.5)
                self.ready.set()
                for index, mode in enumerate(package.SPECS):
                    deadline = time.monotonic() + 120
                    while True:
                        require(not self.stop.is_set() and time.monotonic() < deadline, 'No mower connection')
                        try: conn, peer = listener.accept()
                        except socket.timeout: continue
                        if peer[0] != self.client_ip: conn.close(); continue
                        break
                    item = {'mode': mode}; report['rounds'].append(item)
                    self.round_started[index].set()
                    with conn:
                        conn.settimeout(.5)
                        wire = Wire(conn, self, time.monotonic()+45); wire.handshake()
                        # A live260KiB write+read was interrupted after61.7s.
                        # Each new session writes just one package+signature;
                        # a separate complete BLE readback gates any staging.
                        upload(wire.rpc, package.bundle(mode)['files'], item, wire.begin_cleanup, verify_readback=False)
                        item.update(seconds=round(time.monotonic()-wire.started,3), requests=wire.requests,
                                    tx=wire.tx,rx=wire.rx,last_rpc=wire.last_rpc)
                        report['files'].extend(item['files']); report['retained_files'].extend(item['retained_files'])
                    self.round_finished[index].set()
                report['status'] = 'BOTH_SIGNED_WORKERS_WIFI_UPLOAD_BLE_READBACK_PENDING'
        except Exception as error:
            self.error = type(error).__name__ + ': ' + str(error)
            report.update(status='WORKER_UPLOAD_NOT_VERIFIED', error=self.error)
        finally:
            capture.save(self.run/'upload-result.json', report)
            self.ready.set(); self.finished.set()

class WorkerConnection(TrustSession):
    async def check(self, pin):
        require(self.report['queries'][0].get('text') == '40.16_Main-App-P21NA_112.3', 'Unexpected target')
        counts = await self.request(4664, 22)
        require(len(counts) == 16 and struct.unpack('<4I', counts)[3] > 0, 'No safe PIN attempt')
        try:
            self.report['pin_submitted_once'] = True
            await self.request(4664, 4, struct.pack('<H', pin), secret=True)
            require(await self.request(4664, 0) in (b'\1', b'\3'), 'Operator/advanced login required')
            require(await self.request(5296, 31) == b'\0' and await self.request(5296, 38) == b'\0', 'Auto apply must be off')
            self.report['checks_sent'] = 0
            for index in range(2):
                # A native reconnect may already be serving the next round.
                # Otherwise wait for idle before exactly one new check.
                if not self.server.round_started[index].is_set():
                    for _ in range(20):
                        if self.server.round_started[index].is_set(): break
                        state = await self.request(5296, 6)
                        connection = await self.request(5296, 7)
                        if state == b'\1' and connection == b'\0': break
                        await asyncio.sleep(.5)
                    if not self.server.round_started[index].is_set():
                        require(state == b'\1' and connection == b'\0', 'Previous FOTA connection did not return to idle')
                        require(await self.request(4664, 0) in (b'\1',b'\3'), 'Operator session expired; no PIN retry')
                        self.report['checks_sent'] += 1
                        await self.request(5296, 8)
                for _ in range(30):
                    if self.server.round_finished[index].is_set() or self.server.finished.is_set(): break
                    await asyncio.sleep(5)
                    await self.request(5296, 6)
                require(self.server.round_finished[index].is_set() and not self.server.error, 'Short upload round failed')
        finally:
            await self.request(4664, 15)

async def connect(run, target, server, pin=None, restore_only=False):
    device = await BleakScanner.find_device_by_address(ADDRESS, timeout=10)
    require(device is not None, 'Mower not found')
    async with BleakClient(device, timeout=15, pair=False) as client:
        session = WorkerConnection(client); session.target = target; session.server = server
        await client.start_notify(READ, session.receive)
        key = service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs')
        try:
            await asyncio.sleep(5)
            await session.read_status(queries=(('node_version', 96, 0), ('battery', 4106, 20)))
            require(session.report['queries'][0].get('text') == '40.16_Main-App-P21NA_112.3', 'Unexpected target')
            if restore_only: await session.restore(key, run)
            else:
                require(session.report['queries'][1].get('value', 0) >= 20, 'Battery below20%; no connection change')
                from ram_flash_host import keep_awake
                await keep_awake(session)
                await session.experiment(key, pin, run)
        finally:
            await session.close_link(); await client.stop_notify(READ)
            capture.save(run/('restore-report.json' if restore_only else 'mower-report.json'),
                         {k:v for k,v in session.report.items() if k not in ('sent_packets','received_chunks')})

async def main(run, pin):
    package.validate_preparation(); run = run.resolve(strict=True)
    require(run.is_relative_to(PRIVATE.resolve()), 'Private run required')
    config = json.loads((run/'test-config.json').read_text(encoding='utf-8-sig'))
    require(config['mode'] == 'private-lan' and config['probe'] == 'signed-flash-workers'
            and config['client_ip'] == '192.168.50.20', 'Fixed worker upload required')
    bind = capture.private_ipv4(config['bind']); port = config['port']
    require(isinstance(port, int) and 1024 <= port <= 65535, 'Invalid test port')
    require(not (run/'mower-report.json').exists() and not (run/'endpoint-rollback.json').exists(), 'New run required')
    firewall = json.loads((run/'firewall-state.json').read_text(encoding='utf-8-sig'))
    require(firewall.get('phase') == 'ready' and not (run/'stop-firewall').exists(), 'Firewall not ready')
    server = WorkerServer(run, bind, port, config['client_ip']); server.finished = threading.Event()
    server.round_started = [threading.Event(), threading.Event()]
    server.round_finished = [threading.Event(), threading.Event()]
    target = bind.encode().ljust(100, b'\0') + struct.pack('<H', port)
    thread = threading.Thread(target=server.serve); thread.start()
    await asyncio.to_thread(server.ready.wait, 10)
    try:
        require(server.ready.is_set() and not server.error, 'Listener not ready')
        await connect(run, target, server, pin)
        require(not server.error and server.finished.is_set(), 'Wi-Fi upload incomplete')
        # Independent complete bytes, not write acknowledgements, qualify the
        # files. Both wireless transports are used; no firmware action here.
        from ram_flash_host import WorkerSession, preflight
        from owner_inert_stage import verify_files
        device = await BleakScanner.find_device_by_address(ADDRESS, timeout=10)
        require(device is not None, 'Mower not found for independent readback')
        async with BleakClient(device, timeout=15, pair=False) as client:
            spec = package.bundle('diagnostic'); spec['files'] = files()
            session = WorkerSession(client, spec); await client.start_notify(READ,session.receive)
            report = json.loads((run/'upload-result.json').read_text())
            try:
                await asyncio.sleep(5); await preflight(session,report)
                await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                await verify_files(session,files(),report)
                report.update(status='BOTH_SIGNED_WORKERS_WIFI_UPLOAD_AND_BLE_READBACK_VERIFIED_NOT_STAGED',readback_transport='Bluetooth')
            finally:
                try:
                    await session.service(4664,15)
                    report['readback_final_login_level'] = (await session.service(4664,0)).hex()
                finally:
                    await session.close_link(); await client.stop_notify(READ)
                    capture.save(run/'upload-result.json',report)
    except Exception as error:
        capture.save(run/'test-error.json', {'error': str(error)})
        if (run/'endpoint-rollback.json').exists() and not (run/'rollback-status.json').exists():
            await connect(run, target, server, restore_only=True)
    finally:
        server.stop.set(); await asyncio.to_thread(thread.join, 12); (run/'stop-firewall').touch()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--run', type=Path, required=True)
    args = parser.parse_args(); text = sys.stdin.readline().strip()
    require(re.fullmatch(r'[0-9]{4}', text) is not None, 'Four-digit PIN required through stdin')
    pin = int(text); del text
    asyncio.run(main(args.run, pin))
