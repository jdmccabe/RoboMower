"""Durable native log inbox, shared read-only with the PC app.

The received gzip, decoded history and source identities commit in one SQLite
transaction. An ACK is never issued for a partial import or conflicting sample.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

from .collector_decode import decode, WHEEL_PROFILE
from .collector_protocol import PROFILE_SHA256, decode_file, encode_ack
from .onboard_protocol import AuthenticationError, ProtocolError
from .onboard_store import OnboardConflict, OnboardFull


@dataclass(frozen=True)
class CollectorProfile:
    mower_id: str
    serial: int
    key: bytes = field(repr=False)
    profile_sha256: bytes = PROFILE_SHA256


def canonical(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(',', ':'))


class CollectorStore:
    def __init__(self, path, *, readonly=False, max_bytes=4*1024**3, max_files=200000, max_samples=2000000):
        self.path = Path(path)
        self.readonly = readonly
        self.max_bytes, self.max_files, self.max_samples = max_bytes, max_files, max_samples
        if any(type(n) is not int or n < 1 for n in (max_bytes, max_files, max_samples)):
            raise ValueError('Positive native inbox quotas required.')
        if readonly:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS collector_devices(device BLOB PRIMARY KEY,mower_id TEXT NOT NULL,serial INTEGER NOT NULL,profile BLOB NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS collector_files(device BLOB NOT NULL,digest BLOB NOT NULL,file_number TEXT NOT NULL,received_at TEXT NOT NULL,sample_count INTEGER NOT NULL,raw_ms_span INTEGER,raw BLOB NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(device,digest))')
            db.execute('CREATE INDEX IF NOT EXISTS collector_receipts ON collector_files(device,received_at)')
            self._samples_schema(db)
            self._accounting(db)
            db.execute('CREATE TABLE IF NOT EXISTS collector_clock_anchors('
                       'device BLOB NOT NULL,boot INTEGER NOT NULL,reset INTEGER NOT NULL,epoch INTEGER NOT NULL,'
                       'cycle INTEGER NOT NULL,ms_raw INTEGER NOT NULL,st_raw INTEGER NOT NULL,'
                       'offset_lower_ms INTEGER NOT NULL,offset_upper_ms INTEGER NOT NULL,'
                       'cutter_x INTEGER NOT NULL,cutter_y INTEGER NOT NULL,observed_at TEXT NOT NULL,'
                       'PRIMARY KEY(device,boot,reset,epoch,cycle))')

    @staticmethod
    def _accounting(db):
        # Reconcile once per writer startup. Each subsequent transaction pays
        # only for the records it adds. SQLite rolls back counters with data.
        db.execute('CREATE TABLE IF NOT EXISTS collector_usage(id INTEGER PRIMARY KEY CHECK(id=1),files INTEGER,samples INTEGER,bytes INTEGER)')
        files,size=db.execute('SELECT COUNT(*),COALESCE(SUM(length(raw)+length(payload)),0) FROM collector_files').fetchone()
        samples,extra=db.execute('SELECT COUNT(*),COALESCE(SUM(length(payload)),0) FROM collector_samples').fetchone()
        db.execute('INSERT OR REPLACE INTO collector_usage VALUES(1,?,?,?)',(files,samples,size+extra))
        for name in ('files','samples'):
            def cost(row):
                return f'length({row}.payload)' + (f'+length({row}.raw)' if name=='files' else '')
            for event,delta,expr in [('INSERT',1,cost('NEW')),('DELETE',-1,'-('+cost('OLD')+')'),
                                     ('UPDATE',0,cost('NEW')+'-('+cost('OLD')+')')]:
                db.execute(f'CREATE TRIGGER IF NOT EXISTS collector_usage_{name}_{event} AFTER {event} ON collector_{name} '
                           f'BEGIN UPDATE collector_usage SET {name}={name}+({delta}),bytes=bytes+({expr}) WHERE id=1; END')

    @staticmethod
    def _samples_schema(db):
        definition = ('CREATE TABLE collector_samples(device BLOB NOT NULL,boot INTEGER NOT NULL,reset INTEGER NOT NULL,'
                      'epoch INTEGER NOT NULL DEFAULT 0,cycle INTEGER NOT NULL,received_at TEXT NOT NULL,'
                      'file_digest BLOB NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(device,boot,reset,epoch,cycle))')
        columns = [row[1] for row in db.execute('PRAGMA table_info(collector_samples)')]
        if not columns:
            db.execute(definition)
        elif 'epoch' not in columns:
            # The surrounding explicit transaction includes DDL and data copy.
            # Existing source bytes and legacy session IDs remain unchanged.
            db.execute('ALTER TABLE collector_samples RENAME TO collector_samples_before_epochs')
            db.execute(definition)
            fields = 'device,boot,reset,cycle,received_at,file_digest,payload'
            db.execute('INSERT INTO collector_samples ('+fields+') SELECT '+fields+' FROM collector_samples_before_epochs')
            if (db.execute('SELECT COUNT(*) FROM collector_samples').fetchone() !=
                db.execute('SELECT COUNT(*) FROM collector_samples_before_epochs').fetchone() or
                db.execute('SELECT '+fields+' FROM collector_samples_before_epochs EXCEPT SELECT '+fields+' FROM collector_samples').fetchone()):
                raise OnboardConflict('Recording-segment migration did not preserve prior samples.')
            db.execute('DROP TABLE collector_samples_before_epochs')
        db.execute('CREATE INDEX IF NOT EXISTS collector_sample_cycle_lookup ON collector_samples(device,boot,reset,cycle)')
        db.execute('CREATE INDEX IF NOT EXISTS collector_sample_file_lookup ON collector_samples(device,boot,reset,file_digest,epoch,cycle)')

    @staticmethod
    def _sample(db, packet, sample, now):
        base = (packet.device, *sample['boot_identity'])
        payload = canonical(sample)
        # A genuine replay can also overlap a previous recording segment.
        prior = db.execute('SELECT epoch,payload FROM collector_samples WHERE device=? AND boot=? AND reset=? AND cycle=?',
                           (*base,sample['cycle'])).fetchall()
        if any(previous == payload for _,previous in prior):
            return 0
        latest = db.execute('SELECT s.epoch,s.cycle,s.payload,f.file_number FROM collector_samples s '
                            'JOIN collector_files f ON f.device=s.device AND f.digest=s.file_digest '
                            'WHERE s.device=? AND s.boot=? AND s.reset=? ORDER BY s.epoch DESC,s.cycle DESC LIMIT 1',base).fetchone()
        # Samples inserted in this transaction do not yet join their file row.
        pending = db.execute('SELECT epoch,cycle,payload FROM collector_samples WHERE device=? AND boot=? AND reset=? '
                             'AND file_digest=? ORDER BY epoch DESC,cycle DESC LIMIT 1',(*base,packet.file_sha256)).fetchone()
        if pending and (latest is None or (pending[0],pending[1]) > (latest[0],latest[1])):
            latest = (*pending,f'{packet.file_number:016x}')
        epoch = latest[0] if latest else 0
        if latest:
            previous = json.loads(latest[2])
            # Recorded source evidence must show all four independent ordering
            # facts. Native st is used only as a raw ordering counter,not UTC.
            boundary = (packet.file_number > int(latest[3],16) and sample['cycle'] < latest[1]
                        and sample['ms_raw'] < previous['ms_raw'] and sample['st_raw'] > previous['st_raw'])
            if boundary:
                if epoch == 0xffffffff:
                    raise OnboardFull('Recording-segment identity space exhausted.')
                epoch += 1
        if any(existing_epoch == epoch for existing_epoch,_ in prior):
            raise OnboardConflict('A native boot/cycle identity has conflicting readings within its recording segment.')
        db.execute('INSERT INTO collector_samples VALUES(?,?,?,?,?,?,?,?)',
                   (*base,epoch,sample['cycle'],now,packet.file_sha256,payload))
        return 1

    @contextmanager
    def connect(self):
        target = self.path.resolve().as_uri() + '?mode=ro' if self.readonly else str(self.path)
        db = sqlite3.connect(target, uri=self.readonly, timeout=3)
        try:
            db.execute('PRAGMA query_only=ON' if self.readonly else 'PRAGMA synchronous=FULL')
            with db:
                yield db
        finally:
            db.close()

    def accept(self, raw, profiles):
        packet = decode_file(raw, lambda device: profiles[device].key if device in profiles else None)
        profile = profiles[packet.device]
        if (packet.serial, packet.profile_sha256) != (profile.serial, profile.profile_sha256):
            raise AuthenticationError('File belongs to a different mower or collector profile.')
        capture = decode(packet.raw,wheels=packet.profile_sha256==WHEEL_PROFILE)
        now = datetime.now(timezone.utc).isoformat()
        payload = canonical(capture)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            bound = db.execute('SELECT mower_id,serial,profile FROM collector_devices WHERE device=?', (packet.device,)).fetchone()
            if bound is not None and bound != (profile.mower_id, profile.serial, profile.profile_sha256):
                raise OnboardConflict('The native device identity is already bound.')
            prior = db.execute('SELECT raw FROM collector_files WHERE device=? AND digest=?', (packet.device, packet.file_sha256)).fetchone()
            new_samples = 0
            if prior:
                if prior[0] != packet.raw:
                    raise OnboardConflict('A stored file conflicts with its digest.')
            else:
                db.execute('INSERT OR IGNORE INTO collector_devices VALUES(?,?,?,?)',
                           (packet.device, profile.mower_id, profile.serial, profile.profile_sha256))
                for sample in capture['samples']:
                    if sample['boot_identity'] is None:
                        continue  # Raw file retained; unknown samples cannot join a run.
                    new_samples += self._sample(db, packet, sample, now)
                db.execute('INSERT INTO collector_files VALUES(?,?,?,?,?,?,?,?)',
                           (packet.device, packet.file_sha256, f'{packet.file_number:016x}', now,
                            len(capture['samples']), capture['raw_ms_span'], packet.raw, payload))
                files,samples,size = db.execute('SELECT files,samples,bytes FROM collector_usage WHERE id=1').fetchone()
                if files > self.max_files or samples > self.max_samples or size > self.max_bytes:
                    raise OnboardFull('Native inbox quota reached; this file was not acknowledged.')
        return encode_ack(packet, profile.key), dict(new_files=int(prior is None), new_samples=new_samples,
                                                     duplicate_files=int(prior is not None))

    def available(self):
        if not self.path.is_file():
            return False
        with self.connect() as db:
            return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='collector_files'").fetchone() is not None

    def saved_logs(self, mower_id, serial, digest=None):
        empty = dict(files=[], truncated=False, file=None)
        if not self.available():
            return empty
        with self.connect() as db:
            db.execute('BEGIN')
            where = 'FROM collector_files f JOIN collector_devices d USING(device) WHERE d.mower_id=? AND d.serial=? '
            rows = db.execute('SELECT f.digest,received_at,sample_count,raw_ms_span ' + where +
                              'ORDER BY received_at DESC,f.digest LIMIT 51', (mower_id, serial)).fetchall()
            chosen = bytes.fromhex(digest) if digest else (rows[0][0] if rows else None)
            row = db.execute('SELECT f.digest,received_at,sample_count,raw_ms_span,payload ' + where + 'AND f.digest=?',
                             (mower_id, serial, chosen)).fetchone() if chosen else None
        def info(row):
            return dict(sha256=row[0].hex(), imported_at=row[1], sample_count=row[2], raw_ms_span=row[3], source='authenticated_native_wifi')
        return dict(files=[info(row) for row in rows[:50]], truncated=len(rows)>50,
                    file={**json.loads(row[4]), **info(row)} if row else None)

    def capacity_percent(self):
        if not self.available():return None
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='collector_usage'").fetchone():return None
            count=db.execute('SELECT files,samples,bytes FROM collector_usage WHERE id=1').fetchone()
            limits=(self.max_files,self.max_samples,self.max_bytes)
            return round(100*max(a/b for a,b in zip(count,limits)),2) if count else None

    def boot_window(self, mower_id, serial, selected=None, limit=512):
        if not self.available():
            return [], None, []
        with self.connect() as db:
            db.execute('BEGIN')
            modern = any(row[1]=='epoch' for row in db.execute('PRAGMA table_info(collector_samples)'))
            epoch = 's.epoch' if modern else 'CAST(0 AS INTEGER)'
            boots = db.execute('SELECT s.device,s.boot,s.reset,'+epoch+' AS recording_epoch,MAX(s.received_at),COUNT(*) '
                               'FROM collector_samples s JOIN collector_devices d USING(device) '
                               'WHERE d.mower_id=? AND d.serial=? GROUP BY s.device,s.boot,s.reset,recording_epoch '
                               'ORDER BY MAX(s.received_at) DESC,s.device,s.boot DESC,recording_epoch DESC LIMIT 31', (mower_id, serial)).fetchall()
            def identifier(boot):
                return boot[0].hex() + f'{boot[1]:08x}{boot[2]:08x}{boot[3]:08x}00000008'
            sessions = [dict(id=identifier(row), last_upload_at=row[4], samples=row[5],
                             application_restarts=row[1], counter_reset_time_raw=row[2],recording_segment=row[3],
                             boundary_reason='native_clock_and_cycle_reset' if row[3] else 'reported_boot_identity') for row in boots[:30]]
            chosen = next((row for row in boots[:30] if selected is None or identifier(row)==selected), None)
            if selected is not None and chosen is None:
                raise ValueError('The native recording segment is unavailable for the selected mower.')
            rows = db.execute('SELECT payload,received_at,file_digest FROM collector_samples '
                              'WHERE device=? AND boot=? AND reset=? '+('AND epoch=? ' if modern else '')+
                              'ORDER BY cycle DESC LIMIT ?',
                              (*(chosen[:4] if modern else chosen[:3]), limit+1)).fetchall() if chosen else []
        return sessions, identifier(chosen) if chosen else None, [(json.loads(raw), at, digest.hex()) for raw, at, digest in reversed(rows)]

    def record_clock(self, raw, profiles, reading, cutter_offset):
        packet=decode_file(raw,lambda device:profiles[device].key)
        profile=profiles[packet.device]
        if (packet.serial,packet.profile_sha256)!=(profile.serial,profile.profile_sha256):
            raise AuthenticationError('Clock observation belongs to another profile.')
        start,end,local=(reading[k] for k in ('started_utc_ms','finished_utc_ms','local_seconds'))
        if (not all(type(x) is int for x in (start,end,local)) or not 0<=end-start<=2000
            or not 0<=local<2**32 or len(cutter_offset)!=2
            or not all(type(x) is int and abs(x)<=1000 for x in cutter_offset)):
            raise ValueError('Invalid source-clock observation.')
        with self.connect() as db:
            row=db.execute('SELECT boot,reset,epoch,cycle,payload FROM collector_samples '
                           'WHERE device=? AND file_digest=? ORDER BY epoch DESC,cycle DESC LIMIT 1',
                           (packet.device,packet.file_sha256)).fetchone()
            if row is None:return False
            sample=json.loads(row[4])
            # Backlog files are retained, but only a recent tail can establish
            # that the public clock and recorded source seconds share a scale.
            if not 0<=local-sample['st_raw']<=300:return False
            db.execute('INSERT OR IGNORE INTO collector_clock_anchors VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (packet.device,*row[:4],sample['ms_raw'],sample['st_raw'],start-local*1000-999,
                        end-local*1000,*cutter_offset,datetime.now(timezone.utc).isoformat()))
        return True

    def clock_anchors(self,mower_id,serial):
        if not self.available():return []
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='collector_clock_anchors'").fetchone():return []
            rows=db.execute('SELECT a.device,a.boot,a.reset,a.epoch,a.cycle,a.ms_raw,a.st_raw,'
                            'a.offset_lower_ms,a.offset_upper_ms,a.cutter_x,a.cutter_y FROM collector_clock_anchors a '
                            'JOIN collector_devices d USING(device) WHERE d.mower_id=? AND d.serial=?',
                            (mower_id,serial)).fetchall()
        return [dict(segment=(r[0],r[3]),boot_identity=[r[1],r[2]],cycle=r[4],ms_raw=r[5],st_raw=r[6],
                     offset_lower_ms=r[7],offset_upper_ms=r[8],cutter_offset=[r[9],r[10]]) for r in rows]

    def last_cut_samples(self,mower_id,serial):
        """All dated recording segments, without the terrain preview's row cap."""
        if not self.available():return [],0
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='collector_clock_anchors'").fetchone():return [],0
            total=db.execute('SELECT COUNT(*) FROM collector_samples s JOIN collector_devices d USING(device) '
                             'WHERE d.mower_id=? AND d.serial=?',(mower_id,serial)).fetchone()[0]
            rows=db.execute('SELECT s.payload,s.received_at,s.device,s.epoch FROM collector_samples s '
                            'JOIN collector_devices d USING(device) WHERE d.mower_id=? AND d.serial=? '
                            'AND EXISTS(SELECT 1 FROM collector_clock_anchors a WHERE a.device=s.device '
                            'AND a.boot=s.boot AND a.reset=s.reset AND a.epoch=s.epoch) '
                            'ORDER BY s.device,s.boot,s.reset,s.epoch,s.cycle',(mower_id,serial)).fetchall()
        return [(dict(json.loads(p),segment=(device,epoch)),at) for p,at,device,epoch in rows],total-len(rows)

    def terrain_samples(self, mower_id, serial, limit=200000):
        """Read bounded decoded samples for the exact saved mower identity."""
        if type(limit) is not int or not 1 <= limit <= 200000:
            raise ValueError('Invalid collector terrain sample limit.')
        if not self.available():
            return []
        with self.connect() as db:
            rows = db.execute(
                'SELECT s.payload,s.received_at,s.device,s.epoch FROM collector_samples s '
                'JOIN collector_devices d USING(device) '
                'WHERE d.mower_id=? AND d.serial=? '
                'ORDER BY s.device,s.boot,s.reset,s.epoch,s.cycle LIMIT ?',
                (mower_id, serial, limit),
            ).fetchall()
        return [(dict(json.loads(payload), segment=(device, epoch)), received_at)
                for payload, received_at, device, epoch in rows]
