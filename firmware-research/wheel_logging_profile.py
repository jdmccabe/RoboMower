"""Build the proposed Main 112.3 recording list offline. No installation."""
from hashlib import sha256
import cbor2
from capture_native_telemetry import definitions, audit_metadata
import logging_collector_profile as current

KEYS=('wheel_left_speed','wheel_right_speed','wheel_left_rotation','wheel_right_rotation')

def build():
    audit_metadata()
    original=current.build_config()
    if sha256(original).hexdigest()!='d4abc1832711c3dfeb825bd713f7eb04b9ccc6134cdf231c7c6126c78cdb5a28':
        raise ValueError('Unexpected survey profile')
    config=cbor2.loads(original)
    commands=config['nodes'][0]['commands']
    index=next(i for i,c in enumerate(commands) if c['desc']=='Driver.GetSpeed')+1
    rows={r['key']:r for r in definitions()['sample']}
    additions=[]
    for key in KEYS:
        row=rows[key]
        size=sum(field[2] for field in row['outputs'])
        additions.append(dict(desc=row['name'],msgType=str(row['operation'][0]),subCmd=str(row['operation'][1]),
                              payload=row['arguments_hex'],expectedRsp=bytes(size).hex()))
    commands[index:index]=additions
    raw=cbor2.dumps(config)
    if len(raw)>=24*1024 or len(commands)!=19 or commands[-1]['desc']!='RoboMower.LoggingMaintenanceV1':
        raise ValueError('Unexpected wheel study shape')
    return raw

if __name__=='__main__':
    raw=build()
    print(dict(bytes=len(raw),profile=sha256(raw).hexdigest(),installed=False))
