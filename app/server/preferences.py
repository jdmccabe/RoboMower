"""PC-local preferences, with strict values and stale-draft protection."""
from copy import deepcopy
import hashlib
import json
import re

TIMEZONES=['system','UTC','America/Chicago','America/New_York','America/Denver','America/Los_Angeles',
           'America/Anchorage','Pacific/Honolulu','Europe/London','Europe/Berlin','Europe/Paris',
           'Asia/Kolkata','Asia/Singapore','Asia/Tokyo','Australia/Sydney','Pacific/Auckland']
DEFAULTS={'units':'metric','time_format':'system','timezone':'system','text_scale':1,'reduced_motion':False,
          'desktop_notifications':False,'quiet_hours':False,'quiet_start':'22:00','quiet_end':'07:00',
          'fault_alerts':True,'completion_alerts':True,'charging_alerts':False,'connection_alerts':True,
          'satellite_alerts':True,'firmware_alerts':True}


def document(values):
    raw=json.dumps(values,sort_keys=True,separators=(',',':'))
    return {'values':values,'revision':hashlib.sha256(raw.encode()).hexdigest(),'timezones':TIMEZONES}


def validate(values):
    if not isinstance(values,dict) or set(values)!=set(DEFAULTS):raise ValueError('Unsupported preference fields.')
    for key,default in DEFAULTS.items():
        if type(default) is bool and type(values[key]) is not bool:raise ValueError('Preference switches must be true or false.')
    if values['units'] not in ('metric','imperial') or values['time_format'] not in ('system','12','24'):
        raise ValueError('Unsupported display format.')
    if values['timezone'] not in TIMEZONES:raise ValueError('Choose a listed timezone.')
    if type(values['text_scale']) not in (int,float) or values['text_scale'] not in (1,1.15,1.3):raise ValueError('Choose a supported text size.')
    for field in ('quiet_start','quiet_end'):
        if not isinstance(values[field],str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',values[field]):
            raise ValueError('Quiet hours require valid 24-hour times.')
    return deepcopy(values)


class Preferences:
    def __init__(self,store): self.store=store

    def read(self):
        with self.store.connect() as db:row=db.execute("SELECT payload FROM app_preferences WHERE id=1").fetchone()
        return document(json.loads(row[0]) if row else deepcopy(DEFAULTS))

    def save(self,values,revision):
        values=validate(values)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT payload FROM app_preferences WHERE id=1').fetchone()
            current=document(json.loads(row[0]) if row else deepcopy(DEFAULTS))
            if revision!=current['revision']:raise ValueError('Preferences changed in another window. Reload before saving.')
            db.execute('INSERT INTO app_preferences(id,payload) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                       (json.dumps(values),))
        return document(values)
