"""Persist vendor message reports across replacement of the recent-message cache."""
from datetime import datetime,timezone
import json
import math
from .validation import fingerprint


def canonical(row):
    if not isinstance(row,dict) or type(row.get('code')) is not int or not 0<row['code']<=0xffffffff:return None
    time=row.get('time')
    if type(time) not in (int,float) or not math.isfinite(time) or not 0<time<=8.64e15:return None
    lat,lon=row.get('latitude'),row.get('longitude')
    valid=type(lat) in (int,float) and type(lon) in (int,float) and math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180 and (lat!=0 or lon!=0)
    severity=row.get('severity');severity=severity if isinstance(severity,str) and severity in ('FATAL','ERROR','WARNING','WARN','INFO','DEBUG') else 'UNKNOWN'
    return {'code':row['code'],'time':int(time) if time==int(time) else time,'severity':severity,
            'latitude':float(lat) if valid else None,'longitude':float(lon) if valid else None,'location_ambiguous':False}


class MessageArchive:
    def __init__(self,store):self.store=store

    def index_cache(self,mid,cache):
        if not cache or cache.get('status')!='ready':return
        rows=(cache.get('data') or {}).get('messages')
        if not isinstance(rows,list):return
        key=fingerprint(cache)
        with self.store.connect() as db:
            previous=db.execute('SELECT fingerprint FROM message_cache_index WHERE mower_id=?',(mid,)).fetchone()
            if previous and previous[0]==key:return
        try:
            at=datetime.fromisoformat(cache.get('observed_at'))
            if at.tzinfo is None:raise ValueError()
            seen=at.astimezone(timezone.utc).isoformat()
        except (TypeError,ValueError):seen=datetime.now(timezone.utc).isoformat()
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for raw in rows[:10000]:
                record=canonical(raw)
                if record is None:continue
                identity=fingerprint([record['code'],record['time']])
                old=db.execute('SELECT payload FROM archived_messages WHERE mower_id=? AND fingerprint=?',(mid,identity)).fetchone()
                if old:
                    previous=json.loads(old[0])
                    first=(previous['latitude'],previous['longitude']);new=(record['latitude'],record['longitude'])
                    if previous.get('location_ambiguous') or first!=(None,None) and new!=(None,None) and first!=new:
                        record={**previous,'severity':record['severity'],'location_ambiguous':True,'latest_reported_location':list(new)}
                    elif new==(None,None):record={**previous,'severity':record['severity']}
                db.execute('INSERT INTO archived_messages(mower_id,fingerprint,mower_time,first_seen_at,last_seen_at,payload) VALUES(?,?,?,?,?,?) '
                           'ON CONFLICT(mower_id,fingerprint) DO UPDATE SET last_seen_at=MAX(archived_messages.last_seen_at,excluded.last_seen_at),payload=excluded.payload',
                           (mid,identity,record['time'],seen,seen,json.dumps(record)))
            db.execute('INSERT INTO message_cache_index(mower_id,fingerprint) VALUES(?,?) ON CONFLICT(mower_id) DO UPDATE SET fingerprint=excluded.fingerprint',(mid,key))

    def recent(self,mid,limit=2000):
        with self.store.connect() as db:
            rows=db.execute('SELECT fingerprint,first_seen_at,last_seen_at,payload FROM archived_messages WHERE mower_id=? ORDER BY first_seen_at DESC,mower_time DESC,rowid DESC LIMIT ?',(mid,limit)).fetchall()
            total=db.execute('SELECT COUNT(*) FROM archived_messages WHERE mower_id=?',(mid,)).fetchone()[0]
        return {'source':'cloud','mower_id':mid,'total':total,'limit':limit,'truncated':total>limit,
                'entries':[{**json.loads(row[3]),'id':row[0],'first_seen_at':row[1],'last_seen_at':row[2]} for row in rows]}

    def iterate(self,mid):
        with self.store.connect() as db:
            cursor=db.execute('SELECT fingerprint,first_seen_at,last_seen_at,payload FROM archived_messages WHERE mower_id=? ORDER BY first_seen_at,mower_time,rowid',(mid,))
            while rows:=cursor.fetchmany(100):
                for row in rows:yield {**json.loads(row[3]),'id':row[0],'first_seen_at':row[1],'last_seen_at':row[2]}

    def for_backup(self,mid,max_bytes=32*1024*1024):
        rows=[];size=0
        for row in self.iterate(mid):
            size+=len(json.dumps(row,ensure_ascii=False).encode('utf-8'))
            if size>max_bytes:raise ValueError('The saved-message archive exceeds the reference backup budget. Export saved messages separately.')
            rows.append(row)
        return rows
