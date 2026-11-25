"""Verify saved-file delivery and authorization cleanup by close/reopen.

The previous real file matched, but Authentication.Logout closed TCP without
an acknowledgement. This test closes the owned Main link explicitly, reopens
the same ID and requires public access before closing it again.
"""
import json
import os
import socket
import time
from types import SimpleNamespace

import logging_network_active as active
from record_json import save

trial = active.workers.prior.isolated('logging_network_trial.py', '_managed_native_network')
trial.PRIVATE = active.workers.PRIVATE / 'native-network-managed-probe'
trial.PLAN, trial.AUTH = trial.PRIVATE / 'plan.json', trial.PRIVATE / 'authentication-attempt.json'
require, saved = trial.require, active.saved


def retire_link(wire, report):
    wire.close_main_link()
    report['authenticated_link_close_acknowledged'] = True
    wire.handshake()
    require(wire.identity(4664, 0) == (0, b'\0'), 'Reopened native link retained authorization')
    report['same_link_reopened_public'] = True
    wire.close_main_link()
    report['public_link_close_acknowledged'] = True


class Server(saved.Server):
    def serve(self):
        report = dict(status='MANAGED_NATIVE_TCP_PENDING', expected=self.expected, tls=False,
            authentication='Native Service challenge authenticates PC to mower; no mutual device authentication',
            file_write_commands=0, logout_rpc_sent=False)
        wire = None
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
                    with conn:
                        report['connections_accepted'] = 1
                        conn.settimeout(.5)
                        wire = active.ActiveWire(conn, self, min(until, time.monotonic() + 40))
                        wire.handshake()
                        saved.authenticate(wire, self.key, report)
                        data = saved.read_saved(wire, self.expected, report)
                        with (self.run / 'wifi-saved-log.cbor.gzip').open('xb') as out:
                            out.write(data)
                            out.flush()
                            os.fsync(out.fileno())
                        require((self.run / 'wifi-saved-log.cbor.gzip').read_bytes() == data, 'Durable log copy differs')
                        report.update(wifi_file_bytes=len(data), wifi_file_sha256=saved.sha(data), durable_copy_verified=True)
                        retire_link(wire, report)
                        report['status'] = saved.SUCCESS
                    break
                require(report['status'] == saved.SUCCESS, 'One managed saved-log connection did not finish')
        except Exception as error:
            self.error = type(error).__name__ + ': ' + str(error)
            report.update(status='MANAGED_NATIVE_TCP_STOPPED_NO_REPLAY', error=self.error)
        finally:
            if wire is not None:
                report.update(rx_bytes=wire.rx, tx_bytes=wire.tx, frames=wire.frames)
            save(self.run / 'wifi-log-result.json', report)
            self.ready.set()
            self.finished.set()


trial.tcp = SimpleNamespace(Server=Server)
base_plan = trial.plan_data


def plan_data():
    data = base_plan()
    prior = active.workers.PRIVATE / 'native-network-active-probe'
    record = json.loads((prior / 'result.json').read_bytes())
    report = json.loads((prior / 'wifi-log-result.json').read_bytes())
    require(record['status'] == 'NATIVE_TCP_COPY_FAILED_PROFILE_RESTORED'
            and record['profile_restored_verified'] and record['socket_disconnected']
            and record['public_logout_verified'] and record['close_verified']
            and report['durable_copy_verified'] and report['wifi_file_sha256'] == trial.REFERENCE['sha256']
            and report['error'] == 'EOFError: Mower closed the test connection', 'Preserved complete file and unresolved logout required')
    check = active.workers.PRIVATE / 'network-managed-checks.txt'
    text = check.read_text().replace('\r\n', '\n')
    require('Ran 2 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Managed close/reopen checks required')
    for name in ('logging_network_active.py', 'logging_network_managed.py', 'test_logging_network_managed.py'):
        data['sources'][name] = saved.sha((trial.ROOT / name).read_bytes())
    for path in (prior / 'result.json', prior / 'wifi-log-result.json', prior / 'wifi-saved-log.cbor.gzip', check):
        data['proofs'][path.relative_to(trial.ROOT.parent).as_posix()] = saved.sha(path.read_bytes())
    data['scope'] += ' PC-initiated Main handshake, saved-file copy, explicit link close/reopen with public role check, then final public close. No Authentication.Logout RPC on TCP.'
    return data


trial.plan_data = plan_data


if __name__ == '__main__':
    raise SystemExit(trial.main())
