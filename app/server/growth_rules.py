"""Temperature-based suggestions from a saved, owner-selected peak calendar."""
from datetime import datetime, timezone
import json
import math

from .calendar_data import DAYS, normalize_tasks
from .weather_rules import WeatherError, download_forecast, number, validate_forecast_point

DAY_SECONDS=86400
FORECAST_DAYS=7


def fetch_growth_forecast(latitude,longitude):
    return download_forecast(latitude,longitude,{'daily':'temperature_2m_mean','forecast_days':FORECAST_DAYS})


def forecast_temperatures(document,now):
    today=int(now.timestamp())//DAY_SECONDS*DAY_SECONDS
    expected=[today+offset*DAY_SECONDS for offset in range(FORECAST_DAYS)]
    try:
        units,daily=document['daily_units'],document['daily']
        times,temperatures=daily['time'],daily['temperature_2m_mean']
        if (document['utc_offset_seconds']!=0 or units['time']!='unixtime' or units['temperature_2m_mean']!='°C' or
            not isinstance(times,list) or times!=expected or any(type(value) is not int for value in times) or
            not isinstance(temperatures,list) or len(temperatures)!=FORECAST_DAYS or
            not all(number(value,-100,65) for value in temperatures)):
            raise ValueError()
    except (KeyError,TypeError,ValueError) as error:
        raise WeatherError('The forecast lacks seven current daily temperatures.') from error
    return zip(times,temperatures)


def growth_potential(temperature,turf_type):
    # Celsius form of the PACE Turf cool- and warm-season curves.
    difference=(temperature-20)/(50/9) if turf_type=='cool' else (min(temperature,31)-31)/7
    return math.exp(-0.5*difference**2)


def weekly_minutes(tasks):
    return sum(task['duration']*sum(task[day] for day in DAYS) for task in tasks)


def assess_growth(profile,document,now):
    days=[]
    total=0.0
    for day,temperature in forecast_temperatures(document,now):
        growth=growth_potential(temperature,profile['turf_type'])
        total+=growth
        days.append({'date':datetime.fromtimestamp(day,timezone.utc).date().isoformat(),
                     'temperature_c':temperature,'growth_percent':math.floor(100*growth+0.5)})
    percent=math.floor(100*total/FORECAST_DAYS+0.5)
    applied=max(percent,profile['minimum_percent'])
    reference=profile['tasks']
    proposed=[]
    for task in reference:
        if not any(task[day] for day in DAYS):
            proposed.append(dict(task))
        elif applied:
            proposed.append({**task,'duration':max(1,(task['duration']*applied+50)//100)})
        else:
            proposed.append({**task,**dict.fromkeys(DAYS,False)})
    return {'days':days,'growth_percent':percent,'applied_percent':applied,'tasks':proposed,
            'reference_minutes':weekly_minutes(reference),'proposed_minutes':weekly_minutes(proposed),
            'checked_at':now.isoformat()}


class GrowthProfiles:
    def __init__(self,store):
        self.store=store

    @staticmethod
    def _current(db,mower_id,scope):
        row=db.execute('SELECT revision,payload FROM growth_profiles WHERE mower_id=? AND scope=?',(mower_id,scope)).fetchone()
        return (row[0],json.loads(row[1])) if row else (0,None)

    def read(self,mower_id,area_id):
        scope=-1 if area_id is None else area_id
        with self.store.connect() as db:
            revision,profile=self._current(db,mower_id,scope)
        return {'mower_id':mower_id,'area_id':area_id,'revision':revision,'profile':profile}

    def save(self,mower_id,area_id,expected_revision,values,tasks,now):
        validate_forecast_point(values['latitude'],values['longitude'])
        if (values['turf_type'] not in ('cool','warm') or type(values['minimum_percent']) is not int or
            not 0<=values['minimum_percent']<=100):
            raise ValueError('Choose a turf type and a minimum window percentage from 0 to 100.')
        if tasks is not None:
            tasks=normalize_tasks(tasks,area_id)
            if not weekly_minutes(tasks):
                raise ValueError('Choose at least one active window for the peak-growth reference.')
        scope=-1 if area_id is None else area_id
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            revision,previous=self._current(db,mower_id,scope)
            if type(expected_revision) is not int or expected_revision!=revision:
                raise ValueError('The growth profile changed. Reload it before saving.')
            if tasks is None:
                if previous is None:
                    raise ValueError('Save a peak-growth reference before checking the forecast.')
                tasks=previous['tasks']
            profile={**values,'tasks':tasks,'saved_at':now}
            db.execute('INSERT INTO growth_profiles(mower_id,scope,revision,payload) VALUES(?,?,?,?) '
                       'ON CONFLICT(mower_id,scope) DO UPDATE SET revision=excluded.revision,payload=excluded.payload',
                       (mower_id,scope,revision+1,json.dumps(profile)))
        return {'mower_id':mower_id,'area_id':area_id,'revision':revision+1,'profile':profile}
