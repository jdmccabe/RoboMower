"""Explicit leased version-only Service connection probe; offline by default.

Requires the separately qualified guarded image already installed. Never
signs, delivers, stages, reboots or supplies firmware. No operator PIN input.
"""
import argparse
import asyncio
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from app.server.native_lease import NativeOperationGate
from app.server.store import Store
from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_service_read import service_key
from ble_status import READ
from stock_wifi_service_connection import ConnectionSession, check_connection, target_endpoint, verify, SERIAL, VERSION
from stock_wifi_version_observer import VersionObserver


APP_PRIVATE = ROOT.parent/'app/private'
PRIVATE = ROOT/'private/stock-wifi-service-20261113'
PLAN = PRIVATE/'connection-live-plan.json'
PLAN_DIGEST = PRIVATE/'connection-live-plan.sha256'
CLAIM = PRIVATE/'connection-live-attempt.json'
PYTHON = ROOT/'tools/ble-venv/Scripts/python.exe'
PROOFS = ('docs/verification/stock-wifi-service-preparation-2026-11-12.json',
          'docs/verification/stock-wifi-observer-2026-11-12.json',
          'docs/verification/stock-wifi-live-probe-2026-11-12.json')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, record):
    import os
    pending = path.with_suffix('.tmp')
    with pending.open('w', encoding='utf-8', newline='\n') as stream:
        json.dump(record, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    pending.replace(path)


def network(bind, client_ip, port):
    from wifi_transport_capture import private_ipv4
    private_ipv4(bind)
    private_ipv4(client_ip)
    target_endpoint(bind, port)
    require(bind != client_ip, 'Listener and mower addresses must differ')
    return {'bind': bind, 'client_ip': client_ip, 'port': port}


def prepared(network_spec):
    require(network(**network_spec) == network_spec, 'Canonical fixed network required')
    sources, proofs = {}, {}
    for name in PROOFS:
        path = ROOT.parent/name
        proof = json.loads(path.read_text())
        for source, expected in proof['source_sha256'].items():
            require(digest(ROOT.parent/source) == expected, 'Qualified source changed: '+source)
            sources[source] = expected
        proofs[name] = digest(path)
    for name in ('stock_wifi_service_probe.py', 'allow_wifi_transport.ps1', '../app/server/native_lease.py',
                 '../app/server/store.py', 'ble_service_read.py', 'ble_status.py'):
        path = (ROOT/name).resolve()
        sources[path.relative_to(ROOT.parent).as_posix()] = digest(path)
    return {'status': 'FIXED_SERVICE_VERSION_PROBE_PREPARED_NOT_EXECUTED', 'network': network_spec,
            'serial': SERIAL, 'version': VERSION, 'sources': sources, 'proofs': proofs,
            'scope': 'One version-only connection on the already-installed guarded image; no firmware/PIN/motion path.'}


class ReadOnlyJobs:
    def __init__(self, path):
        self.path = Path(path)

    def busy(self):
        require(self.path.is_file(), 'Existing companion database required')
        with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)) as db:
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='firmware_jobs'").fetchone()
            return exists is not None and Store.active_firmware_job_in(db) is not None


class ScopedFirewall:
    def __init__(self, run, network_spec):
        self.run, self.network = Path(run), dict(network_spec)
        self.process = None

    async def start(self):
        require(self.process is None, 'Firewall startup cannot be replayed')
        self.run.mkdir()
        (self.run/'test-config.json').write_text(json.dumps({'mode': 'private-lan', **self.network}), encoding='utf-8')
        def quote(value):
            return "'"+str(value).replace("'", "''")+"'"
        command = ("$ErrorActionPreference='Stop'; $arguments=@('-NoProfile','-NonInteractive','-File',"
                   +quote('"'+str(ROOT/'allow_wifi_transport.ps1')+'"')+",'-RunDirectory',"
                   +quote('"'+str(self.run)+'"')+"); "
                   "try {$p=Start-Process -FilePath powershell.exe -ArgumentList $arguments -Verb RunAs -WindowStyle Hidden -PassThru; "
                   "$p.WaitForExit(); exit $p.ExitCode} catch {exit 1}")
        with (self.run/'launch.log').open('xb') as output:
            self.process = subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                                             stdout=output, stderr=subprocess.STDOUT,
                                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for _ in range(120):
            path = self.run/'firewall-state.json'
            if path.exists():
                try:
                    state = json.loads(path.read_text(encoding='utf-8-sig'))
                except (OSError, ValueError):
                    await asyncio.sleep(.5)
                    continue
                require(state.get('phase') in ('preflight', 'ready'), 'Scoped firewall setup failed')
                if state['phase'] == 'ready':
                    return
            require(self.process.poll() is None, 'Firewall approval was cancelled or setup failed')
            await asyncio.sleep(.5)
        raise TimeoutError('Scoped firewall approval deadline reached')

    async def close(self):
        if self.process is None:
            return
        (self.run/'stop-firewall').touch(exist_ok=True)
        for _ in range(20):
            path = self.run/'firewall-state.json'
            if path.exists():
                try:
                    state = json.loads(path.read_text(encoding='utf-8-sig'))
                except (OSError, ValueError):
                    state = {}
                if state.get('phase') == 'removed' and not state.get('cleanupError'):
                    return
            await asyncio.sleep(.5)
        raise RuntimeError('Scoped firewall removal is not verified')


def address():
    path = APP_PRIVATE/'ble-locations.json'
    require(path.stat().st_size <= 16384, 'Unexpected private configuration size')
    item = json.loads(path.read_text())['devices'][str(SERIAL)]
    require(item.get('version') == VERSION and isinstance(item.get('address'), str)
            and re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}', item['address']), 'Exact owner Bluetooth configuration required')
    return item['address']


def verified_plan():
    raw = PLAN.read_bytes()
    require(sha256(raw).hexdigest() == PLAN_DIGEST.read_text().strip(), 'Prepared network plan changed')
    spec = json.loads(raw)
    require(spec == prepared(spec['network']), 'Live probe source/network seal differs')
    return spec


async def probe(run, spec, record):
    firewall = ScopedFirewall(run/'firewall', spec['network'])
    observer = session = None
    primary, cleanup = None, []
    persist = lambda: save(run/'result.json', record)
    try:
        device = BLEDevice(address(), 'AM440 iQ', None)
        async with BleakClient(device, timeout=12, pair=False,
                              winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
            session = ConnectionSession(client, target_endpoint(spec['network']['bind'], spec['network']['port']))
            await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5)
                await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
                # The first image check prevents a prompt/rule for another image.
                # UAC may take a minute, so the transaction deliberately refreshes
                # this complete gate again after firewall preparation.
                await verify(session, record, 'firewall_preflight', 0)
                persist()
                await firewall.start()
                observer_run = run/'observer'
                observer_run.mkdir()
                observer = VersionObserver(observer_run, spec['network'])
                key = service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs')
                record['transaction'] = {}
                await check_connection(session, key, observer, record['transaction'], persist)
                require(record['transaction'].get('status') == 'SERVICE_WIFI_CONNECTION_VERIFIED_CLEAN',
                        'Connection transaction did not complete verification')
            finally:
                for name, action in (('link', session.close_link), ('notifications', lambda: client.stop_notify(READ))):
                    try:
                        await action()
                    except Exception as error:
                        cleanup.append(name+': '+type(error).__name__)
    except BaseException as error:
        primary = error
        record['error'] = type(error).__name__+': '+str(error)
    finally:
        try:
            await firewall.close()
        except Exception as error:
            cleanup.append('firewall: '+type(error).__name__+': '+str(error))
        record['cleanup_errors'] = cleanup
        transaction = record.get('transaction', {})
        record['status'] = ('SERVICE_VERSION_PROBE_UNCERTAIN' if cleanup or transaction.get('status') == 'SERVICE_WIFI_CONNECTION_UNCERTAIN' else
                            'SERVICE_VERSION_PROBE_VERIFIED_CLEAN' if primary is None else
                            'SERVICE_VERSION_PROBE_CANCELLED_CLEAN' if isinstance(primary, asyncio.CancelledError) else
                            'SERVICE_VERSION_PROBE_FAILED_CLEAN')
        persist()
    if primary is not None:
        raise primary
    require(not cleanup, 'Live probe cleanup is uncertain')


def execute(spec):
    require(Path(sys.executable).resolve() == PYTHON.resolve(), 'Use the fixed BLE interpreter required by the scoped firewall')
    gate = NativeOperationGate(threading.Lock(), ReadOnlyJobs(APP_PRIVATE/'observations.sqlite3'), APP_PRIVATE/'native-activity.lock')
    with gate:
        require(spec == verified_plan(), 'Prepared probe changed before native ownership')
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        run = PRIVATE/('service-version-'+stamp)
        with CLAIM.open('x', encoding='utf-8') as stream:
            json.dump({'run': str(run), 'plan_sha256': digest(PLAN), 'scope': 'One connection attempt; never resume/replay'}, stream)
            stream.flush()
            import os
            os.fsync(stream.fileno())
        run.mkdir()
        record = {'status': 'PREPARED_LEASED_SERVICE_VERSION_PROBE', 'plan_sha256': digest(PLAN),
                  'owner_ready': True, 'assembled_safe_space': True, 'pico_detached': True,
                  'operator_pin_requests_sent': 0, 'firmware_actions': 0, 'motion_requests': 0}
        save(run/'result.json', record)
        try:
            asyncio.run(probe(run, spec, record))
        finally:
            print(json.dumps({'status': record['status'], 'run': str(run)}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--execute', action='store_true')
    parser.add_argument('--bind')
    parser.add_argument('--client-ip')
    parser.add_argument('--port', type=int)
    for flag in ('owner-ready', 'assembled-safe-space', 'pico-detached'):
        parser.add_argument('--'+flag, action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        spec = prepared(network(args.bind, args.client_ip, args.port))
        with PLAN.open('x', encoding='utf-8') as stream:
            json.dump(spec, stream, indent=2)
        with PLAN_DIGEST.open('x', encoding='ascii') as stream:
            stream.write(digest(PLAN)+'\n')
        print(spec['status'])
    elif args.execute:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached, 'Current owner readiness and detached safe-space setup required')
        require(args.bind is args.client_ip is args.port is None, 'Execution uses only the sealed network')
        execute(verified_plan())
    else:
        print('OFFLINE_SERVICE_VERSION_PROBE_NO_ACTION')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
