"""Read fixed collector status after the exact diagnostic image is verified.

Offline by default. One service login, no operator PIN, writes, subscriptions,
acquisition, firmware activation or motion. Never retries a refused getter.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import struct

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from ble_status import frame
from ble_service_read import service_key
import collector_read_trial as trial
import prepare_collector_diagnostics as patch
import decode_collector_capture as decoder

GLOBALS = tuple(patch.GLOBAL_GETTERS)
CHANNEL_READS = ((5412, 11), (5412, 12), (5412, 19), (5412, 7), (5612, 0))
BOOLS = {(5412, n) for n in (0, 2, 11, 12, 13, 15)}
ALLOWED = ({(96, 0), (4698, 10), (4106, 20), (4586, 2), (4586, 6), (5000, 25),
            (4736, 1), (4674, 1), (4674, 2), (5826, 1), (4956, 0)}
           | {(5296, n) for n in (6, 7, 31, 38)}
           | {(4664, n) for n in (0, 10, 11, 15, 22)}
           | set(patch.GLOBAL_GETTERS) | set(patch.CHANNEL_GETTERS))


def audit(operation, payload):
    trial.require(operation in ALLOWED, 'Outside read-only management probe')
    if operation in patch.GLOBAL_GETTERS:
        trial.require(not payload, 'Global getter requires no arguments')
    elif operation in patch.CHANNEL_GETTERS:
        trial.require(len(payload) == 4 and int.from_bytes(payload, 'little') in patch.CHANNELS,
                      'Only generic channels8/9 are admitted')
    elif operation == (4664, 10):
        trial.require(payload == b'\2', 'Service authentication only; no Advanced challenge')


def decode_reply(operation, raw):
    if operation in BOOLS:
        trial.require(raw in (b'\0', b'\1'), 'Invalid native boolean reply')
        return bool(raw[0])
    if operation in ((5412, 4), (5412, 5)):
        trial.require(len(raw) == 4, 'Invalid channel-count width')
        return int.from_bytes(raw, 'little')
    if operation == (5412, 7):
        trial.require(len(raw) == 85, 'Native channel-config width differs')
        ms, cycles, files, chains, counter, enabled, auto, remove, path = struct.unpack('<4IH3B64s', raw)
        trial.require(all(x in (0, 1) for x in (enabled, auto, remove)), 'Invalid channel-config flags')
        trial.require(b'\0' in path, 'Unterminated channel basepath')
        return dict(msRepeatTime=ms, repeatCycles=cycles, numLogFiles=files, numChains=chains,
                    sequenceCounterId=counter, enabled=bool(enabled), autoStart=bool(auto),
                    removeOldestOutputFile=bool(remove), basepathName=path.split(b'\0', 1)[0].decode('ascii'))
    if operation == (5412, 19):
        model = decoder.model()
        method = patch.audit_model()[operation]
        return decoder.response_fields(method, raw, {x['name']: x for x in model['types']})
    # The debug reply includes a string and event structure. Preserve exact
    # bytes until their full marshaling is qualified; do not invent fields.
    trial.require(operation == (5612, 0) and 0 < len(raw) <= 512, 'Unexpected debug reply')
    return {'encoding': 'raw_native_reply', 'bytes': len(raw), 'payload_hex': raw.hex()}


async def execute(run, record):
    persist = lambda: trial.save(run / 'result.json', record)
    patch.audit_model()
    spec = trial.bundle('diagnostic', signed=True)
    async with BleakClient(BLEDevice(trial.old.accepted.ADDRESS, 'AM440 iQ', None), timeout=12, pair=False,
                           winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = await trial.access.linked(client, record)
        primary = None
        original_prepare = session.prepare_request

        def guarded(packet):
            if packet[8] == 1:
                trial.require(len(packet) >= 20 and packet[10] == 0, 'Unexpected management frame')
                operation = struct.unpack_from('<HH', packet, 12)
                payload = packet[18:-2]
                trial.require(len(payload) == int.from_bytes(packet[16:18], 'little'), 'Malformed request length')
                audit(operation, payload)
                key = '%s/%s' % operation
                record['rpc_counts'][key] = record['rpc_counts'].get(key, 0) + 1
            return original_prepare(packet)

        session.prepare_request = guarded
        try:
            # A valid version string is insufficient: never repeat the refused
            # collector call on an unmodified image or a changed candidate.
            kernel = trial.make_kernel(record)
            await kernel.fingerprint_image(session, spec['target'], record, 'diagnostic_blocks', persist)
            record['exact_diagnostic_image_verified'] = True
            record['service_authentication_started'] = True
            persist()
            await session.authenticate_service(service_key(trial.ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            trial.require(await session.service(4664, 0) == b'\2', 'Exact service login level required')

            async def getter(operation, payload=b''):
                audit(operation, payload)
                packet = frame(session.channel, b'\0\xaf' + struct.pack('<HHH', *operation, len(payload)) + payload)
                response = await session.exchange(packet, lambda p: len(p) >= 21 and p[10:16] == b'\1\xaf' + struct.pack('<HH', *operation))
                trial.require(len(response) == int.from_bytes(response[17:19], 'little') + 21, 'Reply framing differs')
                row = dict(operation=list(operation), channel=int.from_bytes(payload, 'little') if payload else None,
                           result=response[16], payload_hex=response[19:-2].hex())
                record['getters'].append(row)
                persist()
                trial.require(response[16] == 0, 'Management getter refused; no retry')
                row['decoded'] = decode_reply(operation, response[19:-2])
                persist()
                return row['decoded']

            for op in GLOBALS:
                await getter(op)
            for channel in patch.CHANNELS:
                index = struct.pack('<I', channel)
                await getter((5412, 11), index)
                used = await getter((5412, 12), index)
                await getter((5412, 19), index)
                if used:
                    await getter((5412, 7), index)
                    await getter((5612, 0), index)
                else:
                    record.setdefault('unused_channels', []).append(channel)
                    record.setdefault('skipped_unused_channel_details', []).append(channel)
                    persist()
            # Actual storage counters, no allocation or file operation.
            result, raw = await session.rpc(4956, 0, b'\0')
            trial.require(result == 0 and len(raw) == 28, 'Capacity reply differs')
            values = struct.unpack('<6Ii', raw)
            trial.require(values[-1] == 0, 'Native capacity query failed')
            record['capacity'] = dict(zip(('total', 'used', 'blocks', 'free_blocks', 'allocated_pages', 'deleted_pages', 'retval'), values))
            record['status'] = 'AUTHENTICATED_COLLECTOR_MANAGEMENT_STATUS_READ_ONLY'
        except BaseException as error:
            primary = error
            record['primary_error'] = type(error).__name__ + ': ' + str(error)
            raise
        finally:
            try:
                level = await session.service(4664, 0)
                if level == b'\2':
                    trial.require(record.get('service_authentication_started'), 'Unowned login')
                    await session.service(4664, 15)
                trial.require(await session.service(4664, 0) == b'\0', 'Final logout failed')
                record['final_login_level'] = 0
            except Exception as error:
                record['logout_error'] = type(error).__name__ + ': ' + str(error)
                if primary is None:
                    raise
            finally:
                await trial.old.accepted.startup.close(client, session, record)
                persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    patch.audit_model()
    if not args.execute:
        print('OFFLINE_MANAGEMENT_SCHEMA_ONLY_NO_RADIO_OR_GETTER')
        return 0
    trial.preparation()
    # Require the owned diagnostic's complete startup/fingerprint/retirement
    # proof before creating another link or attempting service authentication.
    trial.make_kernel({}).require_diagnostic('detached')
    run = trial.PRIVATE / ('management-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    with (trial.PRIVATE / 'management-attempt.json').open('x') as out:
        json.dump({'run': str(run), 'scope': 'One fixed authenticated getter capture; refusal requires review, no replay'}, out)
    record = dict(status='PREPARED_READ_ONLY_MANAGEMENT', rpc_counts={}, getters=[],
                  source_sha256=trial.sha(Path(__file__).read_bytes()), operator_pin_requests_sent=0,
                  scope='Exact diagnostic image, service auth, fixed getters for generic channels8/9 and capacity. No settings, acquisition, endpoint, stage/restart or motion.')
    try:
        asyncio.run(execute(run, record))
        code = 0
    except Exception as error:
        record.update(status='MANAGEMENT_READ_STOPPED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
        code = 1
    trial.save(run / 'result.json', record)
    print(record['status'])
    print('RUN_DIRECTORY=' + str(run))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
