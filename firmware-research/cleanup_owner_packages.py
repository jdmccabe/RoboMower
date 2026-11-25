"""Fixed four-package storage rescue: archived owner bytes, never map/settings.

Default is offline. --check compares all eight remote SHA256 values without
deleting anything. --apply repeats fresh image/state/hash checks and removes
each exact obsolete upload once. Never replay a removal with an uncertain ACK.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import struct
import threading

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
import service_login_diagnostic as login
import early_restart_logging as observer
from ble_status import frame, valid_frame

read, trace, require = login.read, login.trace, login.require
PRIVATE = read.ROOT/'private/storage-recovery-20261118'
PLAN, BACKUPS = PRIVATE/'plan.json', PRIVATE/'local-backups.json'
PUBLIC = read.ROOT/'private/owner-updater-20261024/auth-artifacts/owner-public-key.der'
BASE_NAMES = ('cxu-aec4623d39abb64f', 'cxu-9ca3895de420ce7d',
              'cxu-2e1aa1ca0be4fbf2', 'cxu-500fc670a144a31f')
NAMES = frozenset(n+suffix for n in BASE_NAMES for suffix in ('.bin','.sig'))
SOURCES = tuple(sorted(set(login.SOURCES+observer.SOURCES+
    ('cleanup_owner_packages.py','test_cleanup_owner_packages.py'))))


def backups():
    manifest = json.loads(BACKUPS.read_text())
    entries = {row['name']:row for row in manifest['files']}
    require(len(manifest['files']) == len(entries) == 8 and set(entries) == NAMES, 'Exact eight obsolete files required')
    pub = PUBLIC.read_bytes()
    require(sha256(pub).hexdigest() == manifest['public_key_sha256']
            == '5747bb2fcb566f516684877bfc72d8a2a209936cb353862942ea0699739d0290', 'Owner public signing identity differs')
    key = serialization.load_der_public_key(pub)
    for name, row in entries.items():
        path = read.ROOT.parent/row['backup']
        require(path.resolve().is_relative_to((PRIVATE/'backups').resolve()), 'Backup must stay in fixed rescue folder')
        raw = path.read_bytes()
        require(len(raw) == row['bytes'] and sha256(raw).hexdigest() == row['sha256'], 'Local archived bytes changed')
    for name in BASE_NAMES:
        key.verify((read.ROOT.parent/entries[name+'.sig']['backup']).read_bytes(),
                   (read.ROOT.parent/entries[name+'.bin']['backup']).read_bytes(), padding.PKCS1v15(), hashes.SHA256())
    return entries


class CleanupSession(login.LoginSession):
    def __init__(self, client, record, entries, persist=lambda:None):
        super().__init__(client, record, persist)
        require(set(entries) == NAMES, 'Fixed obsolete upload set only')
        self.entries, self.remove_armed, self.removed = entries, None, set()
        self.allowed.update(((5826,1), b'\1\0\0'+n.encode()+b'\0') for n in NAMES)
        self.allowed.add(((4956,0), b'\0'))

    def prepare_request(self, packet):
        if valid_frame(packet) and packet[8] == 1 and len(packet) >= 20:
            op, data = struct.unpack_from('<HH',packet,12), packet[18:-2]
            require(op not in ((5014,6),(4562,0)), 'No log-save or restart replay')
            if op[0] == 4664: require(op[1] in (0,1,2,8,12,22), 'Public authentication observations only')
            if op == (4826,7):
                require(data[:1] == b'\0' and data[-1:] == b'\0', 'Volume0 and terminated exact name required')
                name = data[1:-1].decode('ascii')
                require(name in NAMES and name == self.remove_armed and name not in self.removed,
                        'One freshly claimed removal of an exact archived upload only')
                self.removed.add(name)
                self.allowed.add((op,data))
        return super().prepare_request(packet)

    async def native(self, operation, args=b''):
        request = frame(self.channel,b'\0\xaf'+struct.pack('<HHH',*operation,len(args))+args)
        response = await self.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',*operation))
        require(len(response)==int.from_bytes(response[17:19],'little')+21, 'Malformed native response')
        return response[16], response[19:-2]

    async def file_sha(self, name):
        require(name in NAMES, 'Fixed archived upload hash only')
        code, body = await self.native((5826,1),b'\1\0\0'+name.encode()+b'\0')
        require(code==0 and len(body)==36 and body[:4]==b'\x20\0\0\0', 'Remote SHA256 unavailable; no removal')
        return body[4:].hex()

    async def storage(self):
        code,body = await self.native((4956,0),b'\0')
        require(code==0 and len(body)==28, 'Seven-field volume0 info required')
        values = dict(zip(('total','used','blocks','freeBlocks','pageAlloc','pageDelete','retval'),struct.unpack('<6Ii',body)))
        require(values['retval']==0, 'Native volume-info error')
        return values


def preparation(apply=False):
    image = login.audit_authentication(); entries = backups(); plan=json.loads(PLAN.read_text())
    require(set(plan['sources'])==set(SOURCES), 'Complete cleanup source seal required')
    for name,digest in plan['sources'].items():
        require(sha256((read.ROOT/name).read_bytes()).hexdigest()==digest, 'Cleanup source changed: '+name)
    for name,digest in plan['proofs'].items():
        require(sha256((read.ROOT.parent/name).read_bytes()).hexdigest()==digest, 'Cleanup proof changed: '+name)
    if apply:
        require(not any((PRIVATE/('remove-'+name+'.json')).exists() for name in NAMES), 'Existing removal claim; never replay')
    return image,entries


async def execute(run, record, image, entries, apply):
    persist=lambda:trace.save(run/'result.json',record)
    async with read.BleakClient(read.BLEDevice(read.address(),'AM440 iQ',None),timeout=12,pair=False,
                               winrt={'use_cached_services':False,'address_type':'public'}) as client:
        s=CleanupSession(client,record,entries,persist);await client.start_notify(read.READ,s.receive)
        try:
            await asyncio.sleep(10);await s.read_status('Main',40,queries=observer.IDENTITY);observer.early.identity(s)
            await read.keep_awake(s);record['before']=await read.status_snapshot(s)
            record['pin_before']=trace.admit_challenge(record['before'])
            await observer.fingerprints(s,record['blocks'],image,persist)
            record['storage_before']=await s.storage();record['remote_hashes']={}
            for name in sorted(NAMES):
                actual=await s.file_sha(name)
                require(actual==entries[name]['sha256'], 'Remote bytes differ from signed backup; no removal')
                record['remote_hashes'][name]=actual;persist()
            record['all_archived_bytes_match']=True
            record['immediate_before']=await read.status_snapshot(s)
            require(trace.admit_challenge(record['immediate_before'])==record['pin_before'],'PIN/state changed before cleanup')
            record['removal_results']=[]
            if apply:
                for name in sorted(NAMES):
                    trace.durable_claim(PRIVATE/('remove-'+name+'.json'),dict(run=str(run),name=name,
                        sha256=entries[name]['sha256'],bytes=entries[name]['bytes'],plan_sha256=sha256(PLAN.read_bytes()).hexdigest(),
                        scope='One removal of signed obsolete upload whose remote SHA256 matches verified local backup; no replay'))
                    s.remove_armed=name
                    code,body=await s.native((4826,7),b'\0'+name.encode()+b'\0')
                    record['removal_results'].append(dict(name=name,result=code,reply_bytes=len(body)));persist()
                    require(code==0 and not body,'Removal unacknowledged; stop without replay')
                await asyncio.sleep(3)
            record['storage_after']=await s.storage()
            record['after']=await read.status_snapshot(s)
            require(trace.admit_challenge(record['after'])==record['pin_before'],'PIN/state changed after cleanup')
            record['status']='OBSOLETE_SIGNED_UPLOAD_REMOVALS_ACKNOWLEDGED' if apply else 'REMOTE_OBSOLETE_UPLOAD_HASHES_MATCH_LOCAL_SIGNED_BACKUPS_NO_REMOVALS'
        finally:
            await s.close_link();record['logical_close_verified']='close_link_response' in s.report
            await client.stop_notify(read.READ);persist()
    require(record['logical_close_verified'],'Public cleanup link close unverified')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--check',action='store_true');mode.add_argument('--apply',action='store_true');args=parser.parse_args(argv)
    if not(args.check or args.apply):backups();read.audit();print('OFFLINE_ARCHIVED_OBSOLETE_UPLOAD_CLEANUP_NO_HARDWARE');return 0
    image,entries=preparation(args.apply)
    with read.NativeOperationGate(threading.Lock(),read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'),read.APP_PRIVATE/'native-activity.lock'):
        run=PRIVATE/(('remove-' if args.apply else 'check-')+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
        record=dict(status='ARCHIVED_UPLOAD_CLEANUP_PENDING',blocks=[],firmware_actions=0,restart_commands=0,motion_requests=0,pin_requests=0,signature_requests=0,settings_writes=0)
        try:asyncio.run(asyncio.wait_for(execute(run,record,image,entries,args.apply),timeout=180));code=0
        except Exception as error:record.update(status='ARCHIVED_UPLOAD_CLEANUP_STOPPED_NO_RETRY',error_type=type(error).__name__);code=1
        trace.save(run/'result.json',record);print(json.dumps(dict(status=record['status'],run=str(run))));return code


if __name__=='__main__':raise SystemExit(main())
