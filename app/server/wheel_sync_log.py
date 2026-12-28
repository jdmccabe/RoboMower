"""One finite Main sensor study. Kept outside the survey inbox and map history."""
import struct
from .collector_decode import SCHEMA, VERSION, recording_rows, require, uint
from .wheel_sync import summarize

PERIOD_MS = 100
CYCLES = 100
# Distinct operation/selector pairs are essential. The collector uses a map,
# so two reads of the same IMU index would overwrite one another.
FIELDS = {
    'wheel_left_speed': (4338,3,1,'<h',('speed',)),
    'imu_orientation': (4786,4,0,'<hhhH',('roll_tenths','pitch_tenths','yaw_tenths','time')),
    'wheel_right_speed': (4338,3,0,'<h',('speed',)),
    'odometry_pose': (4300,1,None,'<iiiI',('x_raw','y_raw','heading_raw','time')),
    'imu_ready': (4786,8,0,'<B',('value',)),
    'imu_reliable': (4786,11,0,'<B',('value',)),
    'odometry_ready': (4300,2,None,'<B',('value',)),
    'sensor_ok': (4958,4,None,*SCHEMA[4958,4][1:]),
    'driver_speed': (5000,26,None,*SCHEMA[5000,26][1:]),
    'blade_rpm': (5318,7,0,*SCHEMA[5318,7][1:]),
    'pose_before': (5242,5,None,*SCHEMA[5242,5][1:]),
    'reliable_before': (5242,9,None,*SCHEMA[5242,9][1:]),
    'ready_before': (5242,8,None,*SCHEMA[5242,8][1:]),
}
SPECS = {(major<<16|minor,selector):(key,fmt,names)
         for key,(major,minor,selector,fmt,names) in FIELDS.items()}


def readings(groups):
    values = {}
    for group,commands in groups.items():
        require(type(commands) is dict, 'Malformed recording group')
        for op,entry in commands.items():
            require(uint(op), 'Unexpected sensor ID')
            if group=='fl':
                require(type(entry) is dict and all(uint(i) for i in entry), 'Missing selector')
            else:
                entry={None:entry}
            for selector,payload in entry.items():
                require((op,selector) in SPECS,'Unexpected sensor or selector')
                key,fmt,names=SPECS[op,selector]
                if type(payload) is not bytes or len(payload)!=struct.calcsize(fmt):
                    continue
                fields=dict(zip(names,struct.unpack(fmt,payload)))
                if key in ('sensor_ok','imu_ready','odometry_ready','ready_before','reliable_before'):
                    require(fields['value'] in (0,1),'Invalid sensor flag')
                if key=='blade_rpm':
                    require(fields['motor']==0,'Wrong blade motor')
                values[key]=fields
    return values


def decode_study(raw):
    # A file is one finite observation. Never join across files or borrow
    # acquisition time from the network. Some Main logs omit the sequence.
    rows,sequence=recording_rows(raw,CYCLES)
    frames=[]
    for i,row in enumerate(rows):
        v=readings(row['rsp'][0]['a']) if row['rsp'] else {}
        imu=v.get('imu_orientation',{})
        frames.append(dict(index=row.get('sc',i), unsequenced=not sequence,
            session=0, reference_ms=row['ms'], st_raw=row['st'],
            complete=v.keys()==FIELDS.keys(),ready=all(v.get(k,{}).get('value')==1
                for k in ('sensor_ok','imu_ready','odometry_ready')),
            imu_ms=imu.get('time'),yaw_tenths=imu.get('yaw_tenths'),
            imu_reliability_raw=v.get('imu_reliable',{}).get('value'),
            pose_ticks=v.get('odometry_pose',{}).get('time'),
            left=v.get('wheel_left_speed',{}).get('speed'),right=v.get('wheel_right_speed',{}).get('speed'),
            readings=v,missing=sorted(FIELDS.keys()-v.keys())))
    return dict(version=VERSION,source='finite_native_recording',frames=frames,sequence_present=sequence,
                timing=summarize(frames),terrain_qualified=False,cutting_credit=False)
