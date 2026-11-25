"""Project saved cloud observations and transitions into recovery evidence."""
import json

from .activity import recovery_context, stamp


OBSERVATION_LIMIT = 100
TRANSITION_LIMIT = 200
STATUS_FIELDS = ('state','activity','inactive_reason','error_code','error_confirmable')


def read_recovery_reports(db, mower_id):
    samples = {}

    def add(kind, key, observed_at, source_timestamp, status, context, across_gap=False):
        try:
            received = stamp(observed_at)
        except ValueError:
            return
        reported = source_timestamp if type(source_timestamp) is int and source_timestamp > 0 else None
        sample = (received, reported)
        if sample in samples:
            return
        connected, battery, confirm = (context.get(name) for name in ('connected','battery_percent','can_confirm_error'))
        snapshot = {'source':'cloud', 'mower':{'id':mower_id}, 'observed_at':observed_at, 'source_timestamp':reported,
                    'connected':connected if type(connected) is bool else None,
                    'battery_percent':battery if type(battery) in (int,float) and 0 <= battery <= 100 else None,
                    'status':{name:status.get(name) for name in STATUS_FIELDS},
                    'capabilities':{'canConfirmError':confirm} if type(confirm) is bool else {}}
        samples[sample] = {'id':f'{kind}:{key}', 'kind':kind, 'across_gap':across_gap, 'snapshot':snapshot}

    # A complete observation wins when the same receipt was also logged as a transition.
    observations = db.execute("SELECT id,observed_at,payload FROM observations WHERE source='cloud' AND mower_id=? "
                              "ORDER BY id DESC LIMIT ?", (mower_id, OBSERVATION_LIMIT)).fetchall()
    for key, received, raw in observations:
        snapshot = json.loads(raw)
        if snapshot.get('source') == 'cloud' and (snapshot.get('mower') or {}).get('id') == mower_id:
            add('observation', key, received, snapshot.get('source_timestamp'), snapshot.get('status') or {}, recovery_context(snapshot))

    events = db.execute("SELECT id,observed_at,payload FROM activity_events WHERE source='cloud' AND mower_id=? "
                        "AND json_extract(payload,'$.kind') IN ('activity','fault','fault_cleared') "
                        "ORDER BY observed_at DESC,rowid ASC LIMIT ?", (mower_id, TRANSITION_LIMIT)).fetchall()
    for key, received, raw in events:
        event = json.loads(raw)
        if event.get('source') != 'cloud' or event.get('mower_id') != mower_id:
            continue
        data = event['data']
        status = data.get('current')
        if status is None:
            status = {'error_code':0 if event['kind'] == 'fault_cleared' else data.get('error_code')}
        add('transition', key, received, event.get('source_timestamp'), status, data.get('recovery_context') or {},
            data.get('across_gap') is True)

    reports = [samples[key] for key in sorted(samples, key=lambda sample:sample[0], reverse=True)]
    return {'source':'cloud', 'mower_id':mower_id, 'reports':reports}
