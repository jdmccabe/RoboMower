"""Device-bound public start-state reports and a fixed nearby capture bridge."""
from datetime import datetime,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import threading

from .map_locations import FRESH_SECONDS,ROOT,VERSION,LocationError,NativeLocationBridge,decode_rows,serial_number,timestamp
from .recovery_reference import BOOLEAN_LABELS,FIELDS,display_value
from .validation import fingerprint

SCHEMA_SHA256='169ce00d92ee8838ee1a5370460102c41723808f2046846e245e711f7d8625f4'
MAX_BYTES=128*1024
REPORT_FIELDS={key:field for key,field in FIELDS.items() if key not in ('wheel_gate','blade_gate','height_gate')}
REPORT_FIELDS.update({
    'mode':('Status','Operating mode','MowerApp.GetMode','modeOfOperation','enum'),
    'waiting_for_start':('Status','Waiting for Start trigger','MowerApp.IsWaitingForStartTrigger','isWaiting','yesno'),
    'planner_restriction':('Status','Planner restriction','Planner.GetRestrictionReason','restrictionReason','enum'),
    'confirmable':('Status','Error reported confirmable','MowerApp.IsErrorConfirmable','confirmable','yesno'),
    'local_operator':('STOP','Local operator logged in','Authentication.IsLocalOperatorLoggedIn','localOperatorLoggedIn','yesno'),
    'stop_protection':('STOP','STOP protection','TheftProtection.GetStopProtectionEnabled','StopProtectionEnabled','active'),
    'battery':('System','Battery level','Battery.GetBatteryLevel','batteryLevel','percent'),
    'power_mode':('System','Power mode','SystemPower.GetPowerMode','mode','enum'),
    'integrity_error':('System','Integrity message','SystemIntegrity.GetError','errCode','error'),
    'integrity_count':('System','Active integrity errors','SystemIntegrity.GetNumberOfActiveErrors','errors','count'),
    'hmi_state':('System','Display state','Hmi.GetInternalState','internalState','enum'),
})
REASON_LABELS={
    'pinCodeNeeded':'Safety PIN required','stopButtonActive':'STOP active','onOffSwitchInactive':'Power switch inactive',
    'memoryFailure':'Memory fault','powerModeLedFailure':'Power-mode LED fault',
    'twoSeparateActionsNeeded':'Two-action acknowledgement required','noLoopSignal':'Loop signal unavailable',
    'outsideBoundary':'Outside boundary','tiltSensorFailure':'Tilt-sensor fault','upsideDown':'Upside down',
    'isCharging':'Charging','collisionSensorFailure':'Collision-sensor fault','isSpeedAboveLimit':'Speed above limit',
    'childFootWheelBlocked':'Foot protection blocked wheel','lifted':'Lift reported','tilted':'Tilt reported',
    'collision':'Collision reported','childfoot':'Foot protection active','needWarningSound':'Warning sound required',
    'standStillTimedOut':'Standstill timed out',
}


def require(condition,message):
    if not condition:
        raise ValueError(message)


def contract():
    raw=(ROOT/'firmware-research/start_requirements_schema.json').read_bytes()
    require(sha256(raw).hexdigest()==SCHEMA_SHA256,'The public start schema changed.')
    document=json.loads(raw)
    require(document['version']==VERSION,'Unsupported public start schema.')
    return {method['name']:method for method in document['methods']}


def decode_capture(record,serial,declared):
    require(isinstance(record,dict) and record.get('status')=='PUBLIC_START_REQUIREMENTS_CAPTURED'
            and record.get('identity_verified') is True,'The nearby start-state read did not complete.')
    identity=record.get('identity') or {}
    require(type(identity.get('serial_number')) is int and identity['serial_number']==serial
            and identity.get('version')==VERSION,'The start-state report belongs to another mower or firmware.')
    require(record.get('schema_sha256')==SCHEMA_SHA256,'The start-state report uses an unsupported schema.')
    try:
        start=timestamp(record.get('captured_at'))
        finish=timestamp(record.get('finished_at'))
        require(0<=(finish-start).total_seconds()<=60,'The nearby read window is invalid.')
        values,times=decode_rows(record.get('queries'),declared,finish.isoformat())
        for row in record['queries']:
            require(type(row['result']) is int and 0<=row['result']<=255,'The getter result code is invalid.')
            require(start<=timestamp(row.get('observed_at'))<=finish,'A getter receipt falls outside the capture window.')
    except LocationError as error:
        raise ValueError(str(error)) from error
    return values,times


def enum_label(value,spec):
    name=spec[4].get(str(value))
    if name is None:
        return f'Code {value}'
    prefix=os.path.commonprefix(list(spec[4].values()))
    prefix=prefix[:prefix.rfind('_')+1] if '_' in prefix else 'State' if name.startswith('State') else ''
    text=re.sub(r'(?<=[a-z])(?=[A-Z])',' ',name.removeprefix(prefix)).replace('_',' ').lower()
    return text[:1].upper()+text[1:]


def reading_label(value,kind,spec):
    if value is None:
        return None
    if kind in BOOLEAN_LABELS:
        return display_value(value,kind)
    if kind=='yesno':
        return 'Yes' if value else 'No'
    if kind=='percent':
        return f'{value}%'
    label=enum_label(value,spec) if spec[4] else str(value)
    return f'{value} · {label}' if kind=='error' else label


class StartRequirements:
    def __init__(self,root):
        self.root=Path(root)
        self.lock=threading.RLock()

    def path(self,mower_id):
        return self.root/(sha256(mower_id.encode()).hexdigest()+'.json')

    def _read(self,mower_id):
        path=self.path(mower_id)
        try:
            with path.open('rb') as stream:
                raw=stream.read(MAX_BYTES+1)
        except FileNotFoundError:
            return None
        except OSError:
            raise ValueError('The saved start-state report could not be read.') from None
        require(len(raw)<=MAX_BYTES,'The saved start-state report exceeds its size limit.')
        try:
            document=json.loads(raw)
        except (UnicodeError,ValueError):
            raise ValueError('The saved start-state report is unreadable.') from None
        require(isinstance(document,dict) and isinstance(document.get('capture'),dict) and document.get('schema_version')==1
                and document.get('mower_id')==mower_id,'The saved start-state report does not match this mower.')
        require(document.get('capture_sha256')==fingerprint(document.get('capture')),'The saved start-state checksum differs.')
        return document

    def accept(self,snapshot,record):
        mower=snapshot['mower']
        serial=serial_number(mower.get('serial_number'))
        require(serial is not None,'A verified account serial is required.')
        decode_capture(record,serial,contract())
        document={'schema_version':1,'mower_id':mower['id'],'capture':record,'capture_sha256':fingerprint(record)}
        raw=json.dumps(document,ensure_ascii=False,indent=2)
        require(len(raw.encode('utf-8'))<=MAX_BYTES,'The start-state report exceeds its size limit.')
        with self.lock:
            previous=self._read(mower['id'])
            if (previous and previous['capture']['identity']['serial_number']==serial and
                timestamp(previous['capture']['finished_at'])>timestamp(record['finished_at'])):
                return
            self.root.mkdir(parents=True,exist_ok=True)
            path=self.path(mower['id'])
            temporary=path.with_suffix('.tmp')
            temporary.write_text(raw,encoding='utf-8')
            temporary.replace(path)

    def view(self,snapshot,now=None):
        mower=snapshot['mower']
        empty={'status':'needs_read','mower_id':mower['id']}
        document=self._read(mower['id'])
        serial=serial_number(mower.get('serial_number'))
        if not document or serial is None or (document['capture'].get('identity') or {}).get('serial_number')!=serial:
            return empty
        declared=contract()
        record=document['capture']
        values,times=decode_capture(record,serial,declared)
        rows=[]
        for key,(group,label,method,field,kind) in REPORT_FIELDS.items():
            specs={output[0]:output for output in declared[method]['outputs']} if method in declared else {}
            spec=specs.get(field)
            value=(values.get(method) or {}).get(field)
            if kind=='percent' and value is not None and not 0<=value<=100:
                value=None
            rows.append({'id':key,'group':group,'label':label,'value':value,
                         'display':reading_label(value,kind,spec) if spec else None,
                         'read_at':times.get(method),
                         'availability':'restricted' if spec is None else 'failed' if value is None else 'reported'})
        gate_values=values.get('SafetySupervisor.GetSafeGates') or {}
        reason_groups=[]
        for key,label,field,method in (
            ('wheel','Wheel start gate','wheelsOkToStart','SafetySupervisor.GetWheelGateStatus'),
            ('blade','Blade start gate','bladeOkToStart','SafetySupervisor.GetBladeGateStatus'),
            ('height','Cut-height start gate','heightOkToStart','SafetySupervisor.GetHeightGateStatus'),
        ):
            reasons=values.get(method)
            fields=[{'id':name,'label':REASON_LABELS[name],'value':(reasons or {}).get(name)}
                    for name,*_ in declared[method]['outputs']]
            reason_groups.append({'id':key,'label':label,'allowed':gate_values.get(field),
                                  'known':reasons is not None,'read_at':times.get(method),
                                  'gate_read_at':times.get('SafetySupervisor.GetSafeGates'),
                                  'active':[row for row in fields if row['value'] is True],'fields':fields})
        now=now or datetime.now(timezone.utc)
        oldest=min(times.values(),key=timestamp) if times else record['captured_at']
        age=(now-timestamp(oldest)).total_seconds()
        finish=timestamp(record['finished_at'])
        freshness='clock_mismatch' if (finish-now).total_seconds()>5 else 'stale' if age>FRESH_SECONDS else 'recent'
        return {'status':'ready','mower_id':mower['id'],'main_version':VERSION,'freshness':freshness,
                'fresh_for_ms':max(0,round((FRESH_SECONDS-age)*1000)) if freshness=='recent' else 0,
                'capture':{'started_at':record['captured_at'],'finished_at':record['finished_at'],
                           'sha256':document['capture_sha256']},'rows':rows,'reason_groups':reason_groups}


class NativeStartBridge(NativeLocationBridge):
    def __init__(self,location_bridge,root=ROOT):
        super().__init__(root)
        self.lock=getattr(location_bridge,'lock',None) or threading.Lock()
        self.script=self.root/'firmware-research/capture_start_requirements.py'
        self.capture_root=self.root/'app/private/start-requirements/captures'

    def capture(self,snapshot):
        config=self.configuration(snapshot)
        if config is None:
            raise LocationError('The nearby start-state reader is not configured for this mower.')
        if not self.lock.acquire(blocking=False):
            raise LocationError('A nearby read is already running.')
        try:
            serial,address=config
            result=subprocess.run([str(self.python),str(self.script),'--execute','--address',address,'--serial',str(serial)],
                cwd=self.script.parent,capture_output=True,text=True,encoding='utf-8',timeout=70,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            summary=json.loads(result.stdout.strip().splitlines()[-1])
            if result.returncode!=0 or summary.get('status')!='PUBLIC_START_REQUIREMENTS_CAPTURED':
                raise ValueError()
            path=Path(summary['output']).resolve()
            if not path.is_relative_to(self.capture_root.resolve()) or path.suffix!='.json' or path.stat().st_size>MAX_BYTES:
                raise ValueError()
            return json.loads(path.read_text(encoding='utf-8'))
        except (subprocess.SubprocessError,OSError,ValueError,KeyError,IndexError):
            raise LocationError('The nearby start-state read did not complete. The previous report was retained.') from None
        finally:
            self.lock.release()
