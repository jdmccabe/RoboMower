"""Local maintenance records and selected-source reference backups."""
from datetime import date
import hashlib
import io
import json
import zipfile

from .commands import request_id

CATEGORIES={'blades','cleaning','seal','battery','service','other'}
MAX_BACKUP_BYTES=32*1024*1024


def maintenance_entry(entry):
    required={'id','category','performed_on','note'}
    if not isinstance(entry,dict) or not required<=set(entry) or set(entry)-required-{'due_on'}:
        raise ValueError('Invalid maintenance fields.')
    request_id(entry['id'])
    if entry['category'] not in CATEGORIES: raise ValueError('Choose a supported maintenance category.')
    if not isinstance(entry['note'],str) or len(entry['note'])>2000: raise ValueError('Maintenance note must have at most 2000 characters.')
    for key in ('performed_on','due_on'):
        value=entry.get(key)
        if key=='due_on' and not value: continue
        try:
            parsed=date.fromisoformat(value)
            if parsed.isoformat()!=value: raise ValueError()
        except (TypeError,ValueError): raise ValueError('Use a valid date in YYYY-MM-DD format.') from None
    return {**entry,'due_on':entry.get('due_on') or None}


def reference_archive(snapshot, installation_map, details, maintenance, observations, created_at, app_data=None):
    files={'snapshot.json':snapshot,'maintenance.json':maintenance,'cached-details.json':details}
    if app_data:files.update(app_data)
    if installation_map: files['installation-map.json']=installation_map
    encoded={name:(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8') for name,data in files.items()}
    total=sum(len(b) for b in encoded.values())
    rows=[]
    for snapshot_row in observations:
        row=(json.dumps(snapshot_row,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8')
        total+=len(row)
        if total>MAX_BACKUP_BYTES: raise ValueError('The reference backup exceeds 32 MiB. Use the full observation export separately.')
        rows.append(row)
    if total>MAX_BACKUP_BYTES: raise ValueError('The reference backup exceeds 32 MiB.')
    encoded['observations.ndjson']=b''.join(rows)
    manifest={'schema_version':1,'created_at':created_at,'purpose':'reference_export_not_restore_package',
              'source':snapshot['source'],'mower_id':snapshot['mower']['id'],'observation_count':len(rows),
              'credentials_included':False,'firmware_included':False,
              'sha256':{name:hashlib.sha256(data).hexdigest() for name,data in encoded.items()}}
    encoded['manifest.json']=(json.dumps(manifest,indent=2)+'\n').encode('utf-8')
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,data in encoded.items(): archive.writestr(name,data)
    return buffer.getvalue()
