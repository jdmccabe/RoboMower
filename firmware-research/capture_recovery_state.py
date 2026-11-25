"""Exact-version restart-gate snapshot; no fault clearing or motion commands.

Offline by default. Optional service authentication adds three read-only HMI,
internal-state and charging getters. No operator PIN, keep-alive, reset, settings,
simulation, safety acknowledgement or firmware operation is exposed.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import struct

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import READ, frame
from ble_tls_trust_test import TrustSession, ADDRESS
from ble_service_read import service_key
import startup_no_pico as startup

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / 'private/main-p21na-112-3-model.json'
PRIVATE = ROOT / 'private/restart-analysis-20261024'
PUBLIC = 'IAUTHENTICAITON_LEVEL_NONE'
SERVICE = 'IAUTHENTICATION_LEVEL_SERVICE'
OPS = ((4586, 1), (4586, 2), (4586, 3), (4586, 6), (4586, 8), (4586, 14),
       (4586, 19), (4586, 100), (5000, 25), (4658, 0), (5100, 4), (5100, 5),
       (5100, 12), (4464, 0), (4464, 5), (4464, 9), (4466, 10), (4466, 12),
       (4466, 13), (4466, 14), (4466, 15), (4466, 16), (4664, 8), (4664, 12),
       (4736, 1), (4674, 1), (4106, 20), (5436, 0), (4486, 3), (4486, 4),
       (4486, 8), (5114, 0), (5114, 10))
AUTH = {(4664, n) for n in (0, 10, 11, 15, 22)}


def require(value, message):
    if not value:
        raise RuntimeError(message)


@lru_cache(maxsize=1)
def model():
    return json.loads(MODEL.read_text())['body']


def method(op):
    matches = []
    for m in model()['methods']:
        protocol = {p['key']: p['value'] for p in m['protocol']}
        if protocol.get('msgType') == str(op[0]) and protocol.get('subCmd') == str(op[1]):
            matches.append(m)
    require(len(matches) == 1, 'One exact native method required')
    m = matches[0]
    require(op in OPS and not m.get('inParams') and m.get('outParams'), 'Only fixed zero-argument getters allowed')
    require(PUBLIC in m['loginLevels'] or SERVICE in m['loginLevels'], 'Public or service getter required')
    return m


def scalar_type(name):
    types = {t['name']: t for t in model()['types']}
    enums, seen = {}, set()
    while name in types:
        require(name not in seen, 'Recursive scalar alias')
        seen.add(name)
        t = types[name]
        if t.get('enums'):
            enums = {int(e['value'], 0): e['key'] for e in t['enums']}
        name = t['type']
    require(name in ('bool', 'uint8', 'uint16', 'uint32', 'sint32'), 'Unsupported fixed scalar')
    return name, {'bool': 1, 'uint8': 1, 'uint16': 2, 'uint32': 4, 'sint32': 4}[name], enums


def decode(op, data):
    params = method(op)['outParams']
    specs = [scalar_type(p['type']) for p in params]
    require(len(data) == sum(x[1] for x in specs), 'Native output length differs')
    result, offset = {}, 0
    for p, (kind, width, enums) in zip(params, specs):
        value = int.from_bytes(data[offset:offset + width], 'little', signed=kind == 'sint32')
        require(kind != 'bool' or value in (0, 1), 'Noncanonical native boolean')
        item = dict(value=bool(value) if kind == 'bool' else value)
        if enums:
            item['enum'] = enums.get(value, 'UNRECOGNIZED_NATIVE_VALUE')
        result[p['name']] = item
        offset += width
    return result


class RecoverySession(TrustSession):
    def prepare_request(self, packet):
        if packet[8] == 1 and len(packet) >= 20 and packet[10] == 0:
            op = struct.unpack_from('<HH', packet, 12)
            require(op in set(OPS) | AUTH | {(96, 0), (4698, 10)}, 'Outside recovery snapshot allowlist')
            if op not in AUTH:
                require(packet[16:18] == b'\0\0', 'Getter arguments forbidden')
        return super().prepare_request(packet)

    async def request(self, *args, **kwargs):
        raise RuntimeError('Operator/PIN helper disabled')

    async def check(self, *args, **kwargs):
        raise RuntimeError('Operator/PIN helper disabled')

    async def getter(self, op):
        request = frame(self.channel, b'\0\xaf' + struct.pack('<HHH', *op, 0))
        reply = await self.exchange(request, lambda p: len(p) >= 21 and
                                    p[10:16] == b'\1\xaf' + struct.pack('<HH', *op))
        require(len(reply) == int.from_bytes(reply[17:19], 'little') + 21, 'Malformed getter response')
        return reply[16], reply[19:-2]


async def capture(run, record, service):
    def persist():
        (run / 'result.json').write_text(json.dumps(record, indent=2) + '\n')
    device = BLEDevice(ADDRESS, 'AM440 iQ', None)
    async with BleakClient(device, timeout=12, pair=False,
                           winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = RecoverySession(client)
        await client.start_notify(READ, session.receive)
        primary = None
        try:
            await asyncio.sleep(5)
            await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
            identity = session.report['queries']
            require(len(identity) == 2 and all(x['result'] == 0 for x in identity)
                    and identity[0]['text'] == startup.VERSION and identity[1]['value'] == 123456789,
                    'Exact owner mower and Main version required')
            record['identity_verified'] = True
            if service:
                await session.authenticate_service(service_key(ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                require(await session.service(4664, 0) == b'\2', 'Service login required')
            record['queries'] = []
            for op in OPS:
                m = method(op)
                item = dict(family=m['family'], command=m['command'], operation=list(op))
                if not service and PUBLIC not in m['loginLevels']:
                    item.update(status='SKIPPED_SERVICE_ONLY', values=None)
                else:
                    code, data = await session.getter(op)
                    item.update(result=code, payload_hex=data.hex(), values=decode(op, data) if code == 0 else None)
                record['queries'].append(item)
                persist()
            record['status'] = 'READ_ONLY_TYPED_RECOVERY_GATES_CAPTURED'
        except Exception as error:
            primary = error
            raise
        finally:
            try:
                if service:
                    await session.service(4664, 15)
                    require(await session.service(4664, 0) == b'\0', 'Logout unconfirmed')
                    record['final_login_level'] = 0
            except Exception as error:
                record['logout_error'] = str(error)
                if primary is None:
                    raise
            finally:
                await startup.close(client, session, record)
                persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--service', action='store_true')
    args = parser.parse_args()
    for op in OPS:
        m = method(op)
        for p in m['outParams']:
            scalar_type(p['type'])
    if not args.execute:
        print('OFFLINE_TYPED_READ_ONLY_RECOVERY_CAPTURE_VALIDATED_' + str(len(OPS)) + '_GETTERS')
        return 0
    run = PRIVATE / ('recovery-gates-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    record = dict(status='PREPARED_READ_ONLY_RECOVERY_SNAPSHOT', service_requested=args.service,
                  source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  model_sha256=hashlib.sha256(MODEL.read_bytes()).hexdigest(),
                  started_utc=datetime.now(timezone.utc).isoformat(),
                  scope='Fixed zero-argument getters; optional service2/login0 only. No PIN, keep-alive, Start, fault clear, latch reset, configuration, simulation or firmware operation.',
                  limits='A Bluetooth link may wake a processor. This snapshot alone does not reproduce failed Start.')
    print('RUN_DIRECTORY=' + str(run), flush=True)
    try:
        asyncio.run(capture(run, record, args.service))
        code = 0
    except Exception as error:
        record.update(status='RECOVERY_SNAPSHOT_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
        code = 1
    record['finished_utc'] = datetime.now(timezone.utc).isoformat()
    (run / 'result.json').write_text(json.dumps(record, indent=2) + '\n')
    print(record['status'], flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
