"""One PC-initiated Main link on the observed raw native TCP connection.

The passive attempt connected but did not finish its handshake. This tests
the ordinary LinkManager.Connect sequence, then reuses the saved-file reader.
No backend host, firmware, PIN or movement setting is changed.
"""
import json
import os
import socket
import struct
import time
from types import SimpleNamespace

import logging_collector_workers as workers
import wifi_saved_collector_log as saved
from ble_status import frame
from record_json import save

trial = workers.prior.isolated('logging_network_trial.py', '_pc_initiated_native_network_trial')
trial.PRIVATE = workers.PRIVATE / 'native-network-active-probe'
trial.PLAN, trial.AUTH = trial.PRIVATE / 'plan.json', trial.PRIVATE / 'authentication-attempt.json'
require = trial.require


class ActiveWire(saved.SavedWire):
    def expect(self, predicate):
        for _ in range(32):
            packet = self.receive(time.monotonic() + 5)
            if predicate(packet):
                return packet
        raise RuntimeError('Bounded native setup response not received')

    def handshake(self):
        self.channel = 0x4C474338
        self.send(frame(0, b'\x14' + struct.pack('<II', self.channel, 40) + b'Main\0', 0))
        reply = self.expect(lambda p: p[8] == 0 and p[10] == 0x15)
        require(len(reply) == 17 and reply[11:15] == struct.pack('<I', self.channel),
                'Main link assignment differs')
        self.send(frame(self.channel, b'\x08\x01', 0))
        reply = self.expect(lambda p: p[8] == 0 and p[4:8] == struct.pack('<I', self.channel) and p[10] == 9)
        require(len(reply) == 15 and reply[11:13] == b'\1\1', 'Protocol selection refused')
        self.send(frame(self.channel, b'\0\1' + struct.pack('<HHH', 96, 0, 0)))
        reply = self.expect(lambda p: p[8] == 1 and p[4:8] == struct.pack('<I', self.channel)
                            and p[10:16] == b'\1\1' + struct.pack('<HH', 96, 0))
        require(reply[16] == 0 and len(reply) == 21 + int.from_bytes(reply[17:19], 'little')
                and reply[19:-2].rstrip(b'\0').decode('ascii') == saved.access.startup.VERSION,
                'Native Main version differs; no authentication')
        self.server.record(event='pc_initiated_main_link_and_version_verified')

    def close_main_link(self):
        self.send(frame(0, b'\2' + struct.pack('<I', self.channel), 0))
        self.expect(lambda p: p[8] == 0 and p[10] == 3)


class ActiveServer(saved.Server):
    def serve(self):
        report = dict(status='ACTIVE_LINK_SAVED_LOG_PENDING', expected=self.expected,
                      tls=False, file_write_commands=0,
                      authentication='Native Service challenge authenticates PC to mower; no mutual device authentication')
        wire = None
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
                        wire = ActiveWire(conn, self, min(until, time.monotonic() + 40))
                        wire.handshake()
                        saved.authenticate(wire, self.key, report)
                        data = saved.read_saved(wire, self.expected, report)
                        with (self.run / 'wifi-saved-log.cbor.gzip').open('xb') as out:
                            out.write(data)
                            out.flush()
                            os.fsync(out.fileno())
                        require((self.run / 'wifi-saved-log.cbor.gzip').read_bytes() == data, 'Durable saved file differs')
                        report.update(wifi_file_bytes=len(data), wifi_file_sha256=saved.sha(data), durable_copy_verified=True)
                        require(wire.identity(4664, 15) == (0, b'') and wire.identity(4664, 0) == (0, b'\0'),
                                'LAN logout unconfirmed')
                        wire.close_main_link()
                        report.update(lan_login_after_logout=0, main_link_close_verified=True, status=saved.SUCCESS)
                    break
                require(report['status'] == saved.SUCCESS, 'One active-link saved-file transfer did not complete')
        except Exception as error:
            self.error = type(error).__name__ + ': ' + str(error)
            report.update(status='ACTIVE_LINK_SAVED_LOG_STOPPED_NO_REPLAY', error=self.error)
        finally:
            if wire is not None:
                report.update(rx_bytes=wire.rx, tx_bytes=wire.tx, frames=wire.frames)
            save(self.run / 'wifi-log-result.json', report)
            self.ready.set()
            self.finished.set()


trial.tcp = SimpleNamespace(Server=ActiveServer)
original_plan = trial.plan_data


def plan_data():
    result = original_plan()
    passive = workers.PRIVATE / 'native-network-probe/result.json'
    old = json.loads(passive.read_bytes())
    require(old['status'] == 'NATIVE_TCP_COPY_FAILED_PROFILE_RESTORED'
            and old['wifi_error'] == 'EOFError: Mower closed the test connection'
            and old['profile_restored_verified'] and old['socket_disconnected']
            and old['public_logout_verified'] and old['close_verified'], 'Preserved passive failure and verified cleanup required')
    check = workers.PRIVATE / 'network-active-checks.txt'
    text = check.read_text().replace('\r\n', '\n')
    require('Ran 3 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Active protocol boundary checks required')
    for name in ('logging_network_active.py', 'test_logging_network_active.py'):
        result['sources'][name] = saved.sha((trial.ROOT / name).read_bytes())
    for path in (passive, check):
        result['proofs'][path.relative_to(trial.ROOT.parent).as_posix()] = saved.sha(path.read_bytes())
    result['scope'] += ' PC initiates one qualified LinkManager.Connect/Main40/protocol1/version sequence before Service authentication. This is a changed protocol hypothesis, not a passive connection replay.'
    return result


trial.plan_data = plan_data


if __name__ == '__main__':
    raise SystemExit(trial.main())
