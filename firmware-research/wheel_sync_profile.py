"""Offline, finite wheel timing trial. No installer, channel selection or hardware I/O."""
import json
import struct
import cbor2
import capture_native_telemetry as native
import prepare_collector_channel8_native as envelope
import decode_collector_capture as decoder
from server.wheel_sync import ORDER
from server.wheel_sync_log import CYCLES, PERIOD_MS, FIELDS, SPECS


def build():
    native.audit_metadata()
    model=decoder.model()
    config=cbor2.loads(envelope.build_config())
    node,=config['nodes']
    specs={r['key']:r for r in native.definitions()['sample']}
    native.require(tuple(FIELDS)[:4]==ORDER and len(FIELDS)==len(SPECS),'Ambiguous sample sequence')
    commands=[]
    allowed=set()
    for key,(major,minor,index,fmt,fields) in FIELDS.items():
        spec=specs[key]
        payload=bytes([index]) if index is not None else b''
        native.require(spec['operation']==[major,minor] and spec['arguments_hex']==payload.hex(),
                       'Unexpected getter or selector')
        wire={'uint8':'B','bool':'B','uint16':'H','sint16':'h','uint32':'I','sint32':'i'}
        native.require(len(fields)==len(spec['outputs']) and
                       fmt=='<'+''.join(wire[p[1]] for p in spec['outputs']),'Unexpected response format')
        commands.append(dict(desc=spec['name'],msgType=str(major),subCmd=str(minor),
                             payload=payload.hex(),expectedRsp=bytes(struct.calcsize(fmt)).hex()))
        allowed.add((major,minor,payload))
    node['commands']=commands
    raw=cbor2.dumps(config)
    audit=decoder.command_config(raw,model,allowed)['commands']
    native.require(len(audit)==len(FIELDS) and all(r['in_audited_sensor_allowlist']
        and r['description']==r['method'] and r['known_side_effect'] is None for r in audit),'Unaudited command')
    # Manual start, finite run, one file, never delete prior files. No active
    # survey path, maintenance callback or slot is used by this experiment.
    settings=struct.pack('<B3x3I3B64sx',1,PERIOD_MS,CYCLES,1,1,0,0,b'Configs/RoboMowerSync1')
    return raw,settings


if __name__=='__main__':
    raw,settings=build()
    print(json.dumps(dict(commands=len(FIELDS),bytes=len(raw),settings_bytes=len(settings),
                          cycles=CYCLES,requested_period_ms=PERIOD_MS,installed=False)))
