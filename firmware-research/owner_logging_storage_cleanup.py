"""Remove eight fixed, backed-up obsolete owner test pairs; offline by default.

Uses declared public filesystem APIs, never a vendor Service credential. Every
remote size/hash must match the signed local archive before any removal. No
firmware, settings, log, restart, motion, format or manual-GC operation exists.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

import logging_network_status_host as host
from native_delivery_ble_complete import FileSession, flow_control
from native_delivery_inspect import stat
from record_json import save

ROOT = host.package.ROOT
PRIVATE = host.package.PRIVATE / 'storage-cleanup-01'
BACKUPS, PLAN = PRIVATE / 'local-backups.json', PRIVATE / 'plan.json'
PUBLIC = ROOT / 'private/owner-updater-20261024/auth-artifacts/owner-public-key.der'
BASE_NAMES = ('cxu-aa8af0003475db46', 'cxu-619b83f406c8c02e', 'cxu-9f0db5c9c08a9b80',
              'cxu-3e906c259b50a90e', 'cxu-f0d60cbd9a6ca45d', 'cxu-da333bed6924a693',
              'cxu-9a8b42c38b4a8a05', 'cxu-e1fca3aad259424d')
NAMES = frozenset(n + suffix for n in BASE_NAMES for suffix in ('.bin', '.sig'))
PROTECTED = frozenset('cxu-' + n + suffix for n in
    ('bf74fa531cf04c04', 'dd753bdd36455597', 'f5e7c0843826a73f', 'fc6d965737359c87',
     '6cf3ac34903ce58c', 'b1a42aeca3a74e3b', '0270f2485a8e3913', 'b02c43fd088db45b')
    for suffix in ('.bin', '.sig'))
SOURCES = ('owner_logging_storage_cleanup.py', 'test_owner_logging_storage_cleanup.py',
           'logging_network_status_host.py', 'logging_network_status_package.py',
           'native_delivery_ble_complete.py', 'native_delivery_inspect.py',
           'owner_power_cycle.py', 'owner_operator_session.py', 'owner_operator_schema.json',
           'ble_status.py', 'capture_native_telemetry.py', 'record_json.py')
READS = frozenset(((4956, 0), (4956, 3), (4826, 9), (5826, 1)))


def admit_files(state):
    """Public file cleanup neither restarts nor changes PIN protection.

    Retain all owner stationary/power/FOTA/battery/role gates. The canonical
    PIN preference may be on or off; the firmware installer remains stricter.
    """
    host.owner.admit(state, 0)


def backups():
    doc = json.loads(BACKUPS.read_bytes())
    entries = {r['name']: r for r in doc['files']}
    host.owner.require(len(doc['files']) == len(entries) == 16 and set(entries) == NAMES
        and set(doc['protected_names']) == PROTECTED and not NAMES.intersection(PROTECTED),
        'Exact sixteen obsolete files must exclude all current/protected sources.')
    pub = PUBLIC.read_bytes()
    host.owner.require(sha256(pub).hexdigest() == doc['public_key_sha256'] ==
        '5747bb2fcb566f516684877bfc72d8a2a209936cb353862942ea0699739d0290', 'Existing owner signing identity differs.')
    contents = {}
    for name, row in entries.items():
        path = (ROOT.parent / row['backup']).resolve(strict=True)
        host.owner.require(path == (PRIVATE / 'backups' / name).resolve(), 'Backup escaped the fixed archive.')
        raw = path.read_bytes()
        host.owner.require(len(raw) == row['bytes'] and sha256(raw).hexdigest() == row['sha256'],
                           'Archived bytes changed: ' + name)
        contents[name] = raw
    key = serialization.load_der_public_key(pub)
    for name in BASE_NAMES:
        key.verify(contents[name + '.sig'], contents[name + '.bin'], padding.PKCS1v15(), hashes.SHA256())
    return entries


def preparation():
    host.owner.audit_metadata()
    entries = backups()
    image = host.package.assets('diagnostic')['before']
    methods = host.owner.method_index(host.owner.model())
    for op in READS | {(4826, 7), (4826, 11), (4826, 12), (4826, 13)}:
        row, = methods[op]
        host.owner.require('IAUTHENTICAITON_LEVEL_NONE' in row['loginLevels'], 'Declared public API required.')
    return dict(image_sha256=sha256(image).hexdigest(), archive_sha256=sha256(BACKUPS.read_bytes()).hexdigest(),
                sources={n: sha256((ROOT / n).read_bytes()).hexdigest() for n in SOURCES},
                names=sorted(entries), protected=sorted(PROTECTED), minimum_battery=25,
                pin_preference='Observed on/off only; never changed by file cleanup.',
                scope='One removal per exact obsolete signed backup, after fresh identity/image/state/stat/hash proof. No replay.')


class CleanupSession(host.owner.CycleSession):
    def __init__(self, client, entries):
        super().__init__(client)
        host.owner.require(set(entries) == NAMES and not NAMES.intersection(PROTECTED), 'Fixed obsolete archive only.')
        self.entries = entries
        self.flow = flow_control(client.services.get_characteristic(host.install.WRITE).properties)
        self.inspection = {x for x in self.allowed if x[0] == (5826, 1)}
        self.verified, self.removed = set(), set()
        self.remove_armed, self.remove_until = None, 0
        self.listing = None
        self.listing_name = None
        self.listing_read = False
        self.closed_listings = set()

    def arm_remove(self, name, state):
        admit_files(state)
        host.owner.require(self.identity_verified and self.image_verified and self.verified == NAMES
            and name in NAMES and name not in self.removed and self.remove_armed is None,
            'Full image, all remote signed bytes and fresh stationary state required.')
        self.remove_armed, self.remove_until = name, time.monotonic() + 5

    def prepare_request(self, packet):
        if host.install.valid_frame(packet) and packet[8] == 1 and len(packet) >= 20:
            op, data = tuple(struct.unpack_from('<HH', packet, 12)), packet[18:-2]
            host.owner.require(op not in ((4664, 4), (4664, 10), (4664, 11), (4664, 15), host.owner.CYCLE),
                               'Public cleanup cannot authenticate or restart.')
            if op[0] in (4826, 4956) or op == (5826, 1):
                host.owner.require(self.identity_verified and (self.image_verified or
                    op == (5826, 1) and (op, data) in self.allowed), 'Owner identity/full image required.')
                allowed = op in ((4956, 0), (4956, 3)) and data == b'\0'
                if op in ((4826, 9), (5826, 1)):
                    prefix = b'\0' if op == (4826, 9) else b'\1\0\0'
                    allowed = data in {prefix + n.encode() + b'\0' for n in NAMES}
                    allowed |= op == (5826, 1) and (op, data) in self.allowed
                elif op == (4826, 7):
                    name = self.remove_armed
                    allowed = (name in NAMES and name not in self.removed and self.verified == NAMES
                               and time.monotonic() <= self.remove_until and data == b'\0' + name.encode() + b'\0')
                    host.owner.require(allowed, 'One freshly claimed archived-file removal only.')
                    self.removed.add(name)  # Includes an uncertain reply; never retry.
                    self.remove_armed = None
                elif op == (4826, 11):
                    allowed = (self.listing is None and data in
                               {b'\0' + n.encode() + b'\0' for n in self.removed})
                elif op in ((4826, 12), (4826, 13)):
                    allowed = self.listing is not None and data == self.listing
                    if op == (4826, 13):
                        allowed &= not self.listing_read
                        self.listing_read = True
                    elif allowed:
                        self.closed_listings.add(self.listing)
                        self.listing = None  # Close only once, including lost replies.
                host.owner.require(allowed, 'Filesystem operation outside fixed public cleanup scope.')
                standing = (op, data) in self.allowed
                self.allowed.add((op, data)); self.inspection.add((op, data))
                try:
                    return super().prepare_request(packet)
                finally:
                    # Keep only the original image hashes in the standing allowlist.
                    if not standing:
                        self.allowed.discard((op, data))
        return super().prepare_request(packet)

    async def exchange(self, *args):
        return await FileSession.exchange(self, *args)

    async def raw(self, op, data):
        request = host.install.frame(self.channel, b'\0\xaf' + struct.pack('<HHH', *op, len(data)) + data)
        reply = await self.exchange(request, lambda p: len(p) >= 21 and
                                    p[10:16] == b'\1\xaf' + struct.pack('<HH', *op))
        host.owner.require(len(reply) == 21 + int.from_bytes(reply[17:19], 'little'), 'Exact response width required.')
        return reply[16], reply[19:-2]

    async def storage(self):
        code, raw = await self.raw((4956, 0), b'\0')
        host.owner.require(code == 0 and len(raw) == 28, 'Exact volume0 capacity required.')
        values = dict(zip(('total', 'used', 'blocks', 'free_blocks', 'pages_allocated', 'pages_deleted', 'result'),
                          struct.unpack('<6Ii', raw)))
        host.owner.require(values['result'] == 0, 'Native filesystem capacity error.')
        return values

    async def verify_file(self, name):
        host.owner.require(name in NAMES, 'Only archived obsolete files may be hashed.')
        path = b'\0' + name.encode() + b'\0'
        before = await self.rpc((4826, 9), path)
        row = stat(before, name)
        host.owner.require(row['bytes'] == self.entries[name]['bytes'], 'Remote size differs; no removal.')
        digest = await self.rpc((5826, 1), b'\1\0\0' + name.encode() + b'\0')
        host.owner.require(digest == struct.pack('<I', 32) + bytes.fromhex(self.entries[name]['sha256']),
                           'Remote hash differs from signed backup; no removal.')
        host.owner.require(await self.rpc((4826, 9), path) == before, 'Remote file changed while hashing.')
        self.verified.add(name)
        return dict(name=name, **row, sha256=digest[4:].hex())

    async def absent(self, name):
        code, handle = await self.raw((4826, 11), b'\0' + name.encode() + b'\0')
        host.owner.require(code == 0 and len(handle) == 4 and any(handle), 'Absence listing open unconfirmed.')
        self.listing, self.listing_name, self.listing_read = handle, name, False
        try:
            code, raw = await self.raw((4826, 13), handle)
            host.owner.require(code == 1 and raw == b'', 'Removed file remains listed.')
        finally:
            code, raw = await self.raw((4826, 12), handle)
            host.owner.require(code == 0 and raw == b'', 'Absence listing close unconfirmed; no retry.')


async def capture(run, record, entries, apply):
    persist = lambda: save(run / 'result.json', record)
    image = host.package.assets('diagnostic')['before']
    device = host.install.BLEDevice(host.owner.ADDRESS, 'AM440 iQ', None)
    record['hardware_contacted'] = True; persist()
    async with host.install.BleakClient(device, timeout=12, pair=False,
            winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = CleanupSession(client, entries); record['transport'] = session.report
        await client.start_notify(host.install.READ, session.receive)
        try:
            await asyncio.sleep(5); await host.owner.identity(session); await session.rpc((4674, 2))
            record['before'] = await host.owner.snapshot(session); admit_files(record['before'])
            record['blocks'] = []; await host.owner.fingerprints(session, image, record['blocks'], persist)
            record['storage_before'] = await session.storage()
            record['remote_files'] = []
            for name in sorted(NAMES):
                await session.rpc((4674, 2))
                record['remote_files'].append(await session.verify_file(name)); persist()
            record['removal_results'] = []
            if apply:
                for name in sorted(NAMES):
                    state = await host.owner.snapshot(session)
                    session.arm_remove(name, state)
                    host.install.claim(PRIVATE, 'remove-' + name + '.json',
                        dict(run=str(run), name=name, sha256=entries[name]['sha256'], bytes=entries[name]['bytes'],
                             plan_sha256=sha256(PLAN.read_bytes()).hexdigest(), replay_allowed=False, at=host.install.now()))
                    record.setdefault('removal_attempts', []).append(name); persist()
                    code, raw = await session.raw((4826, 7), b'\0' + name.encode() + b'\0')
                    host.owner.require(code == 0 and raw == b'', 'Removal unconfirmed; no replay.')
                    record['removal_results'].append(dict(name=name, acknowledged=True)); persist()
                    await session.absent(name)
                    record['removal_results'][-1]['absence_verified'] = True; persist()
            record['storage_after'] = await session.storage()
            record['after'] = await host.owner.snapshot(session); admit_files(record['after'])
            record['status'] = ('FIXED_OBSOLETE_OWNER_UPLOADS_REMOVED_AND_ABSENT' if apply else
                                'FIXED_OBSOLETE_OWNER_UPLOADS_MATCH_SIGNED_BACKUPS_NO_REMOVAL')
        finally:
            await session.close_link(); record['link_close_verified'] = 'close_link_response' in session.report
            if client.is_connected:
                await client.stop_notify(host.install.READ)
            persist()
    host.owner.require(record['link_close_verified'], 'Public cleanup link close unconfirmed; no replay.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--prepare', action='store_true'); mode.add_argument('--check', action='store_true')
    mode.add_argument('--apply', action='store_true'); parser.add_argument('--run', type=Path)
    args = parser.parse_args(argv)
    plan = preparation()
    if args.prepare:
        host.install.claim(PRIVATE, 'plan.json', plan)
        print('FIXED_PUBLIC_OWNER_CLEANUP_PREPARED_NO_HARDWARE'); return 0
    if not (args.check or args.apply):
        print('OFFLINE_FIXED_SIGNED_BACKUPS_VERIFIED_NO_HARDWARE'); return 0
    host.owner.require(json.loads(PLAN.read_bytes()) == plan, 'Cleanup sources or signed archives changed.')
    host.owner.require(not any((PRIVATE / ('remove-' + n + '.json')).exists() for n in NAMES),
                       'An existing removal claim forbids replay; inspect saved results.')
    run = args.run.resolve() if args.run else None
    host.owner.require(run is not None and run.is_relative_to((PRIVATE / 'execution').resolve()) and not run.exists(),
                       'New fixed private cleanup run required.')
    run.mkdir(parents=True)
    record = dict(status='FIXED_OWNER_CLEANUP_PENDING', started_at=host.install.now(), apply=args.apply,
                  hardware_contacted=False, pin_requests=0, firmware_requests=0, settings_requests=0,
                  motion_requests=0, restart_requests=0, garbage_collection_requests=0, encryption_added=False)
    try:
        with host.owner.NativeOperationGate(threading.Lock(), host.owner.ReadOnlyJobs(host.owner.APP_PRIVATE / 'observations.sqlite3'),
                                            host.owner.APP_PRIVATE / 'native-activity.lock'):
            asyncio.run(asyncio.wait_for(capture(run, record, backups(), args.apply), 600))
    except Exception as error:
        record.update(status='FIXED_OWNER_CLEANUP_STOPPED_NO_REPLAY', error_type=type(error).__name__,
                      error_message=str(error)[:180])
    record['finished_at'] = host.install.now(); save(run / 'result.json', record)
    print(json.dumps(dict(status=record['status'], removed=len(record.get('removal_results', [])), result=str(run / 'result.json'))))
    return int(record['status'] not in ('FIXED_OBSOLETE_OWNER_UPLOADS_REMOVED_AND_ABSENT',
                                       'FIXED_OBSOLETE_OWNER_UPLOADS_MATCH_SIGNED_BACKUPS_NO_REMOVAL'))


if __name__ == '__main__':
    raise SystemExit(main())
