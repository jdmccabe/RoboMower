"""Fixed native telemetry profile; no hardware access or mutable configuration.

The last command is our bounded logging maintenance receipt. It flushes only
completed records every twelve native cycles and supplies a boot/cycle identity.
It never changes settings, motion, faults, PIN state or a network endpoint.
"""
from copy import deepcopy
import struct

import cbor2
import decode_collector_capture as decoder
import prepare_collector_channel8_native as observed

SLOT, GROUP, OFFSET, RECORD_BYTES = 8, 0x292, 0x2A8, 84
BASE_PATH = b'Configs/RoboMowerTelemetry1'
COMMAND_PATH = BASE_PATH.decode() + '.jbor'
TIMING = (5000, 0, 64)  # Native zero cycles means unlimited; bounded file count.
FLAGS = (1, 1, 1)  # Enabled, autostart, remove oldest owned log.
TOKEN = int.from_bytes(b'LGC8', 'little')
CONTROL = (4804, 3)
APPLY, RESTORE, TICK = 1, 2, 3
TICK_BYTES, FLUSH_CYCLES = 16, 12
READS = (
    ((5242, 5), b'', 'LocalPosition.GetCoordinate'),
    ((5242, 11), b'', 'LocalPosition.GetOrigin'),
    ((5242, 8), b'', 'LocalPosition.IsReady'),
    ((5242, 9), b'', 'LocalPosition.IsReliable'),
    ((5844, 1), b'', 'SafetySupervisor.IsPositionTrusted'),
    ((4958, 5), b'', 'Orientation.GetOrientation'),
    ((4958, 2), b'', 'Orientation.GetSlope'),
    ((4958, 4), b'', 'Orientation.IsSensorOk'),
    ((5000, 26), b'', 'Driver.GetSpeed'),
    ((5318, 7), b'\0', 'BladeMotorV2.GetMeasuredSpeed'),
    ((5318, 12), b'\0', 'BladeMotorV2.GetRunningState'),
    ((4586, 2), b'', 'MowerApp.GetState'),
    ((4586, 3), b'', 'MowerApp.GetActivity'),
    ((4586, 6), b'', 'MowerApp.GetError'),
)


def arguments(direction):
    if type(direction) is not int or direction not in (APPLY, RESTORE, TICK):
        raise ValueError('Only fixed logging apply, restore and maintenance')
    return struct.pack('<II', TOKEN, direction)


def channel_record():
    return struct.pack('<B3x3I3B64sx', 1, *TIMING, *FLAGS, BASE_PATH)


def commands():
    model = decoder.model()
    methods = decoder.method_index(model)
    types = {t['name']: t for t in model['types']}
    result = []
    for operation, payload, name in READS:
        method, = methods[operation]
        decoder.require(method['family'] + '.' + method['command'] == name,
                        'Exact native telemetry method required')
        specs = method['inParams']
        decoder.require((not specs and not payload) or
                        (len(specs) == 1 and specs[0]['name'] == 'motor' and
                         decoder.scalar(specs[0]['type'], types)[1][1] == 1 and payload == b'\0'),
                        'Only fixed getters and blade motor zero are allowed')
        width = sum(decoder.scalar(p['type'], types)[1][1] for p in method['outParams'])
        result.append(dict(desc=name, msgType=str(operation[0]), subCmd=str(operation[1]),
                           payload=payload.hex(), expectedRsp=bytes(width).hex()))
    result.append(dict(desc='RoboMower.LoggingMaintenanceV1', msgType=str(CONTROL[0]),
                       subCmd=str(CONTROL[1]), payload=arguments(TICK).hex(),
                       expectedRsp=bytes(TICK_BYTES).hex()))
    return result


def build_config():
    # Preserve the observed native envelope and mandatory fileType-first order.
    document = deepcopy(cbor2.loads(observed.build_config()))
    document['nodes'][0]['commands'] = commands()
    raw = cbor2.dumps(document)
    decoder.require(len(raw) < 24 * 1024 and len(document['nodes']) == 1,
                    'One bounded native command chain required')
    return raw


def receipt(raw):
    decoder.require(type(raw) is bytes and len(raw) == TICK_BYTES,
                    'Exact logging maintenance receipt required')
    boot, reset, cycle, flags = struct.unpack('<4I', raw)
    decoder.require(flags & 0xFF0000FC == 0, 'Unknown logging receipt flags')
    return dict(application_restarts=boot, counter_reset_time_raw=reset,
                collector_cycle=cycle, flush_requested=bool(flags & 1),
                flush_api_accepted=bool(flags & 2), login_level=(flags >> 8) & 255,
                collector_state=(flags >> 16) & 255,
                persistence_verified=False)


if __name__ == '__main__':
    raw = build_config()
    print(dict(status='OFFLINE_CONTINUOUS_LOGGING_PROFILE', bytes=len(raw),
               sha256=decoder.sha(raw), commands=len(commands()), hardware_contacted=False))
