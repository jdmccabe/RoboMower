"""Authenticated raw observations. Durable commit precedes every upload ACK."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime,timezone
from pathlib import Path
import sqlite3
from .onboard_protocol import decode_batch,parse_record,encode_ack,ProtocolError,COUNTERS_UNCERTAIN

@dataclass(frozen=True)
class DeviceProfile:
    mower_id:str
    key:bytes

class OnboardConflict(ProtocolError):pass
class OnboardFull(RuntimeError):pass

class OnboardStore:
    def __init__(self,path,max_records=1000000,*,readonly=False):
        self.path=Path(path);self.max_records=max_records;self.readonly=readonly
        if type(max_records) is not int or max_records<1:raise ValueError('Positive onboard record quota required.')
        if readonly:return
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS onboard_devices(device BLOB PRIMARY KEY,mower_id TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS onboard_sessions(device BLOB NOT NULL,session BLOB NOT NULL,last_received_at TEXT NOT NULL,reported_next TEXT NOT NULL,reported_lost TEXT NOT NULL,counter_uncertainty_seen INTEGER NOT NULL,PRIMARY KEY(device,session))')
            db.execute('CREATE TABLE IF NOT EXISTS onboard_records(device BLOB NOT NULL,session BLOB NOT NULL,sequence TEXT NOT NULL,monotonic_ms TEXT NOT NULL,frame_id BLOB NOT NULL,first_received_at TEXT NOT NULL,raw BLOB NOT NULL,PRIMARY KEY(device,session,sequence))')
            db.execute('CREATE TABLE IF NOT EXISTS onboard_batches(device BLOB NOT NULL,session BLOB NOT NULL,digest BLOB NOT NULL,first_sequence TEXT NOT NULL,exclusive_end TEXT NOT NULL,received_at TEXT NOT NULL,PRIMARY KEY(device,session,digest))')

    @contextmanager
    def connect(self):
        target=self.path.resolve().as_uri()+'?mode=ro' if self.readonly else self.path
        db=sqlite3.connect(target,timeout=2 if self.readonly else 10,uri=self.readonly)
        try:
            if not self.readonly:db.execute('PRAGMA synchronous=FULL')
            with db:yield db
        finally:db.close()

    def accept(self,packet,profiles):
        if self.readonly:raise RuntimeError('The app has read-only access to onboard uploads.')
        batch=decode_batch(packet,lambda device:profiles[device].key if device in profiles else None)
        profile=profiles[batch.device]
        if not isinstance(profile.mower_id,str) or not 1<=len(profile.mower_id)<=128:raise ValueError('A selected-mower device binding is required.')
        now=datetime.now(timezone.utc).isoformat();new=0
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            bound=db.execute('SELECT mower_id FROM onboard_devices WHERE device=?',(batch.device,)).fetchone()
            if bound and bound[0]!=profile.mower_id:raise OnboardConflict('Device profile belongs to another mower.')
            for raw in batch.records:
                row=parse_record(raw);seq=f"{row['sequence']:016x}";clock=f"{row['monotonic_ms']:016x}"
                old=db.execute('SELECT raw FROM onboard_records WHERE device=? AND session=? AND sequence=?',(batch.device,batch.session,seq)).fetchone()
                if old:
                    if old[0]!=raw:raise OnboardConflict('An onboard sequence already has different bytes.')
                    continue
                previous=db.execute('SELECT monotonic_ms FROM onboard_records WHERE device=? AND session=? AND sequence<? ORDER BY sequence DESC LIMIT 1',(batch.device,batch.session,seq)).fetchone()
                following=db.execute('SELECT monotonic_ms FROM onboard_records WHERE device=? AND session=? AND sequence>? ORDER BY sequence LIMIT 1',(batch.device,batch.session,seq)).fetchone()
                if previous and previous[0]>clock or following and following[0]<clock:raise OnboardConflict('Onboard acquisition time conflicts with this boot session.')
                db.execute('INSERT INTO onboard_records VALUES(?,?,?,?,?,?,?)',(batch.device,batch.session,seq,clock,row['frame_id'],now,raw));new+=1
            if db.execute('SELECT COUNT(*) FROM onboard_records').fetchone()[0]>self.max_records:raise OnboardFull('Onboard history quota reached; upload was not acknowledged.')
            db.execute('INSERT OR IGNORE INTO onboard_devices VALUES(?,?)',(batch.device,profile.mower_id))
            db.execute('INSERT INTO onboard_sessions VALUES(?,?,?,?,?,?) ON CONFLICT(device,session) DO UPDATE SET last_received_at=excluded.last_received_at,reported_next=MAX(onboard_sessions.reported_next,excluded.reported_next),reported_lost=MAX(onboard_sessions.reported_lost,excluded.reported_lost),counter_uncertainty_seen=MAX(onboard_sessions.counter_uncertainty_seen,excluded.counter_uncertainty_seen)',
                (batch.device,batch.session,now,f'{batch.next_sequence:016x}',f'{batch.lost_total:016x}',int(bool(batch.flags&COUNTERS_UNCERTAIN))))
            # Changed retry headers must not grow metadata after the record quota
            # is full. One provenance row requires at least one new record.
            if new:
                db.execute('INSERT OR IGNORE INTO onboard_batches VALUES(?,?,?,?,?,?)',(batch.device,batch.session,batch.digest,f'{batch.first:016x}',f'{batch.first+len(batch.records):016x}',now))
        # Leaving the FULL-synchronous transaction commits before generating an ACK.
        return encode_ack(batch,profile.key),{'new_records':new,'duplicate_records':len(batch.records)-new}

    def upload_status(self,mower_id,frame=None):
        with self.connect() as db:
            db.execute('BEGIN')
            count,last,matched=db.execute('SELECT COUNT(*),MAX(r.first_received_at),COALESCE(SUM(r.frame_id=?),0) FROM onboard_records r JOIN onboard_devices d USING(device) WHERE d.mower_id=?',(frame,mower_id)).fetchone()
            sessions,uncertain=db.execute('SELECT COUNT(*),COALESCE(SUM(s.counter_uncertainty_seen),0) FROM onboard_sessions s JOIN onboard_devices d USING(device) WHERE d.mower_id=?',(mower_id,)).fetchone()
        return {'status':'received' if count else 'waiting_for_upload','records':count,'sessions':sessions,
                'last_new_record_received_at':last,'sessions_with_uncertain_source_counters':uncertain,
                'map_frame_ready':frame is not None,'frame_matched_records':matched}

    def boot_window(self,mower_id,boot_session,boot_limit,record_limit):
        with self.connect() as db:
            db.execute('BEGIN')
            boots = db.execute('SELECT s.device,s.session,s.last_received_at,s.reported_next,s.reported_lost,'
                               's.counter_uncertainty_seen FROM onboard_sessions s JOIN onboard_devices d USING(device) '
                               'WHERE d.mower_id=? ORDER BY s.last_received_at DESC,s.device,s.session LIMIT ?',
                               (mower_id,boot_limit+1)).fetchall()
            selected = next((row for row in boots[:boot_limit] if boot_session is None or
                             (row[0]+row[1]).hex()==boot_session),None)
            if selected is None and boot_session is not None:
                raise ValueError('The boot session is unavailable in the selected mower’s recent uploads.')
            records = db.execute('SELECT sequence,first_received_at,raw FROM onboard_records '
                                 'WHERE device=? AND session=? ORDER BY sequence DESC LIMIT ?',
                                 (*selected[:2],record_limit+1)).fetchall() if selected else []
            return boots,selected,records

    def summary(self,mower_id):
        with self.connect() as db:
            uncertain_sessions=db.execute('SELECT COUNT(*) FROM onboard_sessions s JOIN onboard_devices d USING(device) WHERE d.mower_id=? AND s.counter_uncertainty_seen=1',(mower_id,)).fetchone()[0]
            rows=db.execute('SELECT r.device,r.session,r.sequence,r.monotonic_ms,r.frame_id,r.first_received_at FROM onboard_records r JOIN onboard_devices d USING(device) WHERE d.mower_id=? ORDER BY r.device,r.session,r.sequence',(mower_id,))
            count=0;session_count=0;previous_key=None;last_sequence=-1
            gaps=[];gap_count=0;missing_frame=0;first_receipt=None;last_receipt=None
            for device,session,seq,clock,frame,received in rows:
                count+=1;missing_frame+=int(not any(frame));key=(device,session);value=int(seq,16)
                if key!=previous_key:
                    session_count+=1;previous_key=key;last_sequence=-1
                expected=last_sequence+1
                if value>expected:
                    gap_count+=1
                    if len(gaps)<200:
                        gaps.append({'device':device.hex(),'session':session.hex(),'first_missing':f'{expected:016x}','exclusive_end':seq,'reason':'not received; source-overrun attribution requires source metadata'})
                last_sequence=value;first_receipt=min(first_receipt or received,received);last_receipt=max(last_receipt or received,received)
        # A nonzero frame ID is not a verified coordinate transform. A future
        # frame registry must bind and qualify it before any map projection.
        return {'mower_id':mower_id,'records':count,'sessions':session_count,'unmapped_records':count,
                'frame_id_missing_records':missing_frame,'mapped_records':0,'gaps':gaps,'gap_count':gap_count,
                'gaps_truncated':gap_count>200,'first_received_at':first_receipt,'last_new_record_received_at':last_receipt,
                'sessions_with_uncertain_source_counters':uncertain_sessions,
                'terrain_qualified':False,'cutting_credit':False,'note':'Acquisition clocks are boot-relative milliseconds; receipt times are separate UTC instants.'}

    def iterate(self,mower_id):
        with self.connect() as db:
            cursor=db.execute('SELECT r.device,r.session,r.first_received_at,r.raw,s.counter_uncertainty_seen,s.reported_next,s.reported_lost FROM onboard_records r JOIN onboard_devices d USING(device) JOIN onboard_sessions s ON s.device=r.device AND s.session=r.session WHERE d.mower_id=? ORDER BY r.device,r.session,r.sequence',(mower_id,))
            while rows:=cursor.fetchmany(100):
                for device,session,received,raw,uncertain,next_lower,lost_lower in rows:
                    record=parse_record(raw)
                    yield {'source':'onboard_upload','device_id':device.hex(),'session_id':session.hex(),'first_received_at':received,
                        'source_counters':{'uncertainty_seen':bool(uncertain),'next_sequence_lower_bound':next_lower,'lost_total_lower_bound':lost_lower},
                        'raw_record_hex':raw.hex(),'fields':{k:v.hex() if isinstance(v,bytes) else f'{v:016x}' if k in ('sequence','monotonic_ms') else v for k,v in record.items()}}
