"""One Service-only stock connection transaction; no hardware launch entrypoint.

The caller owns the native lease, current owner readiness and a bounded LAN
observer. This primitive neither installs firmware nor supplies a PIN helper.
"""
import asyncio
from copy import deepcopy
from hashlib import sha256
import struct

from ble_status import Session, frame
from ble_tls_trust_test import TrustSession, ORIGINAL
from ble_service_read import ServiceSession
from capture_firmware_preflight import (PreflightSession, definitions, status_snapshot,
                                        identity_again, VERSION)
from wifi_transport_capture import private_ipv4
from ram_flash_host import keep_awake
import wireless_verifier_host as verifier
import prepare_stock_wifi_service as patch


SERIAL = 123456789
IMAGE_SHA = '35b0e7e08f3239ea411d6244addf29cb46d3aa1311fc5f342e2e05517abbc506'
CHECK = (5296, 8)
OBSERVER_START_SECONDS, OBSERVER_RESULT_SECONDS, OBSERVER_CLOSE_SECONDS = 10, 45, 5


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def target_endpoint(bind, port):
    private_ipv4(bind)
    require(type(port) is int and 1024 <= port <= 65535, 'Private-LAN high port required')
    return bind.encode().ljust(100, b'\0')+struct.pack('<H', port)


class PrivatePackets(list):
    """Redact the transport trace while its one service login is in progress."""
    def __init__(self, session):
        super().__init__()
        self.session = session

    def append(self, value):
        super().append('<service authentication redacted>' if self.session.authenticating else value)


class ConnectionSession(PreflightSession):
    def __init__(self, client, target):
        super().__init__(client)
        require(len(target) == 102, 'Fixed endpoint width required')
        host, port = target[:100].split(b'\0', 1)[0].decode('ascii'), struct.unpack_from('<H', target, 100)[0]
        require(target_endpoint(host, port) == target, 'Canonical endpoint and zero padding required')
        self.target = target
        self.authenticating = self.auth_started = self.check_permitted = False
        self.counts = {}
        self.report['sent_packets'] = PrivatePackets(self)
        self.report['received_chunks'] = PrivatePackets(self)

    def prepare_request(self, packet):
        if packet[8] == 1:
            require(len(packet) >= 20 and packet[10] == 0, 'Expected one native RPC request')
            operation = struct.unpack_from('<HH', packet, 12)
            data = packet[18:-2]
            require(len(data) == int.from_bytes(packet[16:18], 'little'), 'Native request length differs')
            dynamic = {
                (4664, 10): data == b'\2', (4664, 11): len(data) == 256,
                (5296, 4): data in (ORIGINAL, self.target),
                CHECK: not data and self.check_permitted,
            }
            zero = {(4664, 0), (4664, 15), (4664, 22), (5296, 5), (5296, 7)}
            require((operation, data) in self.allowed or operation in zero and not data
                    or dynamic.get(operation, False), 'Outside the Service-only connection scope')
            key = (operation, data if operation == (5296, 4) else b'')
            if operation in ((4664, 10), (4664, 11), (4664, 15), (5296, 4), CHECK):
                require(self.counts.get(key, 0) == 0, 'An uncertain mutation/authentication cannot be replayed')
            self.counts[key] = self.counts.get(key, 0)+1
            require(sum(self.counts.values()) <= 450, 'Connection transaction RPC budget exceeded')
        else:
            require(packet[10:11] in (b'\x14', b'\x08', b'\x02'), 'Only native link setup/close permitted')
        return Session.prepare_request(self, packet)

    async def service(self, major, minor, data=b''):
        if (major, minor) == CHECK:
            require(self.check_permitted and not data, 'Connection request not armed')
            return await ServiceSession.command(self, major, minor, data)
        return await TrustSession.service(self, major, minor, data)

    async def authenticate_service(self, key):
        require(not self.auth_started, 'Only one service login attempt is permitted')
        self.auth_started = self.authenticating = True
        try:
            await TrustSession.authenticate_service(self, key)
        finally:
            self.authenticating = False


def admit(snapshot, login, *, after=False):
    rows, specs = snapshot['queries'], definitions()['methods']
    require(len(rows) == len(specs), 'Complete native preflight required')
    for row, spec in zip(rows, specs):
        gate = spec['gate']
        value = (row.get('values') or {}).get(gate['field'], {}).get('value')
        kind = bool if spec['outputs'][0][1] == 'bool' else int
        require(row.get('name') == spec['name'] and type(row.get('result')) is int and row['result'] == 0
                and type(value) is kind, 'Native preflight result or type differs')
        if gate['id'] == 'operator':
            # A local HMI login is harmless for this connection-only test.
            # PIN-after-STOP must still be off; no installer gate is changed.
            continue
        if after and gate['id'] == 'connection':
            # Read-only fingerprints already permit Idle with connection0/2.
            # A later installer must independently require disconnected0.
            require(value in (0, 2), 'Unexpected post-connection state')
            continue
        expected = login if gate['id'] == 'login' else gate.get('equals')
        require(value == expected if expected is not None else gate['minimum'] <= value <= gate['maximum'],
                'Required native condition failed: '+gate['id'])


async def verify(session, record, name, login):
    record[name+'_identity'] = await identity_again(session, SERIAL)
    snapshot = await status_snapshot(session)
    admit(snapshot, login, after=name == 'after')
    record[name+'_state'] = snapshot
    image = patch.build(patch.original.BASELINE.read_bytes())
    require(sha256(image).hexdigest() == IMAGE_SHA, 'Exact guarded connection image required')
    blocks = []
    for index, offset in enumerate(range(0, 0x200000, 0x4000)):
        if index % 16 == 0:
            await keep_awake(session)
        actual = await verifier.read_fingerprint(session, offset)
        require(actual == sha256(image[offset:offset+0x4000]).digest(), 'Installed image differs from candidate')
        blocks.append({'offset': offset, 'sha256': actual.hex()})
    verifier.check_blocks(blocks, image)
    record[name+'_blocks'] = blocks
    final = await status_snapshot(session)
    admit(final, login, after=name == 'after')
    record[name+'_final_state'] = final


async def check_connection(session, key, observer, record, persist):
    """Observer must start once, return a native version result, then close.

    The observer is an internal transport adapter, not a user-supplied report.
    Lost check/redirect replies trigger cleanup, never an automatic retry.
    """
    require(not record, 'A new connection transaction record is required')
    require(observer.target == session.target, 'Observer listener differs from the prepared mower endpoint')
    record.update(status='PREPARED_SERVICE_WIFI_CONNECTION', operator_pin_requests_sent=0,
                  redirect_claimed=False, check_claimed=False, endpoint_restored=False, logout_verified=False)
    primary = None
    cleanup = []
    try:
        await verify(session, record, 'before', 0)
        persist()
        await session.authenticate_service(key)
        require(await session.service(4664, 0) == b'\2', 'Service login was not established')
        require(await session.service(5296, 5) == ORIGINAL, 'Original vendor endpoint differs')
        await asyncio.wait_for(observer.start(), OBSERVER_START_SECONDS)
        current = await status_snapshot(session)
        admit(current, 2)
        record['before_redirect_state'] = current
        record['redirect_claimed'] = True
        persist()
        await session.service(5296, 4, session.target)
        require(await session.service(5296, 5) == session.target, 'Temporary endpoint readback differs')
        record['check_claimed'] = True
        persist()
        session.check_permitted = True
        try:
            await session.service(*CHECK)
        finally:
            session.check_permitted = False
        result = await asyncio.wait_for(observer.result(), OBSERVER_RESULT_SECONDS)
        require(type(result) is dict and result.get('status') == 'WIFI_VERSION_READ_VERIFIED'
                and result.get('version') == VERSION, 'Native LAN version was not observed')
        record['lan_result'] = deepcopy(result)
    except BaseException as error:
        # Cancellation and process-level exits must not fall through to a
        # success record. Cleanup runs once, then the original exception rises.
        primary = error
        record['error'] = type(error).__name__+': '+str(error)
    finally:
        if record['redirect_claimed']:
            try:
                current = await session.service(5296, 5)
                require(current in (ORIGINAL, session.target), 'Endpoint changed outside this transaction')
                if current != ORIGINAL:
                    await session.service(5296, 4, ORIGINAL)
                require(await session.service(5296, 5) == ORIGINAL, 'Endpoint restore readback differs')
                record['endpoint_restored'] = True
            except Exception as error:
                cleanup.append('endpoint: '+type(error).__name__+': '+str(error))
        else:
            record['endpoint_restored'] = True
        if session.auth_started:
            try:
                level = await session.service(4664, 0)
                require(level in (b'\0', b'\2'), 'Unexpected authorization at close')
                if level == b'\2':
                    await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Service logout readback differs')
                record['logout_verified'] = True
            except Exception as error:
                cleanup.append('logout: '+type(error).__name__+': '+str(error))
        else:
            record['logout_not_required'] = True
        try:
            await asyncio.wait_for(observer.close(), OBSERVER_CLOSE_SECONDS)
        except Exception as error:
            cleanup.append('observer: '+type(error).__name__+': '+str(error))
        if primary is None and not cleanup:
            try:
                await verify(session, record, 'after', 0)
            except Exception as error:
                cleanup.append('image/state: '+type(error).__name__+': '+str(error))
        record['cleanup_errors'] = cleanup
        record['status'] = ('SERVICE_WIFI_CONNECTION_UNCERTAIN' if cleanup else
                            'SERVICE_WIFI_CONNECTION_CANCELLED_CLEAN' if isinstance(primary, asyncio.CancelledError) else
                            'SERVICE_WIFI_CONNECTION_VERIFIED_CLEAN' if primary is None else
                            'SERVICE_WIFI_CONNECTION_FAILED_CLEAN')
        persist()
    if primary is not None:
        raise primary
    require(not cleanup, 'Connection cleanup or final verification is uncertain')
    return record
