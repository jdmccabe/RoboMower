"""Observe the raw connection lifetime and native logs without LAN login.

After two changed file/cleanup attempts, this is a causal measurement, not
another copy retry. It keeps only a public Main link and reads its login level.
Native debug forwarding is enabled once for20s maximum, then disabled.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import socket
import struct
import threading
import time
from types import SimpleNamespace

import capture_protocol_logging as logs
import logging_network_active as active
from ble_status import valid_frame
from record_json import save

h = active.workers.prior.isolated('logging_network_trial.py', '_native_network_lifetime')
h.PRIVATE = active.workers.PRIVATE / 'native-network-lifetime'
h.PLAN, h.AUTH = h.PRIVATE / 'plan.json', h.PRIVATE / 'authentication-attempt.json'
require = h.require


class Session(h.Session):
    def __init__(self, *args):
        super().__init__(*args)
        self.log_controls, self.log_rows, self.log_bytes = set(), [], 0
        self.allowed.update(((logs.CONTROL, b'\0'), (logs.CONTROL, b'\1'), ((4550, 2), b'')))

    def prepare_request(self, packet):
        require(valid_frame(packet), 'Valid bounded trace request required')
        if packet[8] == 1 and len(packet) >= 20 and struct.unpack_from('<HH', packet, 12) == logs.CONTROL:
            raw = packet[18:-2]
            require(raw in (b'\0', b'\1') and raw not in self.log_controls
                    and (raw == b'\1' or b'\1' in self.log_controls), 'One owned log enable/disable pair only')
            self.log_controls.add(raw)
        return super().prepare_request(packet)

    def note(self, direction, packet):
        if direction == 'receive' and b'\1' in self.log_controls and b'\0' not in self.log_controls:
            line = logs.log_event(packet, self.channel)
            if line is not None:
                require(len(self.log_rows) < 512 and self.log_bytes + len(packet) <= 65536, 'Native trace bound reached')
                self.log_rows.append(dict(observed_at=datetime.now(timezone.utc).isoformat(), text=line))
                self.log_bytes += len(packet)
        return super().note(direction, packet)


h.Session = Session
base_program = h.run_program


async def traced_program(session, content, label, record, persist):
    if label != 'connect':
        return await base_program(session, content, label, record, persist)
    require(await session.rpc((4550, 2)) == (0, b'\0' * 4), 'Existing native Debug level required; no level write')
    record['native_log_enable_sent'] = True
    persist()
    try:
        require(await session.rpc(logs.CONTROL, b'\1') == (0, b''), 'Native log enable unconfirmed')
        await base_program(session, content, label, record, persist)
        for _ in range(5):
            await h.provision.login.read.keep_awake(session)
            await asyncio.sleep(2)
    finally:
        record['native_log_disable_sent'] = True
        persist()
        require(await session.rpc(logs.CONTROL, b'\0') == (0, b''), 'Native log disable unconfirmed')
        record['native_log_disable_acknowledged'] = True
        save(h.PRIVATE / 'native-network-logs.json', session.log_rows)
        persist()


h.run_program = traced_program


class Server(active.saved.Server):
    def serve(self):
        report = dict(status='NATIVE_TCP_LIFETIME_PENDING', lan_authentication_requests=0,
                      file_operations=0, heartbeat_reads=0)
        wire = None
        started = None
        try:
            with socket.socket() as listener:
                listener.bind((self.bind, self.port))
                listener.listen(1)
                listener.settimeout(.5)
                self.ready.set()
                until = time.monotonic() + 120
                while not self.stop.is_set() and time.monotonic() < until:
                    try:
                        conn, peer = listener.accept()
                    except socket.timeout:
                        continue
                    if peer[0] != self.client_ip:
                        conn.close()
                        continue
                    started = time.monotonic()
                    report['connected_at'] = datetime.now(timezone.utc).isoformat()
                    with conn:
                        conn.settimeout(.5)
                        wire = active.ActiveWire(conn, self, time.monotonic() + 20)
                        wire.handshake()
                        for _ in range(24):
                            require(wire.identity(4664, 0) == (0, b'\0'), 'Public native link required')
                            report['heartbeat_reads'] += 1
                            time.sleep(.7)
                        report['status'] = 'PUBLIC_TCP_LINK_HELD_WITHOUT_LAN_AUTHENTICATION'
                    break
        except EOFError:
            report['status'] = 'NATIVE_TCP_PEER_EOF_DURING_PUBLIC_READ'
        except Exception as error:
            self.error = type(error).__name__ + ': ' + str(error)
            report.update(status='NATIVE_TCP_LIFETIME_TRACE_STOPPED', error=self.error)
        finally:
            if started is not None:
                report['connected_seconds'] = round(time.monotonic() - started, 3)
                report['ended_at'] = datetime.now(timezone.utc).isoformat()
            if wire is not None:
                report.update(rx_bytes=wire.rx, tx_bytes=wire.tx, frames=wire.frames)
            save(self.run / 'wifi-log-result.json', report)
            self.ready.set()
            self.finished.set()


h.tcp = SimpleNamespace(Server=Server)
base_plan = h.plan_data


def plan_data():
    data = base_plan()
    prior = active.workers.PRIVATE / 'native-network-managed-probe'
    record = json.loads((prior / 'result.json').read_bytes())
    report = json.loads((prior / 'wifi-log-result.json').read_bytes())
    require(record['profile_restored_verified'] and record['socket_disconnected']
            and report['error'] == 'EOFError: Mower closed the test connection'
            and not report.get('wifi_file_bytes') and not report['logout_rpc_sent'],
            'Preserved pre-logout connection loss and cleanup required')
    checks = active.workers.PRIVATE / 'network-lifetime-checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 2 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Bounded trace checks required')
    for name in ('logging_network_trace.py', 'test_logging_network_trace.py', 'capture_protocol_logging.py', 'logging_network_active.py'):
        data['sources'][name] = active.saved.sha((h.ROOT / name).read_bytes())
    for path in (prior / 'result.json', prior / 'wifi-log-result.json', checks):
        data['proofs'][path.relative_to(h.ROOT.parent).as_posix()] = active.saved.sha(path.read_bytes())
    data['scope'] = 'One causal native network lifetime observation. PC opens only a public Main link with24 public role reads. No LAN authentication, file operation or logout. Native protocol logs enable/disable once around the connection; no level change. Exact original profile/socket cleanup remains required. No firmware, PIN or mower motion.'
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        data = plan_data()
        h.PRIVATE.mkdir(exist_ok=False)
        with h.PLAN.open('x') as out:
            json.dump(data, out, indent=2)
        print('NATIVE_TCP_LIFETIME_TRACE_PREPARED')
        return 0
    if not args.execute:
        print('OFFLINE_NATIVE_NETWORK_LIFETIME_NO_HARDWARE')
        return 0
    require(json.loads(h.PLAN.read_bytes()) == plan_data() and not h.AUTH.exists(), 'Fresh lifetime trace required; no replay')
    _, image = h.provision.installation()
    login = h.provision.login
    with login.read.NativeOperationGate(threading.Lock(), login.read.ReadOnlyJobs(login.read.APP_PRIVATE / 'observations.sqlite3'),
                                       login.read.APP_PRIVATE / 'native-activity.lock'):
        record = h.provision.initial_record()
        record.update(status='NATIVE_NETWORK_LIFETIME_TRACE_PENDING', purpose='Causal observation; no saved-log transfer credit')
        try:
            asyncio.run(asyncio.wait_for(h.execute(record, image), 300))
            require(record['profile_restored_verified'] and record['native_log_disable_acknowledged'], 'Trace cleanup incomplete')
            record['status'] = 'NATIVE_NETWORK_LIFETIME_CAPTURED_PROFILE_AND_LOG_FORWARDING_RESTORED'
            code = 0
        except Exception as error:
            record.update(status='NATIVE_NETWORK_LIFETIME_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(h.PRIVATE / 'result.json', record)
        print(json.dumps(dict(status=record['status'], error=record.get('error'), profile_restored=record.get('profile_restored_verified'))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
