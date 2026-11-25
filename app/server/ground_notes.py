"""Map-bound owner annotations. These are local notes, never navigation instructions."""
from datetime import datetime,timezone
import json
import math
from .commands import request_id
from .validation import fingerprint


def validate(entry,site):
    if not isinstance(entry,dict) or set(entry)!={'id','point','radius_mm','kind','text','expires_at'}:raise ValueError('Invalid ground-note fields.')
    request_id(entry['id']);point=entry['point'];bounds=site['bounds']
    if not isinstance(point,list) or len(point)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in point):raise ValueError('Choose a valid location on the map.')
    if not (bounds[0]<=point[0]<=bounds[2] and bounds[1]<=point[1]<=bounds[3]):raise ValueError('Choose a location inside the exported map bounds.')
    if type(entry['radius_mm']) is not int or not 100<=entry['radius_mm']<=50000:raise ValueError('Ground-note radius must be between 0.1 and 50 metres.')
    if entry['kind'] not in ('wet','root','obstruction','note'):raise ValueError('Choose a supported ground-note type.')
    if not isinstance(entry['text'],str) or not 1<=len(entry['text'].strip())<=1000:raise ValueError('Enter a note between 1 and 1000 characters.')
    expires=entry['expires_at']
    if expires is not None:
        try:
            if not isinstance(expires,str) or len(expires)>64:raise ValueError()
            at=datetime.fromisoformat(expires)
            if at.tzinfo is None:raise ValueError()
            expires=at.astimezone(timezone.utc).isoformat()
        except (ValueError,TypeError):raise ValueError('Expiry needs a valid timestamp with timezone.') from None
    return {**entry,'text':entry['text'].strip(),'expires_at':expires,'map_sha256':site['source_sha256']}


class GroundNotes:
    def __init__(self,store):self.store=store

    def list(self,source,mid,site,now=None):
        now=now or datetime.now(timezone.utc)
        with self.store.connect() as db:
            rows=db.execute('SELECT payload FROM ground_notes WHERE source=? AND mower_id=? ORDER BY rowid DESC',(source,mid)).fetchall()
        entries=[]
        for row in rows:
            note=json.loads(row[0]);note['current_map']=bool(site and note['map_sha256']==site['source_sha256'])
            note['expired']=bool(note['expires_at'] and datetime.fromisoformat(note['expires_at'])<=now);entries.append(note)
        return {'source':source,'mower_id':mid,'map_sha256':site.get('source_sha256') if site else None,'entries':entries,'limit':1000}

    def save(self,source,mid,site,entry,expected_revision):
        fields=validate(entry,site);now=datetime.now(timezone.utc).isoformat()
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT source,mower_id,payload FROM ground_notes WHERE id=?',(entry['id'],)).fetchone()
            previous=json.loads(row[2]) if row else None
            if row and row[:2]!=(source,mid):raise ValueError('This note belongs to another workspace.')
            if previous and all(previous.get(k)==v for k,v in fields.items()):return previous
            if previous and previous['revision']!=expected_revision:raise ValueError('This note changed in another window. Reload before saving.')
            if not previous and expected_revision is not None:raise ValueError('This note was removed. Reload before saving.')
            if not previous and db.execute('SELECT COUNT(*) FROM ground_notes WHERE source=? AND mower_id=?',(source,mid)).fetchone()[0]>=1000:
                raise ValueError('This workspace has 1000 notes. Remove an old note before adding another.')
            note={**fields,'source':source,'mower_id':mid,'created_at':previous['created_at'] if previous else now,'updated_at':now}
            note['revision']=fingerprint(note)
            db.execute('INSERT INTO ground_notes(id,source,mower_id,payload) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                       (note['id'],source,mid,json.dumps(note)))
        return note

    def remove(self,source,mid,note_id,expected_revision):
        request_id(note_id)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT source,mower_id,payload FROM ground_notes WHERE id=?',(note_id,)).fetchone()
            if not row:return
            if row[:2]!=(source,mid):raise ValueError('This note belongs to another workspace.')
            if json.loads(row[2])['revision']!=expected_revision:raise ValueError('This note changed. Reload before removing it.')
            db.execute('DELETE FROM ground_notes WHERE id=?',(note_id,))
