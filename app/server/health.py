"""Public battery and sensor observations with a device-bound saved report."""
from datetime import datetime,timezone
from hashlib import sha256
import json

from .map_locations import ROOT,VERSION,FRESH_SECONDS,serial_number,timestamp
from .validation import fingerprint
from .public_reports import PublicReportCache,FixedPublicReadBridge,validate_public_capture

SCHEMA_SHA256='51adfb9c44873ade0707bd5bfc5b9f797600d8374cbb2539dcd874ca5a468a83'
MAX_BYTES=128*1024
FIELDS=(
    ('charge','Battery','Charge level','Battery.GetBatteryStatus','level',None),
    ('health','Battery','Reported health','Battery.GetBatteryStatus','health',None),
    ('battery_life','Battery','Reported battery life','Battery.GetBatteryStatus','batteryLife',None),
    ('voltage','Battery','Voltage','Battery.GetBatteryStatus','voltage',None),
    ('current','Battery','Current','Battery.GetBatteryStatus','current',None),
    ('battery_temperature','Battery','Battery temperature','Battery.GetBatteryStatus','temperature',None),
    ('charging','Battery','Charging','Battery.GetBatteryStatus','isCharging',('No','Yes')),
    ('charge_cycles','Battery','Charging cycles','Battery.GetBatteryNbrChargingCycles','batteryNbrChargingCycles',None),
    ('battery_ready','Battery','Battery data ready','Battery.IsReady','isReady',('Not ready','Ready')),
    ('system_temperature','Sensors','System temperature','Temperature.GetTemperature','temperature',None),
    ('temperature_ready','Sensors','Temperature data ready','Temperature.IsReady','ready',('Not ready','Ready')),
    ('orientation_sensor','Sensors','Orientation sensor','Orientation.IsSensorOk','isOk',('Reports not OK','Reports OK')),
)


def require(condition,message):
    if not condition:raise ValueError(message)


def contract():
    raw=(ROOT/'firmware-research/health_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public health schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION,'Unsupported health schema.')
    return {row['name']:row for row in document['methods']}


def validate(record,serial):
    declared=contract()
    values,times=validate_public_capture(record,serial,declared,SCHEMA_SHA256,'PUBLIC_HEALTH_CAPTURED','health')
    return declared,values,times


class HealthCache(PublicReportCache):
    label='health'
    byte_limit=MAX_BYTES
    validate=staticmethod(validate)

    def view(self,snapshot,now=None):
        mower=snapshot['mower'];record=self._read(mower['id'])
        serial=serial_number(mower.get('serial_number'))
        if record is None or serial is None or (record.get('identity') or {}).get('serial_number')!=serial:
            return {'status':'needs_read','mower_id':mower['id']}
        declared,values,times=validate(record,serial)
        rows=[]
        for key,group,label,method,field,boolean in FIELDS:
            spec=next(item for item in declared[method]['outputs'] if item[0]==field)
            value=(values.get(method) or {}).get(field)
            raw_value=value;raw_units=spec[3]
            unit='°C' if raw_units in ('C','decidegree Celsius') else raw_units
            bounds=declared[method]['valid_ranges'].get(field)
            outside=value is not None and bounds is not None and not bounds['start']<=value<=bounds['stop']
            if value is not None and raw_units=='decidegree Celsius':value=value/10
            number=format(value,'g') if type(value) is float else str(value)
            display='Unavailable' if value is None else boolean[int(value)] if boolean else f'{number}{" "+unit if unit else ""}'
            if outside:display=f'Out of range ({display})'
            rows.append({'id':key,'group':group,'label':label,'value':value,'units':unit,'raw_value':raw_value,'raw_units':raw_units,'display':display,
                'availability':'unavailable' if value is None else 'out_of_range' if outside else 'reported','read_at':times.get(method)})
        now=now or datetime.now(timezone.utc)
        oldest=min(times.values(),key=timestamp) if times else record['captured_at']
        age=(now-timestamp(oldest)).total_seconds()
        freshness='clock_mismatch' if (timestamp(record['finished_at'])-now).total_seconds()>5 else 'stale' if age>FRESH_SECONDS else 'recent'
        return {'status':'ready','mower_id':mower['id'],'main_version':VERSION,'rows':rows,'freshness':freshness,
            'fresh_for_ms':max(0,round((FRESH_SECONDS-age)*1000)) if freshness=='recent' else 0,
            'capture':{'started_at':record['captured_at'],'finished_at':record['finished_at'],'sha256':fingerprint(record)}}


class NativeHealthBridge(FixedPublicReadBridge):
    reader_name='capture_health.py'
    capture_slug='health'
    capture_status='PUBLIC_HEALTH_CAPTURED'
    label='health'
