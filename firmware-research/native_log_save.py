"""Save the existing Debug log buffer once using public Main112.3 RPC5014/6.

No authentication, reset, settings, firmware or motion. Preserve the failed
ordinary-control record; download newly nonempty closed logs in a separate run.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
import struct
import threading

import service_login_diagnostic as login
import early_restart_logging as observer
from ble_status import frame, valid_frame

read, trace, require = login.read, login.trace, login.require
PRIVATE = read.ROOT/'private/native-log-save-20261118'
PLAN, CLAIM = PRIVATE/'plan.json', PRIVATE/'save-attempt.json'
PARENT = read.ROOT/'private/ordinary-restart-control-20261118-v2/restart-20261118T145651082488Z'
SOURCES = tuple(sorted(set(login.SOURCES+observer.SOURCES+('native_log_save.py','test_native_log_save.py'))))


class SaveSession(login.LoginSession):
    def __init__(self, client, record, persist=lambda: None):
        super().__init__(client, record, persist)
        self.save_armed = self.save_sent = False

    def prepare_request(self, packet):
        if valid_frame(packet) and packet[8] == 1 and len(packet) >= 20:
            op, args = struct.unpack_from('<HH', packet, 12), packet[18:-2]
            if op[0] == 4664:
                require(op[1] in (0, 1, 2, 8, 12, 22), 'Only public authentication observations')
            if op[0] == 5014:
                require((op[1] == 0 and not args) or (op[1] in range(1, 7) and args == b'\0'),
                        'Fixed public Debug log index0 only')
                if op[1] == 6:
                    require(self.save_armed and not self.save_sent, 'One separately claimed log save only')
                    self.save_sent = True
                    self.record['save_transmission_prepared'] = True
                    self.persist()
                self.allowed.add((op, args))
        return super().prepare_request(packet)

    async def log_operation(self, minor):
        require(minor in range(7), 'Fixed log operation only')
        args = b'' if minor == 0 else b'\0'
        request = frame(self.channel, b'\0\xaf'+struct.pack('<HHH', 5014, minor, len(args))+args)
        reply = await self.exchange(request, lambda p: len(p) >= 21
                                    and p[10:16] == b'\1\xaf'+struct.pack('<HH', 5014, minor))
        require(reply[16] == 0 and len(reply) == int.from_bytes(reply[17:19], 'little')+21,
                'Native file-log response differs')
        body = reply[19:-2]
        if minor in (0, 3, 4, 6):
            require(len(body) == 1, 'One-byte log count/level/save result required')
            if minor == 6: require(body in (b'\0', b'\1'), 'Boolean native save result required')
            return body[0]
        require(1 <= len(body) <= 196 and body[-1] == 0 and b'\0' not in body[:-1],
                'Bounded terminated log name required')
        return body[:-1].decode('ascii')


def audit():
    image = read.audit()
    methods = json.loads(read.archive.MODEL.read_text())['body']['methods']
    names = ('GetNumLogs','GetLogName','GetLogExt','GetNumFiles','GetLogLevel','GetLastLogFile','SaveLog')
    for minor, name in enumerate(names):
        row = next(m for m in methods if m['family'] == 'LogMultiFile' and m['command'] == name)
        wire = {p['key']: int(p['value']) for p in row['protocol']}
        require((wire['msgType'], wire['subCmd']) == (5014, minor)
                and 'IAUTHENTICAITON_LEVEL_NONE' in row['loginLevels']
                and row['inParams'] == ([] if minor == 0 else [{'name':'index','type':'tLogSinkMultiFile_LogIndex'}]),
                'Exact public log API required')
    require(struct.unpack_from('<HHIHH', image, 0x281C8) == (5014, 6, 0x0819343F, 1, 0)
            and image[0x561EC:0x561F0] == bytes.fromhex('01207047'), 'Exact native index0 save API required')
    # Wrapper0x0819343E passes one uint8 index to0x080561F0. That function
    # accepts only0, locks the existing buffer and calls0x0805668C: queue the
    # normal buffer save, no reset/flash installer/settings operation.
    return image


def preparation():
    image = audit(); plan = json.loads(PLAN.read_text())
    require(set(plan['sources']) == set(SOURCES), 'Complete log-save source seal required')
    for name, digest in plan['sources'].items():
        require(sha256((read.ROOT/name).read_bytes()).hexdigest() == digest, 'Log-save source changed: '+name)
    for name, digest in plan['proofs'].items():
        require(sha256((read.ROOT.parent/name).read_bytes()).hexdigest() == digest, 'Log-save proof changed: '+name)
    require(not CLAIM.exists(), 'Log save already attempted; never replay')
    return image


def changed_closed(before, after):
    prior = {row['path']: row for row in before}
    # A high numbered0-byte placeholder is not a completed-log watermark.
    return sorted((row for row in after if row['type'] == 0 and observer.LOG.fullmatch(row['path'])
                   and row['size'] > 0 and (row['path'] not in prior or prior[row['path']]['size'] != row['size'])),
                  key=lambda row: int(observer.LOG.fullmatch(row['path'])[1]))


def observe_attempts(raw, *, current=None):
    """Use live counters, not a historical diagnostic's remaining budget.

    This public save operation performs no authentication. Counter equality
    matters across this operation; a prior day's value is reference only.
    """
    require(len(raw) == 16, 'Four live authentication counters required')
    values = list(struct.unpack('<4I', raw))
    require(all(0 <= value <= 5 for value in values), 'Malformed remaining-attempt count')
    if current is not None:
        require(values == current, 'Authentication counters changed during log save')
    return values


async def execute(run, record, image):
    persist = lambda: trace.save(run/'result.json', record)
    async with read.BleakClient(read.BLEDevice(read.address(), 'AM440 iQ', None), timeout=12, pair=False,
                               winrt={'use_cached_services':False,'address_type':'public'}) as client:
        prelude = observer.LogFiles(client)
        session = SaveSession(client, record, persist); receiver = [prelude]
        await client.start_notify(read.READ, lambda sender, data: receiver[0].receive(sender, data))
        files = None
        try:
            await asyncio.sleep(10)
            await prelude.read_status('Main', 40, queries=observer.IDENTITY); observer.early.identity(prelude)
            await read.keep_awake(prelude)
            await prelude.list_files()
            before_files = [dict(row) for row in prelude.report['files']]
            trace.save(run/'files-before.json', before_files)
            await prelude.close_link()
            require('close_link_response' in prelude.report and not prelude.buffer,
                    'Fresh file-list link close or parser handoff unverified')
            receiver[0] = session
            await session.read_status('Main', 40, queries=observer.IDENTITY); observer.early.identity(session)
            await read.keep_awake(session)
            record['before'] = await read.status_snapshot(session)
            record['pin_before'] = trace.admit_challenge(record['before'])
            await observer.fingerprints(session, record['blocks'], image, persist)
            record['attempts_before'] = observe_attempts(await session.service(4664, 22))
            parent = json.loads((PARENT/'result.json').read_text())
            record['historical_attempts_reference'] = parent['attempts_before']
            record['getters'] = {str(minor): await session.log_operation(minor) for minor in range(6)}
            require([record['getters'][str(i)] for i in range(5)] == [1, 'LogMultiFile/debug_', '.log.gzip', 100, 0],
                    'Existing Debug logger configuration differs')
            require(observer.LOG.fullmatch(record['getters']['5']), 'Known current Debug log path required')
            record['immediate_before_save'] = await read.status_snapshot(session)
            require(trace.admit_challenge(record['immediate_before_save']) == record['pin_before'], 'PIN/state changed')
            trace.durable_claim(CLAIM, dict(run=str(run), plan_sha256=sha256(PLAN.read_bytes()).hexdigest(),
                scope='One public index0 SaveLog only, normal buffered diagnostic log persistence; no replay'))
            session.save_armed = True
            record['save_queued'] = await session.log_operation(6)
            persist()
            require(record['save_queued'] == 1, 'Log empty/busy; no retry')
            await asyncio.sleep(5)
            record['last_log_after'] = await session.log_operation(5)
            record['after'] = await read.status_snapshot(session)
            require(trace.admit_challenge(record['after']) == record['pin_before'], 'PIN/state changed after log save')
            record['attempts_after'] = observe_attempts(await session.service(4664, 22),
                                                       current=record['attempts_before'])
            await session.close_link()
            require('close_link_response' in session.report, 'Public save link close unverified')
            require(not session.buffer, 'Partial frame before read-only file link')
            files = observer.LogFiles(client); receiver[0] = files
            await files.read_status('Main', 40, queries=observer.IDENTITY); observer.early.identity(files)
            await files.list_files(); trace.save(run/'files-after.json', files.report['files'])
            selected = changed_closed(before_files, files.report['files'])
            require(0 < len(selected) <= 20, 'No bounded newly nonempty closed logs; no save replay')
            require(sum(row['size'] for row in selected) <= 512*1024, 'Saved log byte bound exceeded')
            record['downloaded_logs'] = []
            for row in selected:
                await read.keep_awake(files)
                output = run/row['path'].replace('/', '__')
                await files.read_file(row['path'], row['size'], output)
                raw = output.read_bytes(); gzip.decompress(raw)
                record['downloaded_logs'].append(dict(name=row['path'], bytes=len(raw), sha256=sha256(raw).hexdigest()))
                persist()
            record['startup_classification'] = dict(kind='UNRUN_SAVE_ONLY_CAPTURE',
                reason='This save control performs no restart or fresh stable-minute observation')
            record['status'] = 'NATIVE_DEBUG_LOG_SAVE_AND_CLOSED_BYTES_VERIFIED'
        finally:
            active = receiver[0]
            if 'close_link_response' not in active.report:
                await active.close_link()
            record['logical_close_verified'] = 'close_link_response' in active.report
            await client.stop_notify(read.READ)
            persist()
    require(record['logical_close_verified'], 'Final public file link close unverified')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if not args.execute: audit(); print('OFFLINE_NATIVE_LOG_SAVE_NO_HARDWARE'); return 0
    image = preparation()
    with read.NativeOperationGate(threading.Lock(), read.ReadOnlyJobs(read.APP_PRIVATE/'observations.sqlite3'), read.APP_PRIVATE/'native-activity.lock'):
        run = PRIVATE/('save-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); run.mkdir()
        record = dict(status='NATIVE_LOG_SAVE_PENDING', blocks=[], firmware_actions=0, restart_commands=0,
                      settings_writes=0, motion_requests=0, signature_requests=0, pin_requests=0)
        try: asyncio.run(asyncio.wait_for(execute(run, record, image), timeout=160)); code = 0
        except Exception as error: record.update(status='NATIVE_LOG_SAVE_STOPPED_NO_RETRY',error_type=type(error).__name__); code = 1
        trace.save(run/'result.json', record)
        print(json.dumps(dict(status=record['status'],run=str(run)))); return code


if __name__ == '__main__': raise SystemExit(main())
