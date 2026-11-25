"""Fingerprint a bounded history change before explicit application."""
from datetime import datetime,timedelta,timezone
import hashlib
import json
import re

MAX_ROWS=10000
MAX_BYTES=32*1024*1024
OPERATIONS={'redact_positions':'observations','delete_observations':'observations','delete_events':'activity_events'}
KEPT=['Current status/location cache','Saved maps and nearby locations','Ground/maintenance notes','Cached and archived mower messages','Native sensor captures and saved telemetry',
      'Private diagnostic captures and existing exports','Command submission ledger and event state cursor']


def timestamp(value):
    try:
        at=datetime.fromisoformat(value)
        if at.tzinfo is None:raise ValueError()
        return at
    except (ValueError,TypeError):raise ValueError('History cutoff needs a valid timestamp with timezone.') from None


class HistoryPrivacy:
    def __init__(self,store):self.store=store

    def usage(self,source,mid):
        result={'source':source,'mower_id':mid,'kept':KEPT}
        with self.store.connect() as db:
            for key,table in (('observations','observations'),('events','activity_events')):
                row=db.execute(f'SELECT COUNT(*),COALESCE(SUM(length(CAST(payload AS BLOB))),0),MIN(observed_at),MAX(observed_at) FROM {table} WHERE source=? AND mower_id=?',(source,mid)).fetchone()
                result[key]={'records':row[0],'payload_bytes':row[1],'oldest':row[2],'newest':row[3]}
        return result

    def _plan(self,db,source,mid,operation,cutoff):
        if operation not in OPERATIONS:raise ValueError('Choose a supported history operation.')
        timestamp(cutoff)
        if source not in ('demo','cloud'):raise ValueError('Choose an identified history source.')
        table=OPERATIONS[operation]
        condition='source=? AND mower_id=? AND julianday(observed_at)<=julianday(?)'
        if operation=='redact_positions':condition+=" AND json_type(payload,'$.positions')='array' AND json_array_length(payload,'$.positions')>0"
        args=(source,mid,cutoff)
        total=db.execute(f'SELECT COUNT(*) FROM {table} WHERE {condition}',args).fetchone()[0]
        cursor=db.execute(f'SELECT id,observed_at,payload FROM {table} WHERE {condition} ORDER BY rowid LIMIT ?',(*args,MAX_ROWS))
        targets=[];size=0;digest=hashlib.sha256(json.dumps([source,mid,operation,cutoff,total]).encode())
        for row in cursor:
            encoded=row[2].encode('utf-8')
            if size+len(encoded)>MAX_BYTES:
                if not targets:raise ValueError('The first history record exceeds the 32 MiB change limit.')
                break
            size+=len(encoded);targets.append(row)
            digest.update(json.dumps(row,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
        plan={'source':source,'mower_id':mid,'operation':operation,'cutoff':cutoff,'affected_records':len(targets),
              'matching_records':total,'payload_bytes':size,'truncated':len(targets)<total,'record_limit':MAX_ROWS,
              'byte_limit':MAX_BYTES,'preview_hash':digest.hexdigest(),'kept':KEPT}
        return plan,targets

    def preview(self,source,mid,operation,days,now=None):
        if type(days) is not int or not 0<=days<=3650:raise ValueError('Choose an age between 0 and 3650 days.')
        cutoff=((now or datetime.now(timezone.utc))-timedelta(days=days)).isoformat()
        with self.store.connect() as db:plan,_=self._plan(db,source,mid,operation,cutoff)
        return plan

    def apply(self,source,mid,operation,cutoff,preview_hash,now=None):
        if not isinstance(preview_hash,str) or not re.fullmatch('[0-9a-f]{64}',preview_hash):raise ValueError('Create a valid history preview first.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            plan,targets=self._plan(db,source,mid,operation,cutoff)
            if plan['preview_hash']!=preview_hash:raise ValueError('The selected history changed. Preview it again before applying.')
            at=(now or datetime.now(timezone.utc)).isoformat()
            for record_id,_,payload in targets:
                if operation=='redact_positions':
                    row=json.loads(payload);row['positions']=[];row['position_timing']='removed_by_owner_history_cleanup';row['privacy']={'positions_redacted_at':at}
                    db.execute('UPDATE observations SET payload=? WHERE id=? AND source=? AND mower_id=?',(json.dumps(row),record_id,source,mid))
                else:db.execute(f'DELETE FROM {OPERATIONS[operation]} WHERE id=? AND source=? AND mower_id=?',(record_id,source,mid))
        return {'source':source,'mower_id':mid,'operation':operation,'changed_records':len(targets),'usage':self.usage(source,mid)}
