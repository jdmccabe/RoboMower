"""Owner-configured forecast rules that queue ordinary timed parking events."""
from datetime import datetime, timedelta, timezone
import json
import math
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from uuid import uuid4

from .activity import stamp
from .schedule_events import ScheduleEvents
from .service_imports import NoRedirect

FORECAST_URL = 'https://api.open-meteo.com/v1/forecast'
CHECK_MINUTES = 15
MAX_FORECAST_BYTES = 32 * 1024
FIELDS = {'latitude','longitude','enabled','rain_enabled','frost_enabled','rain_mm','frost_c','dry_minutes'}


class WeatherError(RuntimeError):
    pass


def number(value, low, high):
    return type(value) in (int,float) and low<=value<=high and math.isfinite(value)


def validate_forecast_point(latitude,longitude):
    for value,limit in ((latitude,90),(longitude,180)):
        if not number(value,-limit,limit) or round(value,2)!=value:
            raise ValueError('Enter a forecast latitude and longitude with up to two decimal places.')


def validate_rule(values):
    if not isinstance(values,dict) or set(values)!=FIELDS:
        raise ValueError('Review the complete weather rule before saving.')
    for field in ('enabled','rain_enabled','frost_enabled'):
        if type(values[field]) is not bool:
            raise ValueError('Choose which weather conditions should trigger parking.')
    if values['enabled'] and not (values['rain_enabled'] or values['frost_enabled']):
        raise ValueError('Select rain or frost before enabling the rule.')
    validate_forecast_point(values['latitude'],values['longitude'])
    if not number(values['rain_mm'],0.1,50) or not number(values['frost_c'],-15,10):
        raise ValueError('Choose rain from 0.1 to 50 mm and frost from −15 to 10 °C.')
    if type(values['dry_minutes']) is not int or not 0<=values['dry_minutes']<=180:
        raise ValueError('Choose a whole number of drying minutes from 0 to 180.')
    return dict(values)


def fetch_forecast(latitude,longitude):
    return download_forecast(latitude,longitude,{'hourly':'temperature_2m,rain,showers','precipitation_unit':'mm',
                                                'forecast_hours':3,'past_hours':1})


def download_forecast(latitude,longitude,variables):
    params={'latitude':f'{latitude:.2f}','longitude':f'{longitude:.2f}',
            'temperature_unit':'celsius','timezone':'GMT','timeformat':'unixtime',**variables}
    request=Request(FORECAST_URL+'?'+urlencode(params),
                    headers={'Accept':'application/json','User-Agent':'RoboMower weather rules'})
    try:
        with build_opener(NoRedirect()).open(request,timeout=8) as response:
            payload=response.read(MAX_FORECAST_BYTES+1)
        if len(payload)>MAX_FORECAST_BYTES:
            raise ValueError('Oversized forecast response.')
        return json.loads(payload)
    except (OSError,ValueError) as error:
        raise WeatherError('The forecast could not be read from Open-Meteo.') from error


def utc_minute(at):
    return at.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')


def assess_forecast(rule,document,now):
    hour=math.floor(now.timestamp()/3600)*3600
    try:
        units,hourly=document['hourly_units'],document['hourly']
        if document['utc_offset_seconds']!=0 or units['time']!='unixtime':
            raise ValueError()
        times=hourly['time']
        if (not isinstance(times,list) or not 2<=len(times)<=8 or
            any(type(value) is not int for value in times) or
            any(right-left!=3600 for left,right in zip(times,times[1:]))):
            raise ValueError()
        index=times.index(hour)
        if times[index+1]!=hour+3600:
            raise ValueError()
        rain_values=[]
        for field in ('rain','showers'):
            values=hourly.get(field)
            value=values[index+1] if isinstance(values,list) and len(values)==len(times) else None
            rain_values.append(value if units.get(field)=='mm' and number(value,0,500) else None)
        temperatures=hourly.get('temperature_2m')
        endpoints=temperatures[index:index+2] if isinstance(temperatures,list) and len(temperatures)==len(times) else []
        low=min(endpoints) if units.get('temperature_2m')=='°C' and len(endpoints)==2 and all(number(value,-100,65) for value in endpoints) else None
        rain=round(sum(rain_values),3) if all(value is not None for value in rain_values) else None
        if (rule['rain_enabled'] and rain is None) or (rule['frost_enabled'] and low is None):
            raise ValueError()
    except (KeyError,IndexError,AttributeError,TypeError,ValueError) as error:
        raise WeatherError('The forecast lacks a complete current hour for the enabled weather conditions.') from error

    start=datetime.fromtimestamp(hour,timezone.utc)
    end=start+timedelta(hours=1)
    triggers=[]
    reasons=[]
    if rule['rain_enabled'] and rain>=rule['rain_mm']:
        triggers.append('rain')
        reasons.append(f'Forecast rain and showers total {rain:g} mm, at or above {rule["rain_mm"]:g} mm.')
    if rule['frost_enabled'] and low<=rule['frost_c']:
        triggers.append('frost')
        reasons.append(f'Forecast air temperature reaches {low:g} °C, at or below {rule["frost_c"]:g} °C.')
    until=end+timedelta(minutes=rule['dry_minutes'] if 'rain' in triggers else 0)
    return {'forecast':{'start_at':utc_minute(start),'end_at':utc_minute(end),'rain_mm':rain,'low_c':low},
            'triggers':triggers,'hold_until':utc_minute(until) if triggers else None,
            'message':' '.join(reasons) if reasons else 'This forecast hour is below the parking thresholds.'}


class WeatherRules:
    def __init__(self,store):
        self.store=store

    def read(self,mid):
        with self.store.connect() as db:
            row=db.execute('SELECT revision,payload,last_check FROM weather_rules WHERE mower_id=?',(mid,)).fetchone()
        return {'status':'ready','mower_id':mid,'revision':row[0] if row else 0,
                'rule':json.loads(row[1]) if row else None,'last_check':json.loads(row[2]) if row and row[2] else None}

    def save(self,mid,revision,values):
        rule=validate_rule(values)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT revision FROM weather_rules WHERE mower_id=?',(mid,)).fetchone()
            current=row[0] if row else 0
            if type(revision) is not int or revision!=current:
                raise ValueError('The weather rule changed. Reload it before saving.')
            db.execute('INSERT INTO weather_rules(mower_id,revision,enabled,due_ms,payload) VALUES(?,?,?,?,?) '
                       'ON CONFLICT(mower_id) DO UPDATE SET revision=excluded.revision,enabled=excluded.enabled,'
                       'due_ms=excluded.due_ms,payload=excluded.payload,last_check=NULL',
                       (mid,current+1,int(rule['enabled']),0,json.dumps(rule)))
        return self.read(mid)

    def claim_due(self,mower_ids,now):
        if not mower_ids:
            return None
        marks=','.join('?' for _ in mower_ids)
        query=('SELECT mower_id,revision,payload FROM weather_rules WHERE enabled=1 AND due_ms<=? '
               f'AND mower_id IN ({marks}) ORDER BY due_ms,mower_id LIMIT 1')
        args=(int(now.timestamp()*1000),*mower_ids)
        with self.store.connect() as db:
            if not db.execute(query,args).fetchone():
                return None
            db.execute('BEGIN IMMEDIATE')
            control=self.store.automation_control_in(db)
            if control['paused']:
                return None
            row=db.execute(query,args).fetchone()
            if not row:
                return None
            mid,revision,payload=row
            due=now+timedelta(minutes=CHECK_MINUTES)
            db.execute('UPDATE weather_rules SET due_ms=?,last_check=? WHERE mower_id=?',
                       (int(due.timestamp()*1000),json.dumps({'status':'checking','checked_at':now.isoformat()}),mid))
            return {'mower_id':mid,'revision':revision,'rule':json.loads(payload),'automation_revision':control['revision']}

    def finish(self,check,result,now,error=None):
        mid=check['mower_id']
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not self.store.weather_rule_current_in(db,mid,check['revision']):
                return
            control=self.store.automation_control_in(db)
            document={**(result or {}),'checked_at':now.isoformat()}
            if error:
                document.update(status='unavailable',message=error)
            elif control['paused'] or control['revision']!=check['automation_revision']:
                document.update(status='blocked',message='Automation settings changed during the forecast check.')
            elif not result['triggers']:
                document.update(status='clear')
            else:
                try:
                    event=self._queue(db,check,result,now)
                except ValueError as error:
                    document.update(status='blocked',message=str(error),trigger_message=result['message'])
                else:
                    document.update(status='queued',event_id=event['id'],start_at=event['start_at'])
            db.execute('UPDATE weather_rules SET last_check=? WHERE mower_id=?',(json.dumps(document),mid))

    @staticmethod
    def _queue(db,check,result,now):
        mid=check['mower_id']
        previous=db.execute(
            'SELECT e.state,e.end_ms,e.payload,c.payload FROM schedule_events e '
            'LEFT JOIN commands c ON c.id=e.command_id AND c.mower_id=e.mower_id '
            "WHERE e.mower_id=? AND json_type(e.payload,'$.weather')='object' ORDER BY e.rowid DESC LIMIT 1",
            (mid,)).fetchone()
        if previous:
            state,end_ms,payload,command=previous
            weather=json.loads(payload)['weather']
            status=json.loads(command)['status'] if command else None
            if status=='uncertain' and weather['rule_revision']==check['revision']:
                raise ValueError('The previous weather request has an unknown outcome. Review it before saving the rule again.')
            if end_ms>int(now.timestamp()*1000) and (state=='scheduled' or status in ('preparing','submitting','accepted','uncertain')):
                raise ValueError('The previous weather parking window is still open.')
        forecast_end=result['forecast']['end_at']
        if db.execute("SELECT 1 FROM schedule_events WHERE mower_id=? AND json_extract(payload,'$.weather.forecast_end')=? LIMIT 1",
                      (mid,forecast_end)).fetchone():
            raise ValueError('This forecast hour already has a weather parking event.')
        start=now.replace(second=0,microsecond=0)+timedelta(minutes=1)
        if start>=stamp(result['hold_until']):
            raise ValueError('This weather window ends before parking can be scheduled.')
        event={'id':str(uuid4()),'start_at':utc_minute(start),'end_at':result['hold_until'],
               'reason':'weather','resume_policy':'timed','missed_start':'skip','created_at':now.isoformat(),
               'weather':{'rule_revision':check['revision'],'automation_revision':check['automation_revision'],
                          'forecast_end':forecast_end,'message':result['message']}}
        ScheduleEvents.insert_in(db,mid,event)
        return event
