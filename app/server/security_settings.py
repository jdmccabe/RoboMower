"""Read-only, mower-bound theft settings, GeoFence, Unicode name and clock."""
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json

from .map_locations import ROOT,VERSION,FRESH_SECONDS,serial_number,timestamp
from .public_reports import PublicReportCache,FixedPublicReadBridge,validate_public_capture,require
from .validation import fingerprint

SCHEMA_SHA256='040f3d0949cfcb3dc5c6eda880a4955ebe8bca73393849d9db2190dd514dc0db'
FIELDS=(
    ('pin_after_stop','Theft protection','Require PIN after STOP','TheftProtection.GetAllSettings','StopProtectionEnabled','boolean'),
    ('motion_alarm','Theft protection','Motion alarm','TheftProtection.GetAllSettings','MotionAlarmEnabled','boolean'),
    ('stop_alarm','Theft protection','STOP alarm','TheftProtection.GetAllSettings','StopAlarmEnabled','boolean'),
    ('alarm_duration','Theft protection','Alarm duration','TheftProtection.GetAllSettings','AlarmDuration','number'),
    ('motion_alarm_state','Alarm status','Motion alarm state','TheftProtection.GetAllStatus','motionAlarmState','enum'),
    ('geofence_alarm_state','Alarm status','GeoFence alarm state','TheftProtection.GetAllStatus','geofenceAlarmState','enum'),
    ('stop_alarm_state','Alarm status','STOP alarm state','TheftProtection.GetAllStatus','stopButtonAlarmState','enum'),
    ('security_error','Alarm status','Security error','TheftProtection.GetAllStatus','errorCode','enum'),
    ('alarm_status','Alarm status','Alarm status','TheftProtection.GetAllStatus','alarmStatus','enum'),
    ('geofence_available','GeoFence','Available','GeoFence.GetAllSettings','available','boolean'),
    ('geofence_enabled','GeoFence','Enabled','GeoFence.GetAllSettings','enabled','boolean'),
    ('center_settable','GeoFence','Center can be set','GeoFence.GetAllSettings','centerPositionSettable','boolean'),
    ('radius_raw','GeoFence','Radius (settings field; units unspecified)','GeoFence.GetAllSettings','radius','number'),
    ('longitude','GeoFence','Reported center longitude','GeoFence.GetAllSettings','longitude','coordinate'),
    ('latitude','GeoFence','Reported center latitude','GeoFence.GetAllSettings','latitude','coordinate'),
    ('radius','GeoFence','Radius','GeoFence.GetRadius','radius','number'),
    ('geofence_state','GeoFence','State','GeoFence.GetState','state','enum'),
    ('geofence_status','GeoFence','Status','GeoFence.GetStatus','status','enum'),
    ('clock','Mower identity and clock','Reported mower clock','Calendar.GetTime','time','clock'),
    ('mower_name','Mower identity and clock','Mower name','System.GetUserMowerName','name','string'),
    ('blocked_time','Theft protection','Remaining login block','Authentication.GetBlockedTime','blockedTime','number'),
)
ENUM_PREFIXES=('ITHEFTPROTECTION_ALARM_','IGEOFENCE_','GEOFENCE_STATE_','IMESSAGES_MESSAGECODE_')


def contract():
    raw=(ROOT/'firmware-research/security_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public security schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION and document['geofence_coordinate_scale']==10000000,'Unsupported security schema.')
    return {row['name']:row for row in document['methods']}


def validate(record,serial):
    declared=contract()
    values,times=validate_public_capture(record,serial,declared,SCHEMA_SHA256,'PUBLIC_SECURITY_CAPTURED','security')
    return declared,values,times


def enum_display(label):
    for prefix in ENUM_PREFIXES:
        if label.startswith(prefix):return label.removeprefix(prefix).replace('_',' ').capitalize()
    return label


class SecurityCache(PublicReportCache):
    label='security'
    validate=staticmethod(validate)

    def view(self,snapshot,now=None):
        mower=snapshot['mower'];record=self._read(mower['id']);serial=serial_number(mower.get('serial_number'))
        if record is None or serial is None or (record.get('identity') or {}).get('serial_number')!=serial:
            return {'status':'needs_read','mower_id':mower['id']}
        declared,values,times=validate(record,serial);rows=[]
        for key,group,label,method,field,kind in FIELDS:
            spec=next(item for item in declared[method]['outputs'] if item[0]==field)
            raw=(values.get(method) or {}).get(field);value=raw;unit=spec[3];availability='reported'
            bounds=declared[method]['valid_ranges'].get(field)
            outside=raw is not None and bounds is not None and not bounds['start']<=raw<=bounds['stop']
            if raw is None:display='Unavailable';availability='unavailable'
            elif kind=='boolean':display=('Yes' if value else 'No') if key in ('geofence_available','center_settable') else 'Enabled' if value else 'Disabled'
            elif kind=='string':display=value if value else 'Empty name'
            elif kind=='clock':
                # Preserve literal device fields; neither UTC nor local-zone semantics are qualified.
                display=(datetime(1970,1,1)+timedelta(seconds=value)).strftime('%Y-%m-%d %H:%M:%S')
            elif kind=='coordinate':
                value=raw/10000000;unit='°';limit=90 if field=='latitude' else 180
                outside=not -limit<=value<=limit;display=f'{value:.7f}°'
            elif kind=='enum':
                enum=declared[method]['enum_labels'].get(field,{}).get(str(value))
                display=enum_display(enum) if enum else f'Unknown code {value}'
                if enum is None:availability='unknown_code'
            else:display=f'{value}{" "+unit if unit else ""}'
            if outside:display=f'Out of range ({display})';availability='out_of_range'
            rows.append({'id':key,'group':group,'label':label,'kind':kind,'value':value,'units':unit,
                'raw_value':raw,'raw_units':spec[3],'display':display,'availability':availability,'read_at':times.get(method)})
        now=now or datetime.now(timezone.utc)
        oldest=min(times.values(),key=timestamp) if times else record['captured_at'];age=(now-timestamp(oldest)).total_seconds()
        freshness='clock_mismatch' if (timestamp(record['finished_at'])-now).total_seconds()>5 else 'stale' if age>FRESH_SECONDS else 'recent'
        return {'status':'ready','mower_id':mower['id'],'main_version':VERSION,'rows':rows,'freshness':freshness,
            'fresh_for_ms':max(0,round((FRESH_SECONDS-age)*1000)) if freshness=='recent' else 0,'clock_timezone':'unverified',
            'capture':{'started_at':record['captured_at'],'finished_at':record['finished_at'],'sha256':fingerprint(record)}}


class NativeSecurityBridge(FixedPublicReadBridge):
    reader_name='capture_security.py'
    capture_slug='security'
    capture_status='PUBLIC_SECURITY_CAPTURED'
    label='security'
