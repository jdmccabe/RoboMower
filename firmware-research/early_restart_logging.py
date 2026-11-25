"""One ordinary restart with early public Bluetooth logs, chassis sealed.

No firmware/staging, file write, operator PIN, Advanced login or motion RPC.
Failed read-only Main attachment may use a fresh channel; restart and logging
controls are never replayed. Saved gzip files and live messages remain separate.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading
import time

import early_protocol_logging as early
from ble_status import Session, frame, valid_frame
from ble_tls_trust_test import TrustSession
from ble_service_read import service_key
from capture_mow_start import FastLogSession, LOG
from inert_handoff_host import send_restart_once
from service_auth_progress import session_with_progress
from stock_wifi_service_install import durable_claim
from stock_wifi_service_probe import save
import startup_config_cycle as classifier
from startup_no_pico import last_log, pico_absent, version_only

read, logs, require = early.read, early.logs, early.require
PRIVATE = read.ROOT/'private/early-restart-logging-20261115'
PLAN, CLAIM = PRIVATE/'plan-v3.json', PRIVATE/'restart-attempt.json'
AUTH_CLAIM = PRIVATE/'service-auth-attempt.json'
IDENTITY = (('node_version', 96, 0), ('serial', 4698, 10))
SOURCES = ('early_restart_logging.py', 'test_early_restart_logging.py',
           'early_protocol_logging.py', 'capture_protocol_logging.py', 'read_native_logging.py',
           'capture_firmware_preflight.py', 'capture_mow_start.py', 'ble_status.py', 'ble_files.py',
           'ble_tls_trust_test.py', 'service_auth_progress.py', 'inert_handoff_host.py',
           'startup_config_cycle.py', 'startup_no_pico.py', 'stock_wifi_service_install.py',
           'ble_service_read.py', 'capture_native_telemetry.py', 'firmware_preflight_schema.json',
           'paused_wifi_service_connection.py', 'stock_wifi_service_connection.py',
           'stock_wifi_service_probe.py', 'wireless_verifier_host.py', 'ram_flash_host.py')


class RestartSession(read.LoggingSession):
    service = TrustSession.service
    authenticate_service = TrustSession.authenticate_service

    def __init__(self, client):
        super().__init__(client)
        self.allowed.update(((4664, minor), b'') for minor in (0, 15, 22))
        self.allowed.add(((4664, 10), b'\2'))
        self.authentication_sent, self.restart_armed, self.restart_sent = set(), False, False

    def prepare_request(self, packet):
        if valid_frame(packet) and packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
            op, data = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            if op in ((4664, 10), (4664, 11)):
                require(op not in self.authentication_sent, 'Authentication is one-shot')
                require(data == b'\2' if op[1] == 10 else len(data) == 256, 'Fixed Service key2 authentication only')
                self.authentication_sent.add(op)
                self.allowed.add((op, data))
            if op == (4562, 0):
                require(self.restart_armed and not self.restart_sent and not data, 'One claimed ordinary restart only')
                self.restart_sent = True
                self.allowed.add((op, b''))
        return super().prepare_request(packet)


class LogFiles(FastLogSession):
    """Only the existing log-prefix listing and closed-log read protocol."""
    def __init__(self, client):
        super().__init__(client)
        self.rpc_count = 0

    def prepare_request(self, packet):
        require(valid_frame(packet), 'Valid outgoing frame required')
        if packet[8] == 1:
            require(len(packet) >= 20 and packet[10] == 0, 'Read request required')
            op, data = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            require(int.from_bytes(packet[16:18], 'little') == len(data), 'Request length differs')
            allowed = op in ((96, 0), (4698, 10), (4674, 2)) and not data
            if op[0] == 4826:
                minor = op[1]
                allowed = ((minor == 0 and not data)
                           or (minor == 11 and data == b'\0LogMultiFile/\0')
                           or (minor in (3, 12, 13) and len(data) == 4)
                           or (minor == 4 and len(data) == 8 and 1 <= int.from_bytes(data[4:], 'little') <= 1800))
                if minor == 2:
                    allowed = (data[:5] == b'\0\1\0\0\0' and data.endswith(b'\0')
                               and LOG.fullmatch(data[5:-1].decode('ascii', errors='replace')) is not None)
            require(allowed, 'Outside bounded public log-read scope')
            self.rpc_count += 1
            require(self.rpc_count <= 1000, 'Log read RPC budget exceeded')
        else:
            require(packet[10:11] in (b'\x14', b'\x08', b'\x02'), 'Only Main link setup/close allowed')
        return Session.prepare_request(self, packet)


def preparation():
    image = logs.audit()
    plan = json.loads(PLAN.read_text())
    require(set(plan['sources']) == set(SOURCES), 'Complete source seal required')
    for name, digest in plan['sources'].items():
        require(sha256((read.ROOT/name).read_bytes()).hexdigest() == digest, 'Changed source: '+name)
    for name, digest in plan['proofs'].items():
        require(sha256((read.ROOT.parent/name).read_bytes()).hexdigest() == digest, 'Changed proof: '+name)
    receipt = json.loads((read.ROOT.parent/'docs/verification/native-autofota-baseline-cleanup-live-2026-11-15.json').read_text())
    require(receipt['status'] == 'BASELINE_PRESERVED_OWN_RESTORE_INVALIDATED_FOR_RECOVERY_STARTUP_UNACCEPTED',
            'Verified owned marker cleanup required; prior startup remains unaccepted')
    require(not CLAIM.exists(), 'Ordinary restart already claimed; never replay')
    require(not AUTH_CLAIM.exists(), 'Prior authentication attempt requires separate review; never replay this driver')
    return image, plan


async def identified(hub, session):
    hub.register(session)
    await session.read_status('Main', 40, queries=IDENTITY)
    early.identity(session)


def handoff_public_parser(hub, initial, receiver):
    """Switch parsers synchronously after a verified public-link close.

    Preserve a partial notification across the switch. The initial parser is
    public-only; no authentication payload is retained in its report.
    """
    require(initial.client is hub.client and 'close_link_response' in initial.report
            and initial.channel not in hub.sessions, 'Closed initial public Main link required')
    require(not hub.decoder.buffer, 'New multiplexer must have no earlier bytes')
    hub.decoder.buffer.extend(initial.buffer)
    initial.buffer.clear()
    receiver[0] = hub


async def fingerprints(session, rows, image, persist):
    for index, offset in enumerate(range(0, 0x200000, 0x4000)):
        if index % 16 == 0:
            await read.keep_awake(session)
        digest = await read.verifier.read_fingerprint(session, offset)
        require(digest == sha256(image[offset:offset+0x4000]).digest(), 'Baseline block differs')
        rows.append(dict(offset=offset, sha256=digest.hex()))
        if len(rows) % 16 == 0:
            persist()
    read.verifier.check_blocks(rows, image)


def select_startup_files(files, record):
    """Use the current control's metadata, including empty placeholders.

    Legacy records retain their original sequence-only policy; this does not
    reinterpret any already captured or failed startup window.
    """
    before = record.get('baseline_files')
    if before is None:
        selected = [f for f in files if f['type'] == 0 and LOG.fullmatch(f['path'])
                    and int(LOG.fullmatch(f['path'])[1]) > record['baseline_log_sequence']]
    else:
        require(type(before) is list and len({f['path'] for f in before}) == len(before),
                'Unique fresh directory snapshot required')
        prior = {f['path']: f for f in before}
        selected = [f for f in files if f['type'] == 0 and LOG.fullmatch(f['path']) and f['size'] > 0
                    and (f['path'] not in prior or prior[f['path']]['size'] != f['size'])]
    return sorted(selected, key=lambda f: int(LOG.fullmatch(f['path'])[1]))


async def saved_logs(hub, run, record, persist):
    require(not record.get('saved_log_capture_started'), 'Saved-log snapshot is one-shot')
    record['saved_log_capture_started'] = True
    persist()
    session = LogFiles(hub.client)
    await identified(hub, session)
    try:
        await session.list_files()
        files = session.report['files']
        save(run/'files-after.json', files)
        selected = select_startup_files(files, record)
        require(0 < len(selected) <= 20, 'Fresh closed startup log window missing or too large')
        total = 0
        record['downloaded_logs'] = []
        for item in selected:
            total += item['size']
            require(0 < item['size'] <= 65536 and total <= 512*1024, 'Log byte budget exceeded')
            await read.keep_awake(session)
            output = run/item['path'].replace('/', '__')
            await session.read_file(item['path'], item['size'], output)
            record['downloaded_logs'].append(dict(name=item['path'], bytes=item['size'], sha256=sha256(output.read_bytes()).hexdigest()))
            persist()
    finally:
        record['file_read_rpc_count'] = session.rpc_count
        await hub.close(session)


async def observe(hub, run, record, persist, image, *, admit_after=None):
    stream = None
    # Retries are limited to read-only link/identity attachment, before logging.
    # The hub's eight-channel total also includes preflight and file sessions.
    for attempt in range(4):
        stream = early.TimedStream(hub.client, record)
        try:
            await asyncio.wait_for(identified(hub, stream), timeout=3)
            break
        except Exception as error:
            record.setdefault('read_only_attach_errors', []).append(dict(attempt=attempt+1, error_type=type(error).__name__))
            persist()
            # A late old response stays on its old channel, never a fresh one.
            stream = None
            await asyncio.sleep(0.5)
    require(stream is not None, 'No early Main link; no restart replay')
    try:
        record['logging_level'] = await stream.logging_getter(read.LEVEL)
        require(record['logging_level'] == 0, 'Existing Debug level required')
        stream.recording = True
        record['enable_claimed'] = True
        persist()
        try:
            await stream.control(True)
            record['enable_acknowledged'] = True
            record['enable_after_restart_ms'] = round((time.monotonic_ns()-record['_restart_ns'])/1e6, 3)
            persist()
            record['stable_version_checks'] = 0
            for index in range(12):
                await version_only(stream)
                record['stable_version_checks'] += 1
                if index % 3 == 0:
                    await read.keep_awake(stream)
                persist()
                await asyncio.sleep(5)
            require(not stream.overflow, 'Bounded live capture overflowed')
        finally:
            record['disable_claimed'] = True
            persist()
            try:
                await stream.control(False)
                record['disable_acknowledged'] = True
            finally:
                stream.recording = False
                record.update(captured_bytes=stream.byte_count, captured_frames=len(stream.packets), overflow=stream.overflow)
                decoded = [dict(observed_at=when, text=text) for when, packet in stream.packets
                           if (text := logs.log_event(packet, stream.channel)) is not None]
                save(run/'live-messages.json', decoded)
                record['live_message_count'] = len(decoded)
                with (run/'live-frames.bin').open('xb') as output:
                    for _, packet in stream.packets:
                        output.write(packet)
                persist()
        record['counters_after'] = await stream.logging_getter(read.COUNTERS)
        await fingerprints(stream, record['after_blocks'], image, persist)
        record['identity_after'] = await read.identity_again(stream, read.SERIAL)
        record['after'] = await read.status_snapshot(stream)
        if admit_after is None:
            read.admit(record['after'], 0)
        else:
            admit_after(record['after'])
    finally:
        record['stream_rpc_count'] = stream.rpc_count
        await hub.close(stream)
    await saved_logs(hub, run, record, persist)
    record['startup_classification'] = classifier.classify(run, record)
    require(classifier.accepted(record['startup_classification']), 'Ordinary startup remains unexplained; preserve logs')
    require(record.get('disable_acknowledged') and record['live_message_count'], 'Live log capture incomplete')
    record['status'] = 'ORDINARY_RESTART_EARLY_LOGS_AND_EXACT_BASELINE_VERIFIED'


async def execute(run, record, image):
    def persist():
        save(run/'result.json', {k: v for k, v in record.items() if not k.startswith('_')})
    async with read.BleakClient(read.BLEDevice(read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                               winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        hub = early.MainLinks(client)
        prelude = LogFiles(client)
        receiver = [prelude]
        await client.start_notify(read.READ, lambda sender, data: receiver[0].receive(sender, data))
        auth = None
        try:
            await asyncio.sleep(5)
            hub.register(prelude)
            record['phase'] = 'initial_direct_public_link'
            persist()
            await prelude.read_status('Main', 40, queries=IDENTITY)
            early.identity(prelude)
            try:
                record['phase'] = 'initial_log_watermark'
                persist()
                await prelude.list_files()
                files = prelude.report['files']
                save(run/'files-before.json', files)
                record['baseline_log_sequence'] = last_log(files)
                require(record['baseline_log_sequence'] >= 0, 'Known log watermark required')
            finally:
                await hub.close(prelude)
            handoff_public_parser(hub, prelude, receiver)
            auth = session_with_progress(RestartSession, record, persist)(client)
            hub.register(auth)
            record['phase'] = 'exact_baseline_preflight'
            persist()
            await early.baseline(auth, record, persist, image)
            key = service_key(read.ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs')
            public = key.public_key().public_numbers()
            require(public.e == 65537 and public.n.to_bytes(256, 'big') == image[0x1746B0:0x1747B0],
                    'Local Service key2 differs from archived public modulus')
            durable_claim(AUTH_CLAIM, dict(run=str(run), scope='One Service authentication attempt; no replay after uncertainty'))
            await auth.authenticate_service(key)
            record['before_restart'] = await read.status_snapshot(auth)
            read.admit(record['before_restart'], 2)
            record['restart_identity'] = await read.identity_again(auth, read.SERIAL)
            durable_claim(CLAIM, dict(run=str(run), plan_sha256=sha256(PLAN.read_bytes()).hexdigest(),
                                     scope='One NormalRestart, no firmware/stage/PIN/motion; never replay'))
            auth.restart_armed = True
            record['_restart_ns'] = time.monotonic_ns()
            try:
                await send_restart_once(auth, record, persist)
            except Exception as error:
                record['restart_send_error_type'] = type(error).__name__
                persist()
                if not record.get('restart_transmission_begun'):
                    raise
                # A partial/lost transmission may already have restarted Main.
                # Observe it once rather than sending the command again.
            # The radio transport can remain alive when Main restarts. Do not
            # close the old Main link immediately and interrupt the reset request.
            await asyncio.sleep(0.5)
            try:
                await observe(hub, run, record, persist, image)
            except Exception as error:
                record['observation_error_type'] = type(error).__name__
                persist()
                # Preserve a failed live window and obtain saved evidence using
                # public reads only. Never repeat an already-started file snapshot.
                if not record.get('saved_log_capture_started') and client.is_connected:
                    try:
                        await saved_logs(hub, run, record, persist)
                        record['startup_classification'] = classifier.classify(run, record)
                    except Exception as capture_error:
                        record['saved_log_error_type'] = type(capture_error).__name__
                    persist()
                raise
        finally:
            record['initial_main_link_established'] = 'connect_response' in prelude.report
            record['initial_handshake_reply_received'] = 'handshake_response' in prelude.report
            record['initial_public_query_count'] = len(prelude.report['queries'])
            if auth is not None and auth.authentication_sent and not record.get('restart_transmission_begun'):
                try:
                    await auth.service(4664, 15)
                    require(await auth.service(4664, 0) == b'\0', 'Public logout required')
                    record['public_logout_verified'] = True
                except Exception as error:
                    record.setdefault('cleanup_errors', []).append('auth: '+type(error).__name__)
            for session in list(hub.sessions.values()):
                try:
                    await asyncio.wait_for(hub.close(session), timeout=2)
                except Exception as error:
                    record.setdefault('link_close_errors', []).append(type(error).__name__)
            try:
                await client.stop_notify(read.READ)
            except Exception as error:
                record.setdefault('cleanup_errors', []).append('notify: '+type(error).__name__)
            save(run/'initial-public-transport.json', prelude.report)
            record.update(logical_links=len(hub.used), unrouted_frames=hub.unrouted_frames,
                          pending_partial_frame_bytes=len(hub.decoder.buffer), restart_rpc_prepared=bool(auth and auth.restart_sent))
            persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if not args.execute:
        logs.audit()
        print('OFFLINE_ORDINARY_RESTART_CAPTURE_NO_HARDWARE')
        return 0
    image, _ = preparation()
    with read.NativeOperationGate(threading.Lock(), read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'), read.APP_PRIVATE/'native-activity.lock'):
        pico_absent()
        run = PRIVATE/('restart-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        record = dict(status='ORDINARY_RESTART_PENDING', blocks=[], after_blocks=[], firmware_actions=0,
                      motion_requests=0, operator_pin_requests=0, advanced_login_requests=0,
                      baseline_sha256=read.archive.BASE_SHA, plan_sha256=sha256(PLAN.read_bytes()).hexdigest())
        try:
            asyncio.run(asyncio.wait_for(execute(run, record, image), timeout=200))
            require(not record.get('cleanup_errors'), 'Capture cleanup is uncertain')
            code = 0
        except Exception as error:
            record.update(status='ORDINARY_RESTART_CAPTURE_STOPPED_NO_RETRY', error=type(error).__name__+': '+str(error))
            code = 1
        save(run/'result.json', {k: v for k, v in record.items() if not k.startswith('_')})
        print(json.dumps(dict(status=record['status'], run=str(run))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
