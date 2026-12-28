"""Persist fixed native sensor captures without granting terrain or cutting credit."""
from datetime import datetime,timezone
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import threading
from uuid import UUID
from .map_locations import NativeLocationBridge,LocationError,VERSION,ROOT,serial_number,timestamp
from .onboard_frame import frame_id
from .validation import fingerprint
from . import wheel_study

SCHEMA_SHA256='ec94f821f22655486646fea398dafb1627bc122f1624316e3c1be5479fc6d175'
MAX_CAPTURE_BYTES=2*1024*1024

def require(value,message):
    if not value:raise ValueError(message)

def contract():
    raw=(ROOT/'firmware-research/native_telemetry_schema.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest()==SCHEMA_SHA256,'The native telemetry schema changed.')
    return json.loads(raw)

def number(value,low=0,high=55000):return type(value) in (int,float) and low<=value<=high and math.isfinite(value)

def decode_rows(rows,declared,start,finish):
    require(isinstance(rows,list) and len(rows)==len(declared),'Incomplete native sensor rows.')
    values={};times={};previous=start
    for row,spec in zip(rows,declared):
        require(isinstance(row,dict) and all(row.get(k)==spec[k] for k in ('key','name','operation','arguments_hex')),'Unexpected native sensor getter or argument.')
        began=timestamp(row.get('started_at'));at=timestamp(row.get('observed_at'))
        require(previous<=began<=at<=finish and number(row.get('elapsed_ms')),'Invalid native sensor timing.')
        previous=at;code=row.get('result');require(type(code) is int and 0<=code<=255,'Invalid native result code.')
        times[spec['key']]={'started_at':began.isoformat(),'observed_at':at.isoformat(),'elapsed_ms':row['elapsed_ms'],'result':code}
        if code:
            require(row.get('values') is None,'Failed native getter supplied values.');values[spec['key']]=None;continue
        fields=row.get('values');require(isinstance(fields,dict) and set(fields)=={s[0] for s in spec['outputs']},'Malformed native fields.')
        decoded={}
        for name,kind,width,unit,_ in spec['outputs']:
            data=fields[name];require(isinstance(data,dict) and data.get('units')==unit,'Native units differ from the exact schema.')
            value=data.get('value')
            if kind=='bool':require(type(value) is bool,'Invalid native boolean.')
            else:
                signed=kind.startswith('sint');low=-(1<<(width*8-1)) if signed else 0;high=(1<<(width*8-1))-1 if signed else (1<<(width*8))-1
                require(type(value) is int and low<=value<=high,'Native value exceeds its declared width.')
            decoded[name]=value
        for name,_,_,_,_ in spec['inputs']:
            if name in decoded:require(decoded[name]==int(spec['arguments_hex'],16),'Native getter echoed a different motor or sensor index.')
        values[spec['key']]=decoded
    return values,times

def frame_matches(snapshot,site,registered,context):
    if not site or not registered:return False
    mid=snapshot['mower']['id'];serial=serial_number(snapshot['mower'].get('serial_number'));native=registered.get('native') or {}
    if (registered.get('mower_id')!=mid or registered.get('serial_number')!=serial or native.get('serial_number')!=serial
        or native.get('version')!=VERSION or registered.get('map_sha256')!=site.get('source_sha256')
        or (registered.get('calibration') or {}).get('frame')!='native_east_north_mm_matches_export'):return False
    origin=context.get('origin');tower=context.get('tower');entry=context.get('entry')
    return bool(origin and tower and entry and native.get('origin')=={'latitude':origin['latitude']/1e7,'longitude':origin['longitude']/1e7}
                and native.get('tower')==[tower['x'],tower['y']] and native.get('entry')==[entry['x'],entry['y']])

def capture_matches_mower(payload, serial):
    record = payload['record']
    identity = record.get('identity') or {}
    return (serial is not None and record.get('identity_verified') is True and identity.get('serial_number') == serial
            and identity.get('version') == VERSION and record.get('schema_sha256') == SCHEMA_SHA256)

def registered_capture(snapshot, site, registration, frame, capture):
    origin = capture['context'].get('origin')
    if frame is None or not origin:
        return False
    try:
        if frame_id(origin['latitude'],origin['longitude']) != frame:
            return False
    except ValueError:
        return False
    return capture['frame_matches'] is True or frame_matches(snapshot,site,registration,capture['context'])

def decode_capture(record,snapshot,site,registered):
    require(isinstance(record,dict),'Malformed native capture.')
    require(snapshot.get('source')=='cloud','Native readings require the selected real-mower workspace.')
    declared=contract();identity=record.get('identity') or {}
    wheels=record.get('format')==wheel_study.FORMAT
    if wheels:declared['sample']=wheel_study.profile(declared)
    require((wheels or record.get('format')=='robomower-native-telemetry-v1') and record.get('status') in ('NATIVE_TELEMETRY_CAPTURED','NATIVE_TELEMETRY_PARTIAL')
        and record.get('identity_verified') is True and type(identity.get('serial_number')) is int
        and identity['serial_number']==serial_number(snapshot['mower'].get('serial_number')) and identity.get('version')==VERSION
        and record.get('schema_sha256')==SCHEMA_SHA256,'Native telemetry identity, version or schema does not match this mower.')
    cid=record.get('capture_id')
    try:require(isinstance(cid,str) and str(UUID(cid))==cid,'Invalid native capture ID.')
    except (ValueError,AttributeError,TypeError):raise ValueError('Invalid native capture ID.') from None
    start=timestamp(record.get('captured_at'));finish=timestamp(record.get('finished_at'));require(start<=finish,'Invalid capture timing.')
    context,context_times=decode_rows(record.get('context'),declared['context'],start,finish)
    samples=record.get('samples');require(isinstance(samples,list) and 1<=len(samples)<=(wheel_study.MAX_SAMPLES if wheels else 10),'No complete bounded native samples.')
    framed=frame_matches(snapshot,site,registered,context);normalized=[];previous=max(timestamp(t['observed_at']) for t in context_times.values())
    for index,sample in enumerate(samples):
        began=timestamp(sample.get('started_at'));at=timestamp(sample.get('finished_at'))
        require(type(sample.get('index')) is int and sample['index']==index and previous<=began<=at<=finish and number(sample.get('elapsed_ms')),'Invalid native sample ordering.')
        previous=at;q,times=decode_rows(sample.get('queries'),declared['sample'],began,at)
        def value(key,field):return (q.get(key) or {}).get(field)
        def angle(key,field):
            v=value(key,field);return v/10 if type(v) is int and -3600<=v<=3600 else None
        pos=q.get('pose_before') or {};end=q.get('pose_after') or {};rpm=value('blade_rpm','speed')
        reliable=all(value(k,f) is True for k,f in (('ready_before','isReady'),('ready_after','isReady'),('reliable_before','isReliable'),('reliable_after','isReliable')))
        position_ok=reliable and all(type(p.get('accuracyXY')) is int and p['accuracyXY']>0 for p in (pos,end))
        # Receipt windows are evidence of skew, not proof of simultaneous acquisition.
        timing_ok=sample['elapsed_ms']<=2000 and (at-began).total_seconds()<=2
        point=[pos['x'],pos['y']] if framed and position_ok and timing_ok else None
        sensor_ok=value('sensor_ok','isOk') is True
        blade_running=(rpm is not None and rpm>0 and value('blade_state','runningState')==2
            and value('blade_errors','defect') is False and value('blade_errors','blocked') is False)
        missing=[key for key,v in q.items() if v is None]
        normalized.append({'id':cid+'/'+str(index),'observed_at':at.isoformat(),'started_at':began.isoformat(),'duration_ms':sample['elapsed_ms'],
            'point':point,'position':{'x_mm':pos.get('x'),'y_mm':pos.get('y'),'z_mm':pos.get('z'),'heading_deg':angle('pose_before','heading'),
                 'accuracy_mm':pos.get('accuracyXY'),'heading_accuracy_deg':angle('pose_before','accuracyHeading'),'reliable':reliable,
                 'end_x_mm':end.get('x'),'end_y_mm':end.get('y'),'cutter_x_mm':value('cutter_position','x'),'cutter_y_mm':value('cutter_position','y')},
            'orientation':{'roll_deg':angle('orientation','roll'),'pitch_deg':angle('orientation','pitch'),'yaw_deg':angle('orientation','yaw'),
                'slope_deg':angle('slope','slope'),'sensor_ok':sensor_ok,'imu_ready':value('imu_ready','isReady'),
                'imu_reliability_raw':value('imu_reliable','isReliable'),'imu_time_raw_ms':value('imu_orientation','time')},
            'motion':{'driver_mm_s':value('driver_speed','speed'),'right_mm_s':value('wheel_right_speed','speed'),'left_mm_s':value('wheel_left_speed','speed'),
                'right_rotation_raw':value('wheel_right_rotation','counter'),'left_rotation_raw':value('wheel_left_rotation','counter')},
            'blade':{'measured_rpm':rpm,'running_state':value('blade_state','runningState'),'feedback_running':blade_running,
                'defect':value('blade_errors','defect'),'blocked':value('blade_errors','blocked')},
            'odometry':{'ready':value('odometry_ready','isReady'),'raw_pose':q.get('odometry_pose'),'units':'not_declared'},
            'state':{'state':value('mower_state','mowerState'),'activity':value('mower_activity','mowerActivity')},
            'quality':{'frame_matches':framed,'position_available':position_ok,'within_pairing_window':timing_ok,'unavailable_getters':missing,
                'terrain_qualified':False,'cutting_credit':False,'terrain_note':'Mounting, angle signs and dynamic effects need independent calibration.',
                'cutting_note':'Blade-off sample; no cutting credit.' if rpm==0 else 'Cutter footprint, timing and position errors need qualification.'},'read_windows':times})
    return {**({'wheel_study':wheel_study.summarize(normalized)} if wheels else {}),
        'capture_id':cid,'observed_at':finish.isoformat(),'status':'partial' if record['status'].endswith('PARTIAL') else 'ready',
        'map_sha256':site.get('source_sha256') if site else None,'frame_matches':framed,'context':context,'samples':normalized}

class NativeTelemetry:
    def __init__(self,store):self.store=store

    def accept(self,snapshot,site,registered,record):
        raw=json.dumps(record,allow_nan=False,separators=(',',':'))
        require(len(raw.encode())<=MAX_CAPTURE_BYTES,'Native capture exceeds 2 MiB.')
        decoded=decode_capture(record,snapshot,site,registered);mid=snapshot['mower']['id'];digest=fingerprint(record)
        payload={'record':record,'decoded':decoded}
        with self.store.connect() as db:
            previous=db.execute('SELECT mower_id,fingerprint FROM native_telemetry WHERE capture_id=?',(decoded['capture_id'],)).fetchone()
            require(not previous or tuple(previous)==(mid,digest),'This native capture ID already has different data.')
            db.execute('INSERT OR IGNORE INTO native_telemetry(capture_id,mower_id,map_sha256,observed_at,sample_count,fingerprint,payload) VALUES(?,?,?,?,?,?,?)',
                (decoded['capture_id'],mid,decoded['map_sha256'],decoded['observed_at'],len(decoded['samples']),digest,json.dumps(payload,allow_nan=False)))
        return decoded

    def view(self,mid,map_sha):
        with self.store.connect() as db:
            counts=db.execute('SELECT COUNT(*),COALESCE(SUM(sample_count),0) FROM native_telemetry WHERE mower_id=?',(mid,)).fetchone()
            rows=db.execute('SELECT payload FROM native_telemetry WHERE mower_id=? AND map_sha256=? ORDER BY observed_at DESC,rowid DESC LIMIT 50',(mid,map_sha)).fetchall()
            wheel=db.execute("""SELECT payload FROM native_telemetry WHERE mower_id=? AND map_sha256=?
                AND json_extract(payload,'$.record.format')=? ORDER BY observed_at DESC,rowid DESC LIMIT 1""",
                (mid,map_sha,wheel_study.FORMAT)).fetchone()
        captures=[json.loads(r[0])['decoded'] for r in rows];samples=[s for c in captures for s in reversed(c['samples'])]
        # A normal sensor read must not hide the last study or change its rows.
        # Re-evaluate saved samples with the current detector without rewriting evidence.
        study=None
        if wheel:
            decoded=json.loads(wheel[0])['decoded']
            measurements=decoded['samples']
            study=dict(observed_at=decoded['observed_at'],status=decoded['status'],
                       summary=wheel_study.summarize(measurements),
                       rows=[{k:s[k] for k in ('id','observed_at','motion','position','orientation')} for s in measurements])
            if captures[0]['capture_id']==decoded['capture_id']:
                captures[0]['wheel_study']=study['summary']
        return {'status':'ready' if samples else 'needs_read','source':'native_ble','mower_id':mid,'map_sha256':map_sha,
            'last_wheel_study':study,
            'capture_count':counts[0],'sample_count':counts[1],'captures_for_map':len(captures),'samples':samples[:150],
            'truncated':counts[0]>len(captures) or len(samples)>150,'latest_capture':{k:v for k,v in captures[0].items() if k!='samples'} if captures else None,
            'qualification':{'terrain':False,'cutting':False,'dead_reckoning':False},
            'note':'Raw sensor observations with sequential receipt windows. No terrain calibration, cutting credit or navigation change.'}

    def iterate(self,mid):
        with self.store.connect() as db:
            cursor=db.execute('SELECT payload FROM native_telemetry WHERE mower_id=? ORDER BY observed_at,rowid',(mid,))
            while rows:=cursor.fetchmany(20):
                for row in rows:yield json.loads(row[0])

    def recent(self,mid,limit):
        with self.store.connect() as db:
            for (payload,) in db.execute('SELECT payload FROM native_telemetry WHERE mower_id=? ORDER BY observed_at DESC,rowid DESC LIMIT ?',
                                         (mid,limit)):
                yield json.loads(payload)

    def saved_capture(self,mid,capture_id):
        with self.store.connect() as db:
            row=db.execute('SELECT payload FROM native_telemetry WHERE mower_id=? AND capture_id=?',(mid,capture_id)).fetchone()
        return json.loads(row[0]) if row else None

    def for_backup(self,mid,max_bytes=32*1024*1024):
        rows=[];size=0
        for row in self.iterate(mid):
            size+=len(json.dumps(row,ensure_ascii=False).encode())
            require(size<=max_bytes,'Native history exceeds the reference backup budget. Export native telemetry separately.')
            rows.append(row)
        return rows

class NativeTelemetryBridge(NativeLocationBridge):
    def __init__(self,location_bridge,root=ROOT):
        super().__init__(root)
        self.lock=getattr(location_bridge,'lock',None) or threading.Lock()
        self.script=self.root/'firmware-research/capture_native_telemetry.py'
        self.capture_root=self.root/'app/private/telemetry'

    def capture(self,snapshot,*,wheels=False):
        config=self.configuration(snapshot)
        if config is None:raise LocationError('The native sensor reader is not configured for this mower.')
        if not self.lock.acquire(blocking=False):raise LocationError('A nearby sensor or position read is already running.')
        try:
            serial,address=config
            result=subprocess.run([str(self.python),str(self.script),'--execute',*(['--wheel-study'] if wheels else ['--samples','3']),'--address',address,'--serial',str(serial)],
                cwd=self.script.parent,capture_output=True,text=True,encoding='utf-8',timeout=70,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            summary=json.loads(result.stdout.strip().splitlines()[-1])
            if summary.get('status') not in ('NATIVE_TELEMETRY_CAPTURED','NATIVE_TELEMETRY_PARTIAL'):
                raise LocationError('The native sensor read did not reach a complete sample. Keep the mower awake and nearby; nothing was retried.')
            path=Path(summary['output']).resolve()
            if not path.is_relative_to(self.capture_root.resolve()) or path.suffix!='.json' or path.stat().st_size>MAX_CAPTURE_BYTES:raise ValueError()
            record=json.loads(path.read_text(encoding='utf-8'))
            if (record.get('format')==wheel_study.FORMAT)!=wheels:raise ValueError()
            return record
        except (subprocess.SubprocessError,OSError,ValueError,KeyError,IndexError):
            raise LocationError('The native sensor reader did not complete; earlier samples remain saved.') from None
        finally:self.lock.release()
