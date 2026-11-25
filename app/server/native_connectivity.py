"""Public native radio reports; not a PC link test or inferred Internet proof."""
from datetime import datetime,timezone
from hashlib import sha256
import json
from .map_locations import ROOT,VERSION,FRESH_SECONDS,serial_number,timestamp
from .public_reports import PublicReportCache,FixedPublicReadBridge,validate_public_capture,require
from .validation import fingerprint

SCHEMA_SHA256='5d166f1f9484184a79e05fefe9eb0f054a9ac8a9e6db103a31d14d44e7a4daf7'
FIELDS=(
('wifi_available','Wi-Fi','Feature available','Wifi.GetAvailable','available','bool'),
('wifi_enabled','Wi-Fi','Enabled','Wifi.GetEnabled','enabled','bool'),
('wifi_connected','Wi-Fi','Access point connected','Wifi.IsConnected','connected','bool'),
('wifi_rssi','Wi-Fi','Signal strength','Wifi.GetRssi','rssi','rssi'),
('wifi_owner','Wi-Fi','Native owner role','Wifi.GetOwner','owner','enum'),
('wifi_saved','Wi-Fi','Saved network count','Wifi.GetNumberOfSavedAccessPoints','numberOfSavedAccessPoints','number'),
('wifi_max','Wi-Fi','Maximum saved networks','Wifi.GetMaxAccessPoints','maxSavedAccessPoints','number'),
('amc_available','Automower Connect','Feature available','AutomowerConnect.GetAllSettings','available','bool'),
('amc_enabled','Automower Connect','Enabled','AutomowerConnect.GetAllSettings','enabled','bool'),
('amc_iot_gateway','Automower Connect','IoT gateway selected','AutomowerConnect.GetAllSettings','connectToIotGw','bool'),
('amc_status','Automower Connect','Reported connection','AutomowerConnect.GetAllStatus','status','enum'),
('cellular_signal','Automower Connect','Cellular signal (0 when unused)','AutomowerConnect.GetAllStatus','strength','number'),
('amc_connects','Connection totals','Connections','AutomowerConnect.GetConnectionStats','connects','number'),
('amc_disconnects','Connection totals','Disconnections','AutomowerConnect.GetConnectionStats','disconnects','number'),
('amc_user_disconnects','Connection totals','Disconnections by user','AutomowerConnect.GetConnectionStats','disconnectsByUser','number'),
('amc_up','Connection totals','Reported uptime','AutomowerConnect.GetConnectionStats','upTime','number'),
('amc_down','Connection totals','Reported downtime','AutomowerConnect.GetConnectionStats','downTime','number'))


def contract():
    raw=(ROOT/'firmware-research/connectivity_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public connectivity schema changed.')
    doc=json.loads(raw);require(doc['version']==VERSION,'Unsupported connection schema.')
    return {row['name']:row for row in doc['methods']}


def validate(record,serial):
    declared=contract()
    values,times=validate_public_capture(record,serial,declared,SCHEMA_SHA256,'PUBLIC_CONNECTIVITY_CAPTURED','connectivity')
    return declared,values,times


class ConnectivityCache(PublicReportCache):
    label='connectivity'
    validate=staticmethod(validate)

    def view(self,snapshot,now=None):
        mower=snapshot['mower'];record=self._read(mower['id']);serial=serial_number(mower.get('serial_number'))
        if record is None or serial is None or (record.get('identity') or {}).get('serial_number')!=serial:
            return {'status':'needs_read','mower_id':mower['id']}
        declared,values,times=validate(record,serial);rows=[]
        connected=(values.get('Wifi.IsConnected') or {}).get('connected')
        saved=(values.get('Wifi.GetNumberOfSavedAccessPoints') or {}).get('numberOfSavedAccessPoints')
        maximum=(values.get('Wifi.GetMaxAccessPoints') or {}).get('maxSavedAccessPoints')
        for key,group,label,method,field,kind in FIELDS:
            spec=next(row for row in declared[method]['outputs'] if row[0]==field)
            value=(values.get(method) or {}).get(field);unit=spec[3];availability='reported'
            limits=declared[method]['valid_ranges'].get(field)
            outside=value is not None and limits is not None and not limits['start']<=value<=limits['stop']
            if value is None:display='Unavailable';availability='unavailable'
            elif kind=='bool':display='Yes' if value else 'No'
            elif kind=='enum':
                enum=declared[method]['enum_labels'][field].get(str(value))
                if enum is None:display=f'Unknown code {value}';availability='unknown_code'
                else:
                    prefix='IWIFI_OWNER_' if method=='Wifi.GetOwner' else 'IAUTOMOWERCONNECT_CONNECTION_STATUS_'
                    display=enum.removeprefix(prefix).replace('_',' ').capitalize()
            else:display=f'{value}{" "+unit if unit else ""}'
            if key=='wifi_saved' and saved is not None and maximum is not None and saved>maximum:outside=True
            if outside:display=f'Out of range ({display})';availability='out_of_range'
            if key=='wifi_rssi' and value is not None and connected is False:
                display='Not connected';availability='not_connected'
            rows.append({'id':key,'group':group,'label':label,'value':value,'units':unit,'raw_value':value,'raw_units':unit,
                'display':display,'availability':availability,'read_at':times.get(method)})
        at=now or datetime.now(timezone.utc);oldest=min(times.values(),key=timestamp) if times else record['captured_at']
        age=(at-timestamp(oldest)).total_seconds()
        freshness='clock_mismatch' if (timestamp(record['finished_at'])-at).total_seconds()>5 else 'stale' if age>FRESH_SECONDS else 'recent'
        return {'status':'ready','mower_id':mower['id'],'main_version':VERSION,'rows':rows,'freshness':freshness,
            'fresh_for_ms':max(0,round((FRESH_SECONDS-age)*1000)) if freshness=='recent' else 0,
            'ip_address':{'status':'not_read','reason':'The native IP getter requires advanced access.'},
            'capture':{'started_at':record['captured_at'],'finished_at':record['finished_at'],'sha256':fingerprint(record)}}


class NativeConnectivityBridge(FixedPublicReadBridge):
    reader_name='capture_connectivity.py';capture_slug='connectivity';capture_status='PUBLIC_CONNECTIVITY_CAPTURED';label='connectivity'
