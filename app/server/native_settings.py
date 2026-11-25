"""Source-bound public mowing and accessory settings, without implicit edits."""
from datetime import datetime,timezone
from hashlib import sha256
import json

from .map_locations import ROOT,VERSION,FRESH_SECONDS,serial_number,timestamp
from .public_reports import PublicReportCache,FixedPublicReadBridge,validate_public_capture,require
from .validation import fingerprint

SCHEMA_SHA256='b405bceaa00fef64bff26ff2db6d40fc9d5228eb4be62ca4c35de8c51424504b'
GROUPS=(
    ('headlights','Headlights','Headlights.GetAllSettings','available',(
        ('lighting_scheme','Lighting schedule','scheme',None),
        ('error_flashing','Flash on error','errorIndicationEnabled',('Disabled','Enabled')))),
    ('automatic_timer','Automatic timer','Autotimer.GetAllSettings','available',(
        ('automatic_timer_enabled','Automatic timer','enabled',('Disabled','Enabled')),
        ('automatic_timer_sensitivity','Sensitivity','sensitivity',None))),
    ('spot_cutting','Automatic spot cutting','SpotCutting.GetAllSettings','available',(
        ('spot_cutting_enabled','Automatic spot cutting','enabled',('Disabled','Enabled')),
        ('spot_cutting_sensitivity','Sensitivity','sensitivity',None))),
    ('eco','Charging-station ECO','ChargingStation.GetEcoModeEnabled',None,(
        ('eco_mode','ECO mode','ecoModeEnabled',('Disabled','Enabled')),)),
    ('mower_house','Mower-house configuration','ChargingStation.GetMowerHouseInstalled',None,(
        ('mower_house','Mower-house configured','mowerHouseInstalled',('No','Yes')),)),
)


def contract():
    raw=(ROOT/'firmware-research/native_settings_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public settings schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION,'Unsupported native settings schema.')
    return {row['name']:row for row in document['methods']}


def validate(record,serial):
    declared=contract()
    values,times=validate_public_capture(record,serial,declared,SCHEMA_SHA256,'PUBLIC_NATIVE_SETTINGS_CAPTURED','settings')
    return declared,values,times


class NativeSettingsCache(PublicReportCache):
    label='settings'
    validate=staticmethod(validate)

    def view(self,snapshot,now=None):
        mower=snapshot['mower'];record=self._read(mower['id'])
        serial=serial_number(mower.get('serial_number'))
        if record is None or serial is None or (record.get('identity') or {}).get('serial_number')!=serial:
            return {'status':'needs_read','mower_id':mower['id']}
        declared,values,times=validate(record,serial)
        groups=[]
        for key,label,method,availability,fields in GROUPS:
            source=values[method]
            available=None if source is None else source[availability] if availability else True
            settings=[]
            for setting_id,title,field,boolean in fields:
                value=(source or {}).get(field)
                labels=declared[method]['enum_labels'].get(field,{})
                known=not labels or str(value) in labels
                display='Unavailable' if value is None else boolean[int(value)] if boolean else labels.get(str(value),f'Unknown code {value}')
                settings.append({'id':setting_id,'label':title,'value':value,'display':display,
                    'kind':'boolean' if boolean else 'enum','availability':'unavailable' if value is None else 'reported' if known else 'unknown_code',
                    'choices':[{'value':int(code),'label':name} for code,name in labels.items()]})
            groups.append({'id':key,'label':label,'available':available,'availability_source':'flag' if availability else 'getter',
                'read_at':times.get(method),'settings':settings})
        now=now or datetime.now(timezone.utc)
        oldest=min(times.values(),key=timestamp) if times else record['captured_at']
        age=(now-timestamp(oldest)).total_seconds()
        freshness='clock_mismatch' if (timestamp(record['finished_at'])-now).total_seconds()>5 else 'stale' if age>FRESH_SECONDS else 'recent'
        return {'status':'ready','mower_id':mower['id'],'main_version':VERSION,'groups':groups,'freshness':freshness,
            'fresh_for_ms':max(0,round((FRESH_SECONDS-age)*1000)) if freshness=='recent' else 0,
            'capture':{'started_at':record['captured_at'],'finished_at':record['finished_at'],'sha256':fingerprint(record)}}


class NativeSettingsBridge(FixedPublicReadBridge):
    reader_name='capture_native_settings.py'
    capture_slug='native-settings'
    capture_status='PUBLIC_NATIVE_SETTINGS_CAPTURED'
    label='settings'

    def change_sensitivity(self,snapshot,nonce,params,*,require_dormant=False):
        from .native_setting_commands import execute_spot_change
        return execute_spot_change(self,snapshot,nonce,params,require_dormant=require_dormant)

    def change_operator_setting(self,snapshot,nonce,params,pin,*,require_stopped=False):
        from .operator_setting_commands import execute_change
        return execute_change(self,snapshot,nonce,params,pin,require_stopped=require_stopped)
