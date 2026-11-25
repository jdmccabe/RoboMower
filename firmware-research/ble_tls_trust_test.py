"""Bounded owner-mower TLS trust test with saved endpoint and verified rollback.

No firmware, flash, motion, reset, trust-store or automatic-install writes.
PIN comes only from stdin. The local server never forwards requests.
"""
import argparse
import asyncio
import ipaddress
import json
import re
import socket
import ssl
import struct
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bleak import BleakClient, BleakScanner
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from ble_operator_check import OperatorSession
from ble_service_read import service_key
from ble_status import READ, frame

ROOT = Path(__file__).resolve().parent
ORIGINAL = b'fota.husqvarna.net'.ljust(100, b'\0') + struct.pack('<H', 443)
TARGET = b'192.168.51.1'.ljust(100, b'\0') + struct.pack('<H', 8443)
ADDRESS = '02:00:00:00:00:01'


def save(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2), encoding='utf-8')
    temporary.replace(path)


class TrustServer:
    def __init__(self, run, client_ip, bind='192.168.51.1', port=8443):
        self.run, self.client_ip, self.bind, self.port = run, client_ip, bind, port
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.events = []
        self.error = None

    def record(self, **event):
        self.events.append(dict(utc=datetime.now(timezone.utc).isoformat(), **event))
        save(self.run / 'tls-events.json', self.events)

    def serve(self):
        try:
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Mower local diagnostic')])
            now = datetime.now(timezone.utc)
            cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                    .public_key(key.public_key()).serial_number(x509.random_serial_number())
                    .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=2))
                    .add_extension(x509.SubjectAlternativeName([
                        x509.IPAddress(ipaddress.ip_address(self.bind)),
                        x509.DNSName('fota.husqvarna.net')]), critical=False)
                    .sign(key, hashes.SHA256()))
            key_path, cert_path = self.run / 'test-key.pem', self.run / 'test-cert.pem'
            key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(cert_path, key_path)
            # The generated test key is now loaded; do not retain it on disk.
            key_path.unlink()
            with socket.socket() as listener:
                listener.bind((self.bind, self.port))
                listener.listen(3)
                listener.settimeout(1)
                self.port = listener.getsockname()[1]
                self.record(event='listening', address=self.bind, port=self.port,
                            certificate_sha256=cert.fingerprint(hashes.SHA256()).hex())
                self.ready.set()
                deadline = time.monotonic() + 150
                attempts = 0
                while not self.stop.is_set() and time.monotonic() < deadline and attempts < 5:
                    try:
                        conn, peer = listener.accept()
                    except socket.timeout:
                        continue
                    with conn:
                        if peer[0] != self.client_ip:
                            continue
                        attempts += 1
                        self.record(event='tcp_connected', peer=peer[0])
                        conn.settimeout(12)
                        try:
                            with context.wrap_socket(conn, server_side=True) as tls:
                                self.record(event='tls_accepted', version=tls.version(), cipher=tls.cipher()[0])
                                request = tls.recv(65536)
                                if request:
                                    (self.run / f'request-{attempts}.bin').write_bytes(request)
                                self.record(event='application_bytes', count=len(request))
                                # Diagnostic failure response only; never advertise or supply an update.
                                if request.startswith((b'GET ', b'POST ', b'HEAD ', b'PUT ')):
                                    tls.sendall(b'HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
                        except (ssl.SSLError, OSError) as error:
                            self.record(event='tls_or_socket_error', error=str(error))
        except Exception as error:
            self.error = str(error)
            self.record(event='server_error', error=self.error)
            self.ready.set()
        finally:
            self.record(event='server_stopped')


class TrustSession(OperatorSession):
    target = TARGET
    async def service(self, major, minor, data=b''):
        if (major, minor) not in {(4664, 0), (4664, 10), (4664, 11), (4664, 15),
                                  (4664, 22), (5296, 4), (5296, 5), (5296, 7)}:
            raise ValueError('Outside TLS-test service allowlist')
        if (major, minor) == (5296, 4) and data not in (ORIGINAL, self.target):
            raise ValueError('Only the original endpoint and fixed local test endpoint are allowed')
        if (major, minor) == (4664, 10) and data != b'\x02':
            raise ValueError('Only service authentication is allowed')
        packet = frame(self.channel, b'\0\xaf' + struct.pack('<HHH', major, minor, len(data)) + data)
        response = await self.exchange(packet, lambda p: len(p) >= 21
            and p[4:8] == self.channel.to_bytes(4, 'little')
            and p[10:16] == b'\x01\xaf' + struct.pack('<HH', major, minor))
        if len(response) != int.from_bytes(response[17:19], 'little') + 21 or response[16] != 0:
            raise RuntimeError(f'Service operation {major}/{minor} failed: {response[16]}')
        return response[19:-2]

    async def authenticate_service(self, key):
        if await self.service(4664, 0) == b'\x02':
            return
        counts = await self.service(4664, 22)
        if len(counts) != 16 or struct.unpack('<IIII', counts)[1] == 0:
            raise RuntimeError('No safe service attempt available')
        challenge = await self.service(4664, 10, b'\x02')
        if len(challenge) != 36 or int.from_bytes(challenge[:4], 'little') != 2:
            raise RuntimeError('Unexpected service key request; no signature sent')
        signature = key.sign(challenge[4:], padding.PKCS1v15(), hashes.SHA256())
        if await self.service(4664, 11, signature) != b'\x01':
            raise RuntimeError('Service login failed; no retry')
        if await self.service(4664, 0) != b'\x02':
            raise RuntimeError('Service level not established')

    async def restore(self, key, run):
        await self.authenticate_service(key)
        host = await self.service(5296, 5)
        if host not in (ORIGINAL, self.target):
            raise RuntimeError('Endpoint changed unexpectedly; inspect before rollback')
        if host != ORIGINAL:
            await self.service(5296, 4, ORIGINAL)
        self.report['endpoint_restored'] = await self.service(5296, 5) == ORIGINAL
        if not self.report['endpoint_restored']:
            raise RuntimeError('Endpoint restoration verification failed')
        await self.service(4664, 15)
        self.report['final_login_level'] = (await self.service(4664, 0)).hex()
        save(run / 'rollback-status.json', {'restored': True, 'login_level': self.report['final_login_level']})

    async def experiment(self, key, pin, run):
        changed = False
        try:
            await self.authenticate_service(key)
            if await self.service(5296, 5) != ORIGINAL:
                raise RuntimeError('Original vendor endpoint differs; no redirect sent')
            if await self.service(5296, 7) != b'\0':
                raise RuntimeError('Existing FOTA connection is active; no redirect sent')
            if await self.request(5296, 31) != b'\0' or await self.request(5296, 38) != b'\0':
                raise RuntimeError('Automatic installation must be off')
            save(run / 'endpoint-rollback.json', {'original_hex': ORIGINAL.hex(), 'temporary_hex': self.target.hex()})
            changed = True  # A lost write acknowledgement also requires rollback.
            await self.service(5296, 4, self.target)
            if await self.service(5296, 5) != self.target:
                raise RuntimeError('Temporary endpoint readback mismatch')
            self.report['endpoint_redirected'] = True
            await self.service(4664, 15)
            await self.check(pin)
        finally:
            if changed:
                await self.restore(key, run)
            else:
                await self.service(4664, 15)


async def connect_run(key, run, pin=None, restore_only=False):
    device = await BleakScanner.find_device_by_address(ADDRESS, timeout=10)
    if device is None:
        raise RuntimeError('Mower not found')
    async with BleakClient(device, timeout=15, pair=False) as client:
        session = TrustSession(client)
        config = json.loads((run / 'test-config.json').read_text(encoding='utf-8-sig'))
        if config.get('mode') == 'quick-tunnel':
            host = config['hostname']
            if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com', host) or len(host) >= 100:
                raise ValueError('Unexpected tunnel hostname')
            session.target = host.encode('ascii').ljust(100, b'\0') + struct.pack('<H', 443)
        await client.start_notify(READ, session.receive)
        try:
            await asyncio.sleep(5)
            await session.read_status(queries=(('node_version', 96, 0),))
            if session.report['queries'][0].get('text') != '40.16_Main-App-P21NA_112.3':
                raise RuntimeError('Unexpected mower firmware')
            if restore_only:
                await session.restore(key, run)
            else:
                await session.experiment(key, pin, run)
        finally:
            await session.close_link()
            await client.stop_notify(READ)
            save(run / ('restore-report.json' if restore_only else 'mower-report.json'),
                 {k: v for k, v in session.report.items() if k not in ('sent_packets', 'received_chunks')})


async def main(args, pin):
    run = args.run.resolve(strict=True)
    if not run.is_relative_to((ROOT / 'private').resolve()):
        raise ValueError('Private run directory required')
    config = json.loads((run / 'test-config.json').read_text(encoding='utf-8-sig'))
    tunnel = config.get('mode') == 'quick-tunnel'
    if not tunnel:
        client_ip = ipaddress.ip_address(config['client_ip'])
        if client_ip not in ipaddress.ip_network('192.168.51.0/24') or client_ip.packed[-1] in (0, 1, 255):
            raise ValueError('Invalid mower IP')
    key = service_key(ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs')
    if args.restore_only:
        return await connect_run(key, run, restore_only=True)
    if tunnel:
        state = json.loads((run / 'tunnel-state.json').read_text())
        if state.get('phase') != 'ready' or not (run / 'route-verified').exists() or (run / 'stop-tunnel').exists():
            raise RuntimeError('Verified tunnel is not ready; no mower change sent')
    else:
        firewall = json.loads((run / 'firewall-state.json').read_text(encoding='utf-8-sig'))
        if firewall.get('phase') != 'ready' or (run / 'stop-firewall').exists():
            raise RuntimeError('Scoped firewall rule is not ready; no mower change sent')
    if (run / 'mower-report.json').exists() or (run / 'endpoint-rollback.json').exists():
        raise RuntimeError('New test run required')
    server = worker = None
    if not tunnel:
        server = TrustServer(run, str(client_ip))
        worker = threading.Thread(target=server.serve)
        worker.start()
        await asyncio.to_thread(server.ready.wait, 15)
    try:
        if server and (not server.ready.is_set() or server.error):
            raise RuntimeError('Local listener failed to start')
        if tunnel:
            (run / 'capture-armed').touch(exist_ok=False)
        await connect_run(key, run, pin)
    except Exception as error:
        save(run / 'test-error.json', {'error': str(error)})
        if (run / 'endpoint-rollback.json').exists() and not (run / 'rollback-status.json').exists():
            # One reconnect for restoration only; never repeat the PIN or update check.
            await connect_run(key, run, restore_only=True)
    finally:
        if server:
            server.stop.set()
            await asyncio.to_thread(worker.join, 15)
        if tunnel:
            (run / 'stop-tunnel').touch()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--restore-only', action='store_true')
    args = parser.parse_args()
    pin = None
    if not args.restore_only:
        value = sys.stdin.readline().strip()
        if not re.fullmatch(r'[0-9]{4}', value):
            parser.error('Four-digit PIN required via stdin')
        pin = int(value)
        del value
    asyncio.run(main(args, pin))
