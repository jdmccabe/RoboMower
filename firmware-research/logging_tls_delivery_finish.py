"""Complete the interrupted fixed-pair delivery without repeating large writes.

After fresh identity,128 image blocks and stationary PIN-off Service admission,
compare native SHA256 of the three retained signed source files. Create only
the fixed256-byte rollback signature if an exact-name listing proves absence.
Verify all four native hashes and public cleanup. No stage, restart, firmware,
acquisition, endpoint, TLS, PIN or motion change. Preserve the failed upload.
"""
import argparse
import asyncio
from hashlib import sha256
import json
import re
import struct
import threading

import logging_tls_install as install
import logging_socket_snapshot as common
from record_json import save

ROOT, PRIVATE = install.ROOT, install.PRIVATE / 'delivery-finish'
PLAN = PRIVATE / 'plan.json'
require, login = install.require, common.provision.login
FILES = {name: raw for mode in install.SPECS for name, raw in install.host.adapter().bundle(mode, signed=True)['files'].items()}
SIGNATURE = install.SPECS['restore'][0].removesuffix('.bin') + '.sig'
RETAINED = tuple(name for name in FILES if name != SIGNATURE)
require(len(RETAINED) == 3 and len(FILES[SIGNATURE]) == 256, 'Exact retained pair and one missing signature required')
signature_io = install.prior.isolated('collector_acquisition.py', '_exact_rollback_signature_readback')
signature_io.MARKER = SIGNATURE
signature_io.LOG_NAME = re.compile(r'(?!)')


class Session(common.Session):
    def __init__(self, client, record, persist):
        super().__init__(client, record, persist)
        self.allowed.update(((5826, 1), b'\1\0\0' + name.encode() + b'\0') for name in FILES)

    def prepare_request(self, packet):
        if packet[8] == 1 and len(packet) >= 20:
            op = struct.unpack_from('<HH', packet, 12)
            require(op not in common.common.ACQUIRE and op != common.profile.CONTROL,
                    'No acquisition/profile control in delivery completion')
            if op[0] == 4826:
                require(op[1] in (2, 3, 4, 5, 11, 12, 13), 'Only fixed signature file operations')
        return super().prepare_request(packet)

    async def file(self, minor, raw):
        if minor == 11:
            require(self.list_handle is None and raw == b'\0' + SIGNATURE.encode() + b'\0', 'Only exact signature existence listing')
        elif minor == 2:
            require(self.read_handle is self.write_handle is None and raw in (
                b'\0\1\0\0\0' + SIGNATURE.encode() + b'\0',
                b'\0\0\1\1\1' + SIGNATURE.encode() + b'\0'), 'Only fixed rollback signature open')
        else:
            require(minor in (3, 4, 5, 12, 13), 'No removal or other filesystem mutation')
            return await common.provision.Session.file(self, minor, raw)
        code, data = await self.once((4826, minor), raw)
        if code == 0:
            require(len(data) == 4, 'Exact native handle required')
            if minor == 11:
                self.list_handle = data
            elif raw[1] == 1:
                self.read_handle = data
            else:
                self.write_handle = data
        return code, data


async def native_hash(session, name):
    require(name in FILES, 'Only the four fixed signed sources')
    code, raw = await session.rpc((5826, 1), b'\1\0\0' + name.encode() + b'\0')
    require(code == 0 and len(raw) == 36 and raw[:4] == struct.pack('<I', 32), 'Complete successful native SHA256 required')
    digest = raw[4:].hex()
    require(digest == sha256(FILES[name]).hexdigest(), 'Native source hash differs; no overwrite/replay')
    return dict(name=name, bytes=len(FILES[name]), sha256=digest, verification='fresh_native_file_sha256')


async def signature_present(session):
    code, handle = await session.file(11, b'\0' + SIGNATURE.encode() + b'\0')
    require(code == 0, 'Exact signature existence check refused')
    try:
        code, raw = await session.file(13, handle)
        if (code, raw) == (1, b''):
            return False
        require(code == 0 and len(raw) >= 18 and raw[-1:] == b'\0'
                and raw[17:-1].decode('ascii') == SIGNATURE and raw[8] == 0,
                'Unexpected exact-name signature listing')
        require(await session.file(13, handle) == (1, b''), 'Extra signature listing row')
        return True
    finally:
        require(await session.file(12, handle) == (0, b''), 'Signature listing close refused')


async def write_signature(session, record, persist):
    login.trace.durable_claim(PRIVATE / 'signature-write-attempt.json', dict(scope='One creation of absent exact rollback signature',
        name=SIGNATURE, sha256=sha256(FILES[SIGNATURE]).hexdigest(), plan_sha256=sha256(PLAN.read_bytes()).hexdigest()))
    record['signature_create_sent'] = True
    persist()
    code, handle = await session.file(2, b'\0\0\1\1\1' + SIGNATURE.encode() + b'\0')
    require(code == 0 and len(handle) == 4, 'Signature create open refused')
    try:
        for offset in (0, 128):
            part = FILES[SIGNATURE][offset:offset + 128]
            require(await session.file(5, handle + struct.pack('<I', 128) + part) == (0, struct.pack('<I', 128)),
                    'Signature write not acknowledged; no replay')
    finally:
        require(await session.file(3, handle) == (0, b''), 'Signature write close refused')
    require(await signature_io.read_closed(session, SIGNATURE, 256) == FILES[SIGNATURE], 'Complete signature readback differs')
    record['signature_write_readback_verified'] = True
    persist()


def plan_data():
    install.preparation()
    failed = install.PRIVATE / 'upload-result.json'
    preserved = json.loads(failed.read_bytes())
    require(preserved['status'] == 'DELIVERY_STOPPED_NOT_STAGED_NO_RETRY' and preserved['error'] == 'BleakError: Not connected'
            and not preserved['delivery']['installer_staged'] and not preserved['delivery']['reset_requested'], 'Preserved pre-install loss required')
    observed = install.PRIVATE / 'post-upload-native-hash-v2/result.json'
    state = json.loads(observed.read_bytes())
    require(state['status'] == 'THREE_RETAINED_SIGNED_FILES_NATIVE_HASH_VERIFIED_PUBLIC_READINESS'
            and state['public_role_verified'] and state['close_verified']
            and {row['name'] for row in state['native_hashes']} == set(RETAINED), 'Fresh retained native hashes/public close required')
    checks = PRIVATE / 'checks.txt'
    text = checks.read_text().replace('\r\n', '\n')
    require('Ran 4 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Fixed completion checks required')
    names = ('logging_tls_delivery_finish.py', 'test_logging_tls_delivery_finish.py', 'logging_socket_snapshot.py',
             'logging_collector_transaction.py', 'collector_acquisition.py', 'service_login_diagnostic.py', 'record_json.py')
    return dict(scope=__doc__, sources={n: sha256((ROOT / n).read_bytes()).hexdigest() for n in names},
        files={n: sha256(raw).hexdigest() for n, raw in FILES.items()},
        proofs={str(p.relative_to(ROOT.parent)).replace('\\', '/'): sha256(p.read_bytes()).hexdigest()
                for p in (failed, observed, checks, install.PLAN)}, expected_current_image=install.BASE_SHA)


def preparation():
    require(json.loads(PLAN.read_bytes()) == plan_data(), 'Changed delivery completion sources/evidence')


async def execute(record):
    persist = lambda: save(PRIVATE / 'result.json', record)
    async with login.read.BleakClient(login.read.BLEDevice(login.read.address(), 'AM440 iQ', None), timeout=12,
            pair=False, winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = Session(client, record, persist)
        await client.start_notify(login.read.READ, session.receive)
        try:
            await asyncio.sleep(5)
            await login.authenticate_fixed(session, PRIVATE, record, persist, install.workers.before.read_bytes(),
                login.service_key(login.KEY_SOURCE), claim=PRIVATE / 'authentication-attempt.json',
                plan_digest=sha256(PLAN.read_bytes()).hexdigest(), required_pin=False)
            await common.common.ready(session)
            record['retained_native_hashes'] = [await native_hash(session, name) for name in RETAINED]
            present = await signature_present(session)
            record['signature_present_before'] = present
            persist()
            if not present:
                await common.common.ready(session)
                await write_signature(session, record, persist)
            record['files'] = [await native_hash(session, name) for name in FILES]
            record['all_four_native_hashes_verified'] = True
            record['status'] = 'EXACT_SIGNED_PAIR_NATIVE_HASH_VERIFIED_NOT_STAGED'
        finally:
            if session.signature_sent:
                await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Public logout required')
                record['public_logout_verified'] = True
            require(session.read_handle is session.write_handle is session.list_handle is None, 'Open handle remains')
            await session.close_link()
            record['close_verified'] = 'close_link_response' in session.report
            if client.is_connected:
                await client.stop_notify(login.read.READ)
            persist()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--prepare', action='store_true')
    group.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        with PLAN.open('x') as out:
            json.dump(plan_data(), out, indent=2)
        print('FIXED_RETAINED_DELIVERY_COMPLETION_PREPARED')
        return 0
    if not args.execute:
        print('OFFLINE_FIXED_DELIVERY_COMPLETION_NO_HARDWARE')
        return 0
    preparation()
    with login.read.NativeOperationGate(threading.Lock(), login.read.ReadOnlyJobs(login.read.APP_PRIVATE / 'observations.sqlite3'),
            login.read.APP_PRIVATE / 'native-activity.lock'):
        login.trace.durable_claim(PRIVATE / 'completion-attempt.json', dict(scope=__doc__, plan_sha256=sha256(PLAN.read_bytes()).hexdigest()))
        record = common.provision.initial_record()
        record.update(status='FIXED_DELIVERY_COMPLETION_PENDING', firmware_actions=0, movement_commands=0, restart_commands=0)
        try:
            asyncio.run(asyncio.wait_for(execute(record), 240))
            code = 0
        except Exception as error:
            record.update(status='FIXED_DELIVERY_COMPLETION_STOPPED_NO_REPLAY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(PRIVATE / 'result.json', record)
        print(json.dumps({k: record.get(k) for k in ('status', 'error', 'all_four_native_hashes_verified', 'public_logout_verified', 'close_verified')}))
        return code


if __name__ == '__main__':
    raise SystemExit(main())
