"""Revisioned PC rule drafts for simulation."""
from datetime import datetime, timedelta, timezone
import json

from .validation import fingerprint


class RecoveryDrafts:
    def __init__(self, store):
        self.store = store

    def _document(self, db, source, mower_id):
        rows = db.execute('SELECT payload FROM recovery_rule_drafts WHERE source=? AND mower_id=? ORDER BY error_code',
                          (source, mower_id)).fetchall()
        doc = {'source':source, 'mower_id':mower_id, 'drafts':[json.loads(row[0]) for row in rows]}
        return {**doc, 'revision':fingerprint(doc)}

    def read(self, source, mower_id):
        with self.store.connect() as db:
            return self._document(db, source, mower_id)

    def change(self, source, mower_id, code, revision, values=None):
        key = (source, mower_id, code)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            current = self._document(db, source, mower_id)
            if revision != current['revision']:
                raise ValueError('The saved rule drafts changed in another window. Reload before editing.')
            if values is None:
                db.execute('DELETE FROM recovery_rule_drafts WHERE source=? AND mower_id=? AND error_code=?', key)
            else:
                if len(current['drafts']) >= 256 and all(draft['error_code'] != code for draft in current['drafts']):
                    raise ValueError('This workspace has 256 drafts. Delete an old draft before adding another.')
                now = datetime.now(timezone.utc)
                expires = now + timedelta(hours=values['lifetime_hours'])
                draft = {**values, 'error_code':code, 'saved_at':now.isoformat(), 'expires_at':expires.isoformat()}
                db.execute('INSERT INTO recovery_rule_drafts(source,mower_id,error_code,payload) VALUES(?,?,?,?) '
                           'ON CONFLICT(source,mower_id,error_code) DO UPDATE SET payload=excluded.payload',
                           (*key, json.dumps(draft)))
            return self._document(db, source, mower_id)
