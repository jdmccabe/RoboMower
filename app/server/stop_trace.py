"""Read-only evidence from the onboard inbox. Receipt times are PC times."""
from datetime import datetime, timedelta, timezone
import json

PARK = {'Park','ParkUntilNextSchedule','ParkUntilFurtherNotice','ScheduleException'}
MAINTENANCE = 'ParkAtMaintenancePoint'
MOTION = PARK | {MAINTENANCE,'Start','StartInWorkArea','Pause','ResumeSchedule'}


def motion_orders(commands):
    return [row for row in commands if row['kind'] in MOTION
            and row['status'] in ('accepted','uncertain') and row.get('submitted_at')]


def return_advice(status, battery):
    """Cloud reports can rule out a return. They can never certify a route."""
    alerts = {}
    code = status.get('error_code')
    activity = status.get('activity')
    state = status.get('state')
    if type(code) is int and code in (10,14,15,131):
        alerts['hazard'] = ('lift', f'Lift or orientation fault {code} · Keep stopped. '
                            'Check support and stability. A cleared message alone cannot verify safe contact.')
    elif type(code) is int and code in (9,13,20,21,78):
        alerts['hazard'] = ('traction', f'Traction or obstruction fault {code} · Keep stopped. '
                            'Check for an obstruction or soft ground. No automatic reverse or retry.')
    if type(battery) not in (int,float) or not 0 <= battery <= 20 or activity == 'CHARGING':
        return alerts
    level = next(n for n in (5,10,20) if battery <= n)
    if activity == 'PARKED_IN_CS':
        phase, advice = 'dock', 'Docked. Verify that charging starts.'
    elif (type(code) is not int or code != 0 or state != 'IN_OPERATION'
          or status.get('inactive_reason') != 'NONE'):
        phase, advice = 'hold', 'Return unverified. Check the stop or fault and arrange assistance. Do not retry motion.'
    elif activity == 'GOING_HOME':
        phase, advice = 'return', 'Return in progress. Monitor arrival and charging. Do not repeat Park.'
    else:
        phase, advice = 'review', 'Review return to the charger now. Route clearance and remaining range are unknown.'
    urgency = 'Critical reserve' if level == 5 else 'Low reserve' if level == 10 else 'Return check'
    alerts['reserve'] = (f'{level}-{phase}', f'{urgency} · Battery {battery}% · Charging unconfirmed. {advice}')
    return alerts


def warnings(snapshot, commands):
    """Only fresh device evidence can raise a new notice. Never send commands."""
    when = snapshot.get('source_timestamp')
    now = datetime.fromisoformat(snapshot['observed_at'])
    if (snapshot.get('connected') is not True or type(when) is not int
            or not -1000 <= now.timestamp()*1000 - when <= 180000):
        return None
    status = snapshot['status']
    activity = status.get('activity')
    result = return_advice(status, snapshot.get('battery_percent'))
    orders = motion_orders(commands)
    if orders and status.get('state') in ('STOPPED','PAUSED'):
        row = orders[0]
        poi = row['kind'] == MAINTENANCE
        if not poi and (row['kind'] not in PARK or activity in ('CHARGING','PARKED_IN_CS')):
            return result
        verified = row.get('verification') or {}
        evidence = ((verified.get('maintenance' if poi else 'park') or {}).get('last_evidence') or {})
        age = when/1000 - datetime.fromisoformat(row['submitted_at']).timestamp()
        if 10 <= age <= 900 and evidence.get('phase') not in ('charging','docked','parked_reported'):
            destination = 'Maintenance point' if poi else 'Charger'
            result['park'] = (row['id'], f'{destination} arrival unconfirmed · Mower reports {status["state"].lower()} after Park.')
    return result


def pending_windows(files):
    """Require consecutive samples from one boot, across file boundaries."""
    runs = []
    prev = start = None
    moving = False
    for received, payload in files:
        for sample in json.loads(payload)['samples']:
            values = sample['readings']
            boot = sample.get('boot_identity')
            if not sample.get('complete') or not boot:
                prev = start = None
                continue
            state = values['state']['value']
            adjacent = (prev and boot == prev['boot_identity'] and sample['cycle'] == prev['cycle']+1
                        and 0 < sample['ms_raw']-prev['ms_raw'] <= 5000)
            if not adjacent:
                start = None
            elif state == 4 and prev['readings']['state']['value'] == 2:
                start = sample
                moving = False
            if start:
                moving |= (values.get('motion',{}).get('speed_mm_s') != 0 or
                           values.get('blade',{}).get('measured_rpm') != 0)
                if state == 2:
                    runs.append(dict(first=start['cycle'],last=sample['cycle'],received_at=received,
                                     duration_ms=sample['ms_raw']-start['ms_raw'],all_speeds_zero=not moving))
            if state != 4:
                start = None
            prev = sample
    return runs


def history(store, mid, serial, commands):
    result = dict(mower_id=mid, received_at=None, attempts=[])
    if serial is None or not store.available():
        return result
    with store.connect() as db:
        devices = db.execute('SELECT device FROM collector_devices WHERE mower_id=? AND serial=?',
                             (mid,serial)).fetchall()
        if len(devices) != 1:
            return result
        device = devices[0][0]
        tail = db.execute('SELECT received_at,payload FROM collector_files WHERE device=? '
                          'ORDER BY received_at DESC,rowid DESC LIMIT 1',(device,)).fetchone()
        if not tail:
            return result
        samples = json.loads(tail[1])['samples']
        result['received_at'] = tail[0]
        if samples and samples[-1].get('complete'):
            v = samples[-1]['readings']
            result.update(state=v['state']['value'], error=v['error']['value'])
        for row in motion_orders(commands)[:3]:
            if row['kind'] == 'Pause':
                continue
            when = datetime.fromisoformat(row['submitted_at']).astimezone(timezone.utc)
            bounds = [(when+timedelta(seconds=s)).isoformat() for s in (-30,180)]
            files = db.execute('SELECT received_at,payload FROM collector_files WHERE device=? '
                               'AND received_at BETWEEN ? AND ? ORDER BY received_at,rowid LIMIT 33',
                               (device,*bounds)).fetchall()
            runs = pending_windows(files) if len(files)<=32 else []
            result['attempts'].append(dict(kind=row['kind'],submitted_at=row['submitted_at'],
                                           windows=runs[:3],truncated=len(files)>32 or len(runs)>3))
    return result
