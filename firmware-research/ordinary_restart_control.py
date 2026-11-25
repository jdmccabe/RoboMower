"""One ordinary restart with qualified direct Service login and early logs.

No installer, firmware, PIN/settings, navigation or motor command. Public
post-restart logging reuses the bounded observer and frozen startup classifier.
The earlier failed driver and all consumed claims remain unusable.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import struct
import threading
import time

import service_login_diagnostic as login
import early_restart_logging as observer
from ble_status import frame, valid_frame
from inert_handoff_host import send_restart_once

read, trace, require = login.read, login.trace, login.require
PRIVATE = read.ROOT/'private/ordinary-restart-after-storage-20261119'
PLAN, AUTH_CLAIM, RESTART_CLAIM = (PRIVATE/name for name in
    ('plan.json', 'authentication-attempt.json', 'restart-attempt.json'))
SOURCES = tuple(sorted(set(login.SOURCES + observer.SOURCES +
    ('ordinary_restart_control.py', 'test_ordinary_restart_control.py'))))
PROOFS = ('docs/verification/service-login-live-2026-11-18.json',
          'docs/verification/early-protocol-log-attach-live-2026-11-15.json',
          'docs/verification/native-autofota-baseline-cleanup-live-2026-11-15.json',
          'firmware-research/private/ordinary-restart-after-storage-20261119/source-bound-checks.json',
          'docs/verification/native-log-persistence-live-2026-11-19.json',
          'docs/verification/owner-upload-storage-cleanup-live-2026-11-18.json')


class ControlSession(login.LoginSession):
    """Only two public readiness getters and one separately armed reset added."""
    def __init__(self, client, record, persist=lambda: None):
        super().__init__(client, record, persist)
        self.allowed.update(((op, b'') for op in ((4586, 1), (5296, 27))))
        self.restart_armed, self.restart_sent = False, False

    def prepare_request(self, packet):
        if valid_frame(packet) and packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
            if struct.unpack_from('<HH', packet, 12) == (4562, 0):
                require(self.restart_armed and not self.restart_sent and not packet[18:-2],
                        'One freshly claimed ordinary restart only')
                self.restart_sent = True
                self.allowed.add(((4562, 0), b''))
        return super().prepare_request(packet)

    async def readiness_byte(self, operation):
        require(operation in ((4586, 1), (5296, 27)), 'Fixed public readiness getters only')
        request = frame(self.channel, b'\0\xaf'+struct.pack('<HHH', *operation, 0))
        reply = await self.exchange(request, lambda p: len(p) >= 21
                                    and p[10:16] == b'\1\xaf'+struct.pack('<HH', *operation))
        require(len(reply) == 22 and reply[16] == 0 and reply[17:19] == b'\1\0',
                'Readiness result or size differs')
        value = reply[19]
        require(value in (0, 1) if operation == (5296, 27) else value in range(5),
                'Readiness enum/boolean malformed')
        return value


def preparation():
    image = login.audit_authentication()
    model = json.loads(read.archive.MODEL.read_text())['body']['methods']
    for operation, family, command in (((4586, 1), 'MowerApp', 'GetMode'),
                                        ((5296, 27), 'Fota', 'IsReady'),
                                        ((4562, 0), 'SystemRestart', 'NormalRestart')):
        row = next(m for m in model if m['family'] == family and m['command'] == command)
        protocol = {p['key']: int(p['value']) for p in row['protocol']}
        require(not row['inParams'] and (protocol['msgType'], protocol['subCmd']) == operation,
                'Ordinary restart/readiness metadata differs')
        if operation == (4562, 0):
            require(not row['outParams'] and 'IAUTHENTICATION_LEVEL_SERVICE' in row['loginLevels'],
                    'Existing Service-only restart required')
        else:
            expected = dict(name='modeOfOperation', type='tIMowerApp_MowerMode', tags=['Attribute:Mode']) \
                if operation == (4586, 1) else dict(name='ready', type='bool', tags=['Attribute:IsReady'])
            require(row['outParams'] == [expected] and 'IAUTHENTICAITON_LEVEL_NONE' in row['loginLevels'],
                    'Exact public readiness output required')
    plan = json.loads(PLAN.read_text())
    require(set(plan['sources']) == set(SOURCES), 'Complete control source seal required')
    require(set(plan['proofs']) == set(PROOFS), 'Complete control evidence seal required')
    for name, digest in plan['sources'].items():
        require(sha256((read.ROOT/name).read_bytes()).hexdigest() == digest, 'Control source changed: '+name)
    for name, digest in plan['proofs'].items():
        require(sha256((read.ROOT.parent/name).read_bytes()).hexdigest() == digest, 'Control proof changed: '+name)
    require(not AUTH_CLAIM.exists() and not RESTART_CLAIM.exists(), 'Used control claim; never replay')
    cleanup = json.loads((read.ROOT.parent/PROOFS[2]).read_text())
    require(cleanup['owned_invalidation_acknowledged'] is True
            and cleanup['current_image_sha256'] == read.archive.BASE_SHA,
            'Owned installer cleanup and exact baseline provenance required')
    login.matching_key(image, login.service_key(login.KEY_SOURCE))
    return image


def admit_after(snapshot, record):
    require(trace.admit_quiescent(snapshot, 0) == record['pin_before'],
            'PIN preference changed after ordinary restart')
    record['public_state_and_pin_unchanged'] = True


def handoff_to_hub(hub, session, receiver):
    """Change only the parser after the one reset transmission; keep partial bytes."""
    require(receiver[0] is session and session.client is hub.client and not hub.decoder.buffer,
            'Direct parser required before restart handoff')
    hub.decoder.buffer.extend(session.buffer)
    session.buffer.clear()
    receiver[0] = hub


async def execute(run, record, image):
    def persist():
        trace.save(run/'result.json', {k: v for k, v in record.items() if not k.startswith('_')})
    key = login.service_key(login.KEY_SOURCE)
    digest = sha256(PLAN.read_bytes()).hexdigest()
    async with read.BleakClient(read.BLEDevice(read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                               winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        hub = observer.early.MainLinks(client)
        prelude = observer.LogFiles(client)
        hub.register(prelude)
        receiver, auth = [prelude], None
        await client.start_notify(read.READ, lambda sender, data: receiver[0].receive(sender, data))
        try:
            await asyncio.sleep(10)
            await prelude.read_status('Main', 40, queries=observer.IDENTITY)
            observer.early.identity(prelude)
            await read.keep_awake(prelude)
            await prelude.list_files()
            files = prelude.report['files']
            trace.save(run/'files-before.json', files)
            record['baseline_files'] = [dict(row) for row in files]
            record['baseline_files_observed_at'] = datetime.now(timezone.utc).isoformat()
            record['baseline_log_sequence'] = observer.last_log(files)
            require(record['baseline_log_sequence'] >= 0, 'Known startup log watermark required')
            await hub.close(prelude)
            auth = ControlSession(client, record, persist)
            hub.register(auth)
            require(not prelude.buffer, 'Unfinished prelude notification; stop before authentication')
            receiver[0] = auth
            record['phase'] = 'fixed_direct_service_login'
            persist()
            await login.authenticate_fixed(auth, run, record, persist, image, key,
                                           claim=AUTH_CLAIM, plan_digest=digest)
            record['phase'] = 'ordinary_restart_preflight'
            record['before_restart'] = await read.status_snapshot(auth)
            require(trace.admit_quiescent(record['before_restart'], 2) == record['pin_before'],
                    'PIN preference changed before restart')
            record['mode_before_restart'] = await auth.readiness_byte((4586, 1))
            # Mode is the saved Auto/Home/etc. configuration, not the runtime
            # Operating state. Retain the qualified native Paused/Stopped,
            # driver0 and error0 gates; do not change the owner's mode.
            record['fota_ready_before_restart'] = await auth.readiness_byte((5296, 27))
            require(record['fota_ready_before_restart'] == 1, 'FOTA module not ready')
            record['restart_identity'] = await read.identity_again(auth, read.SERIAL)
            trace.durable_claim(RESTART_CLAIM, dict(run=str(run), plan_sha256=digest,
                scope='One NormalRestart with early public logs; no installer/FW/PIN/settings/motion; no replay'))
            auth.restart_armed = True
            record['_restart_ns'] = time.monotonic_ns()
            try:
                await send_restart_once(auth, record, persist)
            except Exception as error:
                record['restart_send_error_type'] = type(error).__name__
                persist()
                if not record.get('restart_transmission_begun'):
                    raise
            handoff_to_hub(hub, auth, receiver)
            await asyncio.sleep(0.5)
            try:
                await observer.observe(hub, run, record, persist, image,
                                       admit_after=lambda snapshot: admit_after(snapshot, record))
            except Exception as error:
                record['observation_error_type'] = type(error).__name__
                persist()
                if not record.get('saved_log_capture_started') and client.is_connected:
                    try:
                        await observer.saved_logs(hub, run, record, persist)
                        record['startup_classification'] = observer.classifier.classify(run, record)
                    except Exception as capture_error:
                        record['saved_log_error_type'] = type(capture_error).__name__
                    persist()
                raise
            final = login.LoginSession(client, record, persist)
            await observer.identified(hub, final)
            require(await final.service(4664, 0) == b'\0', 'Public role required after restart')
            raw = await final.service(4664, 22)
            require(len(raw) == 16, 'Four final auth counters required')
            record['attempts_after'] = list(struct.unpack('<4I', raw))
            require(record['attempts_after'] == record['attempts_before'], 'Authentication counters changed')
            record['auth_counters_unchanged'] = True
            await hub.close(final)
        finally:
            if auth is not None and auth.signature_sent and not record.get('restart_transmission_begun'):
                try:
                    role = await auth.service(4664, 0)
                    require(role in (b'\0', b'\2'), 'Unexpected pre-reset cleanup role')
                    if role == b'\2':
                        await auth.service(4664, 15)
                    require(await auth.service(4664, 0) == b'\0', 'Public logout required')
                    record['public_logout_verified'] = True
                    raw = await auth.service(4664, 22)
                    require(len(raw) == 16, 'Four cleanup auth counters required')
                    record['attempts_after'] = list(struct.unpack('<4I', raw))
                    require(record['attempts_after'] == record['attempts_before'], 'Auth counters changed')
                    record['cleanup_state'] = await read.status_snapshot(auth)
                    admit_after(record['cleanup_state'], record)
                    record['auth_counters_unchanged'] = True
                except Exception as error:
                    record.setdefault('cleanup_errors', []).append('auth: '+type(error).__name__)
            # Once reset transmission begins, the obsolete Main link is not
            # closed again; closing it cannot establish the new processor state.
            if auth is not None and record.get('restart_transmission_begun'):
                hub.sessions.pop(auth.channel, None)
            for session in list(hub.sessions.values()):
                try:
                    await asyncio.wait_for(hub.close(session), timeout=2)
                except Exception as error:
                    record.setdefault('link_close_errors', []).append(type(error).__name__)
            try:
                await client.stop_notify(read.READ)
            except Exception as error:
                record.setdefault('cleanup_errors', []).append('notify: '+type(error).__name__)
            record.update(logical_links=len(hub.used), unrouted_frames=hub.unrouted_frames,
                          restart_rpc_prepared=bool(auth and auth.restart_sent))
            persist()
    require(not record.get('cleanup_errors') and not record.get('link_close_errors')
            and record.get('public_state_and_pin_unchanged') and record.get('auth_counters_unchanged')
            and not record.get('metadata_overflow'), 'Ordinary control cleanup or observation incomplete')
    record['status'] = 'ORDINARY_RESTART_EXACT_BASELINE_EARLY_LOGS_VERIFIED_NO_PIN_OR_PICO'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if not args.execute:
        trace.audit()
        print('OFFLINE_ORDINARY_RESTART_CONTROL_NO_HARDWARE')
        return 0
    image = preparation()
    with read.NativeOperationGate(threading.Lock(), read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'), read.APP_PRIVATE/'native-activity.lock'):
        observer.pico_absent()
        run = PRIVATE/('restart-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        record = dict(status='ORDINARY_RESTART_CONTROL_PENDING', blocks=[], after_blocks=[], firmware_actions=0,
                      motion_requests=0, operator_pin_requests=0, settings_writes=0,
                      baseline_sha256=read.archive.BASE_SHA, plan_sha256=sha256(PLAN.read_bytes()).hexdigest())
        try:
            asyncio.run(asyncio.wait_for(execute(run, record, image), timeout=210))
            code = 0
        except Exception as error:
            record.update(status='ORDINARY_RESTART_CONTROL_STOPPED_NO_RETRY', error_type=type(error).__name__)
            code = 1
        trace.save(run/'result.json', {k: v for k, v in record.items() if not k.startswith('_')})
        print(json.dumps(dict(status=record['status'], run=str(run))))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
