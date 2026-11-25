"""Upload/read back the exact signed inert RAM package; do not stage or run it.

The Wi-Fi connection is owner-PIN triggered; the existing helper restores the
vendor endpoint. Only the two prepared, initially absent package paths may be
created. No installer, reset, memory or motor operation is exposed on TCP.
"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from ble_service_read import service_key
import wifi_transport_capture as capture
from wifi_file_probe import Wire, absent, require

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / 'private/owner-updater-20261024'
IMAGE_SHA = 'e596b2418cf3bd6f458d2107cbbbcae581d1b81496c8f17a1fcba136d85c7d29'
PAYLOAD_SHA = '46bc3f00a3888ff8d8d898560f8af7ba9a14aa10b25515275cfe40e3411763cf'
SIGNATURE_SHA = 'e8d0b275c67d33ed66149584e3883d2ddb7856b31dc9bf14fef83e1c7eb4762f'
PUBLIC_SHA = '5747bb2fcb566f516684877bfc72d8a2a209936cb353862942ea0699739d0290'
PAYLOAD_NAME = 'cxu-2e1aa1ca0be4fbf2.bin'
SIGNATURE_NAME = PAYLOAD_NAME[:-4] + '.sig'
UPLOAD_SOURCES = ('owner_inert_upload.py', 'test_owner_inert_upload.py', 'wifi_transport_capture.py',
    'wifi_file_probe.py', 'wifi_link_probe.py', 'local_pin_form.py', 'allow_wifi_transport.ps1',
    'ble_tls_trust_test.py', 'ble_operator_check.py', 'ble_service_read.py', 'ble_status.py')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def approved_install(record):
    require(record.get('status') == 'OWNER_AUTH_CANDIDATE_INSTALLED_SCREEN_CHECK_PENDING'
            and record.get('native_exit_code') == 0 and record.get('owner_screen_normal') is True,
            'Accepted owner-auth installation and owner screen check required')
    require(all(record.get('verified_readbacks', {}).get(name) == IMAGE_SHA
                for name in ('candidate-before-boot.bin', 'candidate-after-boot.bin')),
            'Owner-auth full-image evidence differs')


def bundle():
    package = PRIVATE / 'inert-package'
    payload, signature = (package / PAYLOAD_NAME).read_bytes(), (package / SIGNATURE_NAME).read_bytes()
    public = (PRIVATE / 'auth-artifacts/owner-public-key.der').read_bytes()
    require(len(payload) == 135168 and digest(payload) == PAYLOAD_SHA
            and len(signature) == 256 and digest(signature) == SIGNATURE_SHA
            and digest(public) == PUBLIC_SHA, 'Exact qualified inert package required')
    serialization.load_der_public_key(public).verify(signature, payload, padding.PKCS1v15(), hashes.SHA256())
    return {PAYLOAD_NAME: payload, SIGNATURE_NAME: signature}


def transfer_one(rpc, name, content, chunk_size, report):
    require(name in (PAYLOAD_NAME, SIGNATURE_NAME), 'Path outside exact package')
    path, handle = name.encode('ascii'), None
    report.update(name=name, expected_bytes=len(content), expected_sha256=digest(content),
                  written_bytes=0, readback_bytes=0, closed=False)
    try:
        result, data = rpc(4826, 2, b'\0\0\1\1\1' + path + b'\0')
        require(result == 0 and len(data) == 4, 'Package-file create failed')
        handle = data
        for offset in range(0, len(content), chunk_size):
            part = content[offset:offset + chunk_size]
            result, data = rpc(4826, 5, handle + struct.pack('<I', len(part)) + part)
            require(result == 0 and data == struct.pack('<I', len(part)), 'Package write acknowledgement differs')
            report['written_bytes'] += len(part)
        closing, handle = handle, None  # Never replay a close whose reply was lost.
        result, data = rpc(4826, 3, closing)
        require(result == 0 and not data, 'Package write close failed')
        report['closed'] = False  # A lost read-open reply leaves its handle unknown.
        result, data = rpc(4826, 2, b'\0\1\0\0\0' + path + b'\0')
        require(result == 0 and len(data) == 4, 'Package read open failed')
        handle, received = data, bytearray()
        while len(received) < len(content):
            count = min(chunk_size, len(content) - len(received))
            result, data = rpc(4826, 4, handle + struct.pack('<I', count))
            require(result == 0 and len(data) == count + 4 and data[:4] == struct.pack('<I', count),
                    'Package read length differs')
            require(data[4:] == content[len(received):len(received) + count], 'Package readback differs')
            received.extend(data[4:]); report['readback_bytes'] = len(received)
        result, data = rpc(4826, 4, handle + struct.pack('<I', 1))
        require(result == 0 and data == bytes(4), 'Unexpected trailing package data')
        report.update(verified=True, readback_sha256=digest(received))
    finally:
        if handle is not None:
            result, data = rpc(4826, 3, handle)
            require(result == 0 and not data, 'Package file close failed')
            report['closed'] = True


def upload(rpc, files, report, cleanup_window):
    require(set(files) == {PAYLOAD_NAME, SIGNATURE_NAME}
            and digest(files[PAYLOAD_NAME]) == PAYLOAD_SHA
            and digest(files[SIGNATURE_NAME]) == SIGNATURE_SHA, 'Package contents differ')
    report.update(files=[], retained_files=[], installer_staged=False, reset_requested=False)
    for major, minor, data, expected in ((4826, 0, b'', b'\1'), (4826, 1, b'', b'\1\0\0\0\0')):
        result, body = rpc(major, minor, data)
        require(result == 0 and body == expected, 'Filesystem unavailable or volumes differ')
    result, data = rpc(4956, 0, b'\0')
    require(result == 0 and len(data) == 28, 'Capacity query failed')
    total, used, blocks, free_blocks, pages, deleted, retval = struct.unpack('<6Ii', data)
    require(retval == 0 and 0 < used <= total and total - used >= sum(map(len, files.values())) + 512 * 1024
            and free_blocks >= 4, 'Insufficient verified free capacity')
    result, data = rpc(4826, 26, b'')
    require(result == 0 and len(data) == 4, 'Link write limit unavailable')
    maximum = int.from_bytes(data, 'little')
    require(256 <= maximum <= 4096, 'Unexpected link write limit')
    report['chunk_size'] = chunk = min(1800, maximum)
    for name in files:
        absent(rpc, name.encode('ascii'))
    attempted = []
    try:
        for name, content in files.items():
            attempted.append(name)
            item = {}; report['files'].append(item)
            transfer_one(rpc, name, content, chunk, item)
        report['retained_files'] = list(files)
    except Exception:
        cleanup_window()
        errors = []
        for name in attempted:
            try:
                result, data = rpc(4826, 7, b'\0' + name.encode('ascii') + b'\0')
                require(result == 0 and not data, 'Partial-package removal failed')
                absent(rpc, name.encode('ascii'))
            except Exception as error:
                errors.append(name + ': ' + type(error).__name__ + ': ' + str(error))
        report.update(failure_cleanup_verified=not errors and all(x.get('closed') for x in report['files']),
                      failure_files_removed_verified=not errors, cleanup_errors=errors)
        raise


class PackageServer(capture.RawServer):
    def __init__(self, *args, files, **kwargs):
        super().__init__(*args, **kwargs)
        self.files = files

    def serve(self):
        report, wire = {'status': 'STARTING'}, None
        try:
            require(self.client_ip == '192.168.50.20', 'Observed mower IP required')
            with socket.socket() as listener:
                listener.bind((self.bind, self.port)); listener.listen(1); listener.settimeout(0.5)
                self.record(event='listening', address=self.bind, port=self.port)
                self.ready.set(); deadline = time.monotonic() + 120
                while True:
                    require(not self.stop.is_set() and time.monotonic() < deadline, 'No mower connection')
                    try:
                        conn, peer = listener.accept()
                    except socket.timeout:
                        continue
                    if peer[0] != self.client_ip:
                        conn.close(); continue
                    break
                with conn:
                    conn.settimeout(0.5)
                    self.record(event='tcp_connected', peer=peer[0])
                    wire = Wire(conn, self, time.monotonic() + 50)
                    wire.handshake()
                    self.record(event='signed_package_upload_started', bytes=sum(map(len, self.files.values())))
                    upload(wire.rpc, self.files, report, wire.begin_cleanup)
                    report['status'] = 'SIGNED_INERT_PACKAGE_UPLOAD_AND_READBACK_VERIFIED_NOT_STAGED'
                    self.record(event='signed_package_verified', files=report['retained_files'])
        except Exception as error:
            self.error = type(error).__name__ + ': ' + str(error)
            report.update(status='SIGNED_INERT_PACKAGE_UPLOAD_NOT_VERIFIED', error=self.error)
            self.record(event='probe_error', error=self.error)
        finally:
            if wire:
                report.update(requests=wire.requests, transmitted_bytes=wire.tx, received_bytes=wire.rx,
                              seconds=round(time.monotonic() - wire.started, 3), last_rpc=wire.last_rpc)
            capture.save(self.run / 'upload-result.json', report)
            self.ready.set(); self.record(event='server_stopped')


async def run_main(run, pin):
    run = run.resolve(strict=True)
    require(run.is_relative_to(PRIVATE.resolve()), 'Prepared private owner-updater run required')
    config = json.loads((run / 'test-config.json').read_text(encoding='utf-8-sig'))
    require(config.get('mode') == 'private-lan' and config.get('probe') == 'signed-inert-upload'
            and config.get('client_ip') == '192.168.50.20', 'Fixed signed-inert-upload configuration required')
    install_path = PRIVATE / 'live-20261025T014246308645Z-install/result.json'
    approved_install(json.loads(install_path.read_text()))
    plan = json.loads((PRIVATE / 'upload-preparation-plan.json').read_text())
    require(set(plan['sources']) == set(UPLOAD_SOURCES), 'Complete prepared upload source set required')
    for name, expected in plan['sources'].items():
        require(digest((ROOT / name).read_bytes()) == expected, 'Prepared upload source changed: ' + name)
    files = bundle()
    bind = capture.private_ipv4(config['bind']); port = config['port']
    require(isinstance(port, int) and 1024 <= port <= 65535, 'Invalid test port')
    firewall = json.loads((run / 'firewall-state.json').read_text(encoding='utf-8-sig'))
    require(firewall.get('phase') == 'ready' and not (run / 'stop-firewall').exists(), 'Scoped firewall not ready')
    require(not (run / 'mower-report.json').exists() and not (run / 'endpoint-rollback.json').exists(), 'New upload run required')
    target = bind.encode('ascii').ljust(100, b'\0') + struct.pack('<H', port)
    key = service_key(ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs')
    server = PackageServer(run, bind, port, config['client_ip'], files=files)
    worker = threading.Thread(target=server.serve); worker.start()
    await asyncio.to_thread(server.ready.wait, 10)
    try:
        require(server.ready.is_set() and not server.error, 'Upload listener did not start')
        await capture.connect_run(run, key, target, pin)
    except Exception as error:
        capture.save(run / 'test-error.json', {'error': type(error).__name__ + ': ' + str(error)})
        if (run / 'endpoint-rollback.json').exists() and not (run / 'rollback-status.json').exists():
            await capture.connect_run(run, key, target, restore_only=True)
    finally:
        server.stop.set(); await asyncio.to_thread(worker.join, 12)
        (run / 'stop-firewall').touch()


async def main(run, pin):
    run = run.resolve(strict=True)
    require(run.is_relative_to(PRIVATE.resolve()), 'Prepared private owner-updater run required')
    try:
        await run_main(run, pin)
    finally:
        if (run / 'firewall-state.json').exists():
            (run / 'stop-firewall').touch()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True); args = parser.parse_args()
    text = sys.stdin.readline().strip()
    if not re.fullmatch(r'[0-9]{4}', text):
        parser.error('Four-digit PIN required through local stdin')
    pin = int(text); del text
    asyncio.run(main(args.run, pin))
