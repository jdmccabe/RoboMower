"""Copy one verified closed collector file over one authenticated native LAN link."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from ble_service_read import service_key
from ble_status import READ, frame
from ble_tls_trust_test import ORIGINAL, TrustSession, save
import collector_split_trial as split
import no_keypad_startup as access
from wifi_file_probe import Wire
from wifi_transport_capture import RawServer, private_ipv4


ROOT, PRIVATE = split.original.ROOT, split.PRIVATE / 'wifi'
KEY_SOURCE = ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'
SUCCESS = 'SAVED_LOG_VERIFIED_OVER_SERVICE_AUTHENTICATED_WIFI'
require, sha = split.require, split.sha


def receipt(claim):
    attempt = json.loads(claim.read_bytes())
    run = Path(attempt['run']).resolve(strict=True)
    require(run.is_relative_to(split.PRIVATE.resolve()), 'Owned trial receipt required')
    return (run / 'result.json').read_bytes(), run


def witness():
    proof_path = ROOT.parent / 'docs/verification/native-collector-split-2026-11-05.json'
    proof = json.loads(proof_path.read_bytes())
    require(proof['status'] == 'TWO_FILES_VERIFIED_ACROSS_PC_DISCONNECT_AND_EXACT_RESTORE'
            and sha(split.PLAN.read_bytes()) == proof['plan_sha256'], 'Sealed historical recording evidence required')
    with split.twelve.profile_values(split.capture.PROFILE_VALUES):
        trial = split.make_trial()
        runner = trial.adapter()
        restored, restored_run = receipt(runner.claim('restore'))
        require(sha(restored) == proof['live']['restore']['result_sha256'], 'Owned restore receipt differs')
        result = json.loads(restored)
        spec = runner.make_kernel(result).owned(restored_run, result)
        require(spec['after_sha'] == split.original.BASE and result['stage_retirement_acknowledged']
                and result['full_image_verified_by_block_fingerprints'] and result['final_login_level'] == '00',
                'Verified exact baseline restore and empty stage required')
        settings = trial.settings_trial(runner)
        settings.verify_phase('rollback', trial.patch.recovery.prior_records())
    captured, captured_run = receipt(split.PRIVATE / 'capture-attempt.json')
    record = json.loads(captured)
    require(sha(captured) == proof['live']['acquisition']['result_sha256']
            and record['plan_sha256'] == proof['plan_sha256'] and record['status'] == split.capture.COMPLETE
            and trial.ready_for_cleanup(record), 'Verified two-file trial required')
    selected = record['first']
    raw = (captured_run / 'segment-1.cbor.gzip').read_bytes()
    require(selected['path'] == split.capture.paths[0] and len(raw) == selected['bytes']
            and sha(raw) == selected['sha256'] and split.capture.verify_segment(raw)['sha256'] == selected['sha256'],
            'Exact Bluetooth-verified saved log required')
    return dict(path=selected['path'], bytes=selected['bytes'], sha256=selected['sha256'], samples=selected['samples'],
                capture_sha256=sha(captured), restore_sha256=sha(restored))


class SavedWire(Wire):
    def rpc(self, major, minor, data):
        require(major == 4826 and minor in (2, 3, 4), 'Outside read-only file operations')
        if minor == 2:
            expected = b'\0\1\0\0\0' + split.capture.paths[0].encode('ascii') + b'\0'
            require(data == expected, 'Only the fixed existing file can be opened read-only')
        elif minor == 3:
            require(len(data) == 4, 'Unexpected file handle width')
        else:
            require(len(data) == 8 and 1 <= int.from_bytes(data[4:], 'little') <= 128, 'Invalid bounded file read')
        return super().rpc(major, minor, data)

    def identity(self, major, minor, data=b''):
        expected = {(4698, 10): b'', (4664, 0): b'', (4664, 22): b'', (4664, 10): b'\2', (4664, 15): b''}
        require(expected.get((major, minor)) == data or ((major, minor) == (4664, 11) and len(data) == 256),
                'Outside the identity and service-login operations')
        self.requests += 1
        require(self.requests < 30, 'Identity request budget exceeded')
        self.transaction = self.transaction % 255 + 1
        marker = bytes((1, self.transaction)) + struct.pack('<HH', major, minor)
        started = time.monotonic()
        self.send(frame(self.channel, b'\0' + marker[1:] + struct.pack('<H', len(data)) + data))
        while True:
            packet = self.receive(started + 5)
            body = packet[10:-2]
            if (int.from_bytes(packet[4:8], 'little') == self.channel and packet[8] == 1
                    and len(body) >= 9 and body[:6] == marker):
                require(len(body) == 9 + int.from_bytes(body[7:9], 'little'), 'Identity reply width differs')
                return body[6], body[9:]


def authenticate(wire, key, report):
    # The listener checks the peer address and the native handshake checks its
    # version. Check the serial before authenticating the PC to the mower.
    require(wire.identity(4698, 10) == (0, struct.pack('<I', 123456789)), 'LAN mower identity differs')
    report['expected_mower_identity_matched'] = True
    code, level = wire.identity(4664, 0)
    require(code == 0 and len(level) == 1 and level[0] in range(6), 'Unknown initial native link authorization')
    report['initial_lan_login_level'] = level[0]
    code, counts = wire.identity(4664, 22)
    require(code == 0 and len(counts) == 16 and struct.unpack('<4I', counts)[1] > 0, 'No safe service login attempt')
    code, challenge = wire.identity(4664, 10, b'\2')
    require(code == 0 and len(challenge) == 36 and challenge[:4] == struct.pack('<I', 2)
            and any(challenge[4:]), 'Native LAN service challenge differs')
    signature = key.sign(challenge[4:], padding.PKCS1v15(), hashes.SHA256())
    report['lan_signature_sent_once'] = True
    require(wire.identity(4664, 11, signature) == (0, b'\1'), 'LAN service login refused or unconfirmed')
    require(wire.identity(4664, 0) == (0, b'\2'), 'Native LAN service login was not established')
    report['lan_login_level_verified'] = 2


def read_saved(wire, expected, report):
    require(report.get('lan_login_level_verified') == 2, 'Authenticate the LAN link before reading the file')
    require(expected['path'] == split.capture.paths[0] and 0 < expected['bytes'] <= split.capture.base.LOG_LIMIT,
            'Only the fixed closed log can be read')
    code, handle = wire.rpc(4826, 2, b'\0\1\0\0\0' + expected['path'].encode('ascii') + b'\0')
    require(code == 0 and len(handle) == 4, 'Saved log read open failed')
    raw = bytearray()
    try:
        while len(raw) < expected['bytes']:
            count = min(128, expected['bytes'] - len(raw))
            request = struct.pack('<I', count)
            code, payload = wire.rpc(4826, 4, handle + request)
            require(code == 0 and len(payload) == count + 4 and payload[:4] == request, 'Saved log byte read differs')
            raw.extend(payload[4:])
        require(wire.rpc(4826, 4, handle + struct.pack('<I', 1)) == (0, bytes(4)), 'Saved log EOF differs')
    finally:
        require(wire.rpc(4826, 3, handle) == (0, b''), 'Saved log handle close failed')
    data = bytes(raw)
    require(sha(data) == expected['sha256'] and split.capture.verify_segment(data)['samples'] == expected['samples'],
            'Received bytes differ from the independently verified log')
    return data


class Server(RawServer):
    def __init__(self, run, bind, port, client_ip, expected, key):
        super().__init__(run, bind, port, client_ip, seconds=120)
        self.expected, self.key, self.finished = expected, key, threading.Event()

    def serve(self):
        report = dict(status='SAVED_LOG_LAN_READ_PENDING', expected=self.expected, file_write_commands=0,
                      transport='Native RPC over private LAN TCP', tls=False,
                      authentication='Native service challenge authenticates PC to mower on the LAN link',
                      saved_content_check='SHA-256 from the independently verified Bluetooth file')
        try:
            with socket.socket() as listener:
                listener.bind((self.bind, self.port))
                listener.listen(1)
                listener.settimeout(.5)
                self.ready.set()
                until = time.monotonic() + self.seconds
                while not self.stop.is_set() and time.monotonic() < until:
                    try:
                        conn, peer = listener.accept()
                    except socket.timeout:
                        continue
                    if peer[0] != self.client_ip:
                        conn.close()
                        continue
                    with conn:
                        report['connections_accepted'] = 1
                        conn.settimeout(.5)
                        wire = SavedWire(conn, self, min(until, time.monotonic() + 40))
                        wire.handshake()
                        authenticate(wire, self.key, report)
                        data = read_saved(wire, self.expected, report)
                        report['wifi_file_bytes'] = len(data)
                        report['wifi_file_sha256'] = sha(data)
                        with (self.run / 'wifi-saved-log.cbor.gzip').open('xb') as out:
                            out.write(data)
                            out.flush()
                            os.fsync(out.fileno())
                        report['durable_copy_verified'] = (self.run / 'wifi-saved-log.cbor.gzip').read_bytes() == data
                        require(report['durable_copy_verified'], 'Saved copy did not survive a local reread')
                        require(wire.identity(4664, 15) == (0, b''), 'LAN service logout failed')
                        require(wire.identity(4664, 0) == (0, b'\0'), 'LAN login did not clear')
                        report['lan_login_after_logout'] = 0
                        report['status'] = SUCCESS
                    break
                require(report['status'] == SUCCESS, 'No completed saved log transfer in the bounded connection')
        except Exception as error:
            self.error = type(error).__name__ + ': ' + str(error)
            report.update(status='SAVED_LOG_LAN_READ_STOPPED_NO_REPLAY', error=self.error)
        finally:
            save(self.run / 'wifi-log-result.json', report)
            self.ready.set()
            self.finished.set()


class Connection(TrustSession):
    async def check(self, pin):
        counts = await self.request(4664, 22)
        require(len(counts) == 16 and struct.unpack('<4I', counts)[3] > 0, 'No safe operator PIN attempt')
        try:
            self.report['pin_submitted_once'] = True
            await self.request(4664, 4, struct.pack('<H', pin), secret=True)
            require(await self.request(4664, 0) in (b'\1', b'\3'), 'Owner authentication refused or unconfirmed')
            self.report['one_update_connection_requested'] = True
            await self.request(5296, 8)
            for _ in range(24):
                if await asyncio.to_thread(self.server.finished.wait, 5):
                    break
                await self.request(5296, 6)
            require(self.server.finished.is_set() and not self.server.error, 'Authenticated LAN copy did not pass')
        finally:
            await self.request(4664, 15)


async def connect(run, key, target, server, pin=None, *, restore_only=False):
    record = {}
    device = BLEDevice(access.startup.ADDRESS, 'AM440 iQ', None)
    async with BleakClient(device, timeout=12, pair=False,
                           winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = Connection(client)
        session.target, session.server = target, server
        await client.start_notify(READ, session.receive)
        try:
            await asyncio.sleep(5)
            if restore_only:
                await session.read_status('Main', 40, queries=access.startup.QUERIES[:2])
                version, serial = session.report['queries']
                require(version.get('text') == access.startup.VERSION and serial.get('value') == 123456789,
                        'Restoration mower identity differs')
                await session.restore(key, run)
            else:
                await session.read_status('Main', 40, queries=access.startup.QUERIES)
                access.startup.admit(session.report['queries'])
                await access.startup.keep_awake(session)
                await access.current(session, record)
                require(record['power_mode'] == 1 and record['stopped_state'] == 2 and record['active_error'] == 0
                        and record['driver_owner'] == 0, 'Awake stationary mower required for LAN setup')
                await session.experiment(key, pin, run)
        finally:
            await access.startup.close(client, session, record)
            record.update({k: v for k, v in session.report.items() if k not in ('sent_packets', 'received_chunks')})
            save(run / ('restore-report.json' if restore_only else 'mower-report.json'), record)
    require(not record.get('connection_cleanup'), 'Bluetooth setup link cleanup differs')


def validate(run, *, firewall=True):
    run = run.resolve(strict=True)
    require(run.is_relative_to(PRIVATE.resolve(strict=True)), 'Owned private Wi-Fi transfer run required')
    config = json.loads((run / 'test-config.json').read_text(encoding='utf-8-sig'))
    bind, client_ip = (private_ipv4(config[key]) for key in ('bind', 'client_ip'))
    port = config['port']
    require(config['mode'] == 'private-lan' and config['probe'] == 'authenticated-saved-collector-log'
            and type(port) is int and 1024 <= port <= 65535 and bind != client_ip,
            'Scoped private Wi-Fi listener required')
    network = json.loads((run / 'network-preflight.json').read_text(encoding='utf-8-sig'))
    require(network['mower_mac_match'] is True and network['port_free'] is True, 'Local network preflight required')
    if firewall:
        state = json.loads((run / 'firewall-state.json').read_text(encoding='utf-8-sig'))
        require(state['phase'] == 'ready' and not (run / 'stop-firewall').exists(), 'Scoped firewall rule is unavailable')
        if state.get('mode') == 'existing-python-rule':
            require(state['bind'] == bind and state['port'] == port and state['peer'] == client_ip
                    and state['rule_verified'] is True, 'Existing Python listener rule was not verified for this run')
    return run, bind, port, client_ip


async def execute(run, pin):
    run, bind, port, peer = validate(run)
    try:
        expected = witness()
        require(type(pin) is int and 0 <= pin <= 9999, 'Local operator PIN required')
        key = service_key(KEY_SOURCE)
        target = bind.encode('ascii').ljust(100, b'\0') + struct.pack('<H', port)
        require(target != ORIGINAL, 'Temporary target must differ from the original endpoint')
        with (run / 'transfer-attempt.json').open('x') as out:
            json.dump(dict(expected=expected, scope='One read-only native LAN file transfer'), out)
        server = Server(run, bind, port, peer, expected, key)
        thread = threading.Thread(target=server.serve)
        thread.start()
        try:
            require(await asyncio.to_thread(server.ready.wait, 10) and not server.error, 'LAN listener did not start')
            await connect(run, key, target, server, pin)
            result = json.loads((run / 'rollback-status.json').read_bytes())
            require(result == dict(restored=True, login_level='00'), 'Vendor endpoint or BLE logout is unconfirmed')
            return 0
        except Exception as error:
            save(run / 'test-error.json', {'error': type(error).__name__ + ': ' + str(error)})
            if (run / 'endpoint-rollback.json').exists() and not (run / 'rollback-status.json').exists():
                await connect(run, key, target, server, restore_only=True)
            return 1
        finally:
            server.stop.set()
            await asyncio.to_thread(thread.join, 43)
    finally:
        (run / 'stop-firewall').touch()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    if not args.execute:
        validate(args.run, firewall=False)
        print('SCOPED_WIFI_SAVED_LOG_PREFLIGHT_ONLY')
        return 0
    text = sys.stdin.readline().strip()
    require(re.fullmatch(r'[0-9]{4}', text), 'Four-digit PIN through local stdin required')
    pin = int(text)
    del text
    return asyncio.run(execute(args.run, pin))


if __name__ == '__main__':
    raise SystemExit(main())
