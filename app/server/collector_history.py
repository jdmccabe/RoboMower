"""PC archive for decoded, previously verified collector file copies."""
from datetime import datetime, timezone
import json


def save_log(store, serial, sha256, capture):
    """An identical file for the same mower keeps its first import and receipt."""
    with store.connect() as db:
        inserted = db.execute(
            'INSERT OR IGNORE INTO native_collector_logs'
            '(serial_number,sha256,imported_at,sample_count,raw_ms_span,payload) VALUES(?,?,?,?,?,?)',
            (serial, sha256, datetime.now(timezone.utc).isoformat(), len(capture['samples']),
             capture['raw_ms_span'], json.dumps(capture, allow_nan=False, separators=(',', ':'))),
        )
        return bool(inserted.rowcount)


def saved_logs(store, serial, file_sha256=None, *, uploads=None, mower_id=None):
    with store.connect() as db:
        db.execute('BEGIN')
        rows = db.execute(
            'SELECT sha256,imported_at,sample_count,raw_ms_span FROM native_collector_logs '
            'WHERE serial_number=? ORDER BY rowid DESC LIMIT 51', (serial,),
        ).fetchall()
        selected = file_sha256 or (rows[0][0] if rows else None)
        row = db.execute(
            'SELECT sha256,imported_at,sample_count,raw_ms_span,payload FROM native_collector_logs '
            'WHERE serial_number=? AND sha256=?', (serial, selected),
        ).fetchone() if selected else None
    columns = ('sha256', 'imported_at', 'sample_count', 'raw_ms_span')
    result = {
        'files': [dict(zip(columns, info)) for info in rows[:50]],
        'truncated': len(rows) > 50,
        'file': {**dict(zip(columns, row[:4])), **json.loads(row[4])} if row else None,
    }
    if uploads is not None and mower_id is not None:
        delivered = uploads.saved_logs(mower_id, serial, file_sha256)
        by_digest = {item['sha256']: item for item in result['files']}
        by_digest.update({item['sha256']: item for item in delivered['files']})
        files = sorted(by_digest.values(), key=lambda item:(item['imported_at'],item['sha256']), reverse=True)
        selected = delivered['file'] if (delivered['file'] and
                   (file_sha256 or not result['file'] or delivered['file']['imported_at'] >= result['file']['imported_at'])) else result['file']
        result = dict(files=files[:50], truncated=result['truncated'] or delivered['truncated'] or len(files)>50, file=selected)
    if file_sha256 and result['file'] is None:
        raise ValueError('This saved file is unavailable for the selected mower.')
    return result
