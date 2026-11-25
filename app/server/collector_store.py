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

from .collector_decode import decode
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
    def __init__(self, path, *, readonly=False, max_bytes=256*1024*1024, max_files=10000, max_samples=1000000):
        self.path = Path(path)
        self.readonly = readonly
        self.max_bytes, self.max_files, self.max_samples = max_bytes, max_files, max_samples
        if any(type(n) is not int or n < 1 for n in (max_bytes, max_files, max_samples)):
            raise ValueError('Positive native inbox quotas required.')
        if readonly:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS collector_devices(device BLOB PRIMARY KEY,mower_id TEXT NOT NULL,serial INTEGER NOT NULL,profile BLOB NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS collector_files(device BLOB NOT NULL,digest BLOB NOT NULL,file_number TEXT NOT NULL,received_at TEXT NOT NULL,sample_count INTEGER NOT NULL,raw_ms_span INTEGER,raw BLOB NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(device,digest))')
            db.execute('CREATE TABLE IF NOT EXISTS collector_samples(device BLOB NOT NULL,boot INTEGER NOT NULL,reset INTEGER NOT NULL,cycle INTEGER NOT NULL,received_at TEXT NOT NULL,file_digest BLOB NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(device,boot,reset,cycle))')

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
        capture = decode(packet.raw)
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
                    key = (packet.device, *sample['boot_identity'], sample['cycle'])
                    sample_payload = canonical(sample)
                    previous = db.execute('SELECT payload FROM collector_samples WHERE device=? AND boot=? AND reset=? AND cycle=?', key).fetchone()
                    if previous:
                        if previous[0] != sample_payload:
                            raise OnboardConflict('A native boot/cycle identity has conflicting readings.')
                    else:
                        db.execute('INSERT INTO collector_samples VALUES(?,?,?,?,?,?,?)', (*key, now, packet.file_sha256, sample_payload))
                        new_samples += 1
                db.execute('INSERT INTO collector_files VALUES(?,?,?,?,?,?,?,?)',
                           (packet.device, packet.file_sha256, f'{packet.file_number:016x}', now,
                            len(capture['samples']), capture['raw_ms_span'], packet.raw, payload))
                files, size = db.execute('SELECT COUNT(*),COALESCE(SUM(length(raw)+length(payload)),0) FROM collector_files').fetchone()
                samples, sample_size = db.execute('SELECT COUNT(*),COALESCE(SUM(length(payload)),0) FROM collector_samples').fetchone()
                if files > self.max_files or samples > self.max_samples or size + sample_size > self.max_bytes:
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

    def boot_window(self, mower_id, serial, selected=None, limit=512):
        if not self.available():
            return [], None, []
        with self.connect() as db:
            db.execute('BEGIN')
            boots = db.execute('SELECT s.device,s.boot,s.reset,MAX(s.received_at),COUNT(*) '
                               'FROM collector_samples s JOIN collector_devices d USING(device) '
                               'WHERE d.mower_id=? AND d.serial=? GROUP BY s.device,s.boot,s.reset '
                               'ORDER BY MAX(s.received_at) DESC,s.device,s.boot DESC LIMIT 31', (mower_id, serial)).fetchall()
            def identifier(boot):
                return boot[0].hex() + f'{boot[1]:08x}{boot[2]:08x}' + '0000000000000008'
            sessions = [dict(id=identifier(row), last_upload_at=row[3], samples=row[4],
                             application_restarts=row[1], counter_reset_time_raw=row[2]) for row in boots[:30]]
            chosen = next((row for row in boots[:30] if selected is None or identifier(row)==selected), None)
            if selected is not None and chosen is None:
                raise ValueError('The native run is unavailable for the selected mower.')
            rows = db.execute('SELECT payload,received_at,file_digest FROM collector_samples '
                              'WHERE device=? AND boot=? AND reset=? ORDER BY cycle DESC LIMIT ?',
                              (*chosen[:3], limit+1)).fetchall() if chosen else []
        return sessions, identifier(chosen) if chosen else None, [(json.loads(raw), at, digest.hex()) for raw, at, digest in reversed(rows)]
