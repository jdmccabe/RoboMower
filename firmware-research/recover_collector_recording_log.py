"""Read the completed single-chain log after the exact baseline restore."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import re

import collector_recording_trial as trial


capture = trial.capture
require, sha = trial.require, trial.sha
NAME = re.compile(re.escape(capture.LOG_DIRECTORY + trial.patch.profile.BASE_PATH.decode('ascii'))
                  + r'_[0-9]{1,10}\.cbor\.gzip\Z')
CAPTURE_SHA = 'caccd4ab71669e37d2cb580be0a2a795d29bbb6d808f7cc216eeec951e84a318'


def reviewed():
    trial.preparation()
    claim = json.loads((trial.PRIVATE / 'capture-attempt.json').read_text())
    run = Path(claim['run']).resolve(strict=True)
    require(run.is_relative_to(trial.PRIVATE.resolve()), 'Owned capture witness required')
    raw = (run / 'result.json').read_bytes()
    result = json.loads(raw)
    require(sha(raw) == CAPTURE_SHA and result['status'] == 'RECORDING_STOPPED_NO_REPLAY'
            and result['error'] == 'RuntimeError: Unexpected collector output path'
            and result['start_reply'] == dict(result=0, bytes=0)
            and result['collector_idle_after_start'] and not result.get('stop_transmission_begun')
            and result['marker_removed'] and result['final_login_level'] == 0, 'Completed owned capture required')
    require(result['samples_of_native_state'][-1]['error'] == 0 and result['samples_of_native_state'][-1]['state'] == 0,
            'Collector must have reached Idle with no error')
    runner = trial.adapter()
    trial.settings_trial(runner).verify_phase('rollback', trial.patch.recovery.prior_records())
    restore_run = Path(json.loads(runner.claim('restore').read_text())['run'])
    restore_raw = (restore_run / 'result.json').read_bytes()
    restore = json.loads(restore_raw)
    target = runner.make_kernel(restore).owned(restore_run, restore)
    require(target['after_sha'] == trial.BASE and restore['full_image_verified_by_block_fingerprints']
            and restore['stage_retirement_acknowledged'] and restore['final_login_level'] == '00',
            'Exact baseline restore required before readback')
    entries = json.loads((restore_run / 'files-after.json').read_text())
    candidates = [row for row in entries if row['path'].startswith(capture.LOG_DIRECTORY)]
    require(len(candidates) == 1 and NAME.fullmatch(candidates[0]['path']) and candidates[0]['type'] == 0
            and 0 < candidates[0]['size'] <= capture.LOG_LIMIT, 'One exact single-chain log required')
    return candidates[0], restore['live_queries'][1]['value'], sha(restore_raw)


def inspect(raw):
    log = capture.decoder.log_records(raw, capture.decoder.model())
    nodes = log['nodes']
    require(len(nodes) == 1 and (nodes[0]['name'], nodes[0]['type'], nodes[0]['swVersionString'])
            == ('Main', 40, capture.decoder.VERSION), 'Owned log node differs')
    widths = {op: width for _, op, _, width in trial.patch.profile.READS}
    rows = log['recordings']
    complete = []
    stationary = []
    for row in rows:
        responses = row['responses']
        observed = {tuple(item['operation']): len(item['raw_hex']) // 2 for item in responses
                    if item['section'] == 's' and item['node_index'] == nodes[0]['ni'] and 'fields' in item}
        if len(responses) == len(widths) and observed == widths:
            complete.append(row['record_index'])
        states = [item for item in responses if item.get('method') == 'MowerApp.GetState' and 'fields' in item]
        if len(states) == 1 and next(iter(states[0]['fields'].values()))['raw'] == 2:
            stationary.append(row['record_index'])
    summary = log['summary']
    return dict(rows=len(rows), complete_samples=len(complete), complete_rows=complete,
                stopped_samples=len(stationary), native_response_counts=summary['main_command_counts'],
                raw_ms_span=summary['raw_ms_span'], maximum_raw_ms_step=summary['maximum_raw_ms_step'],
                counter_or_clock_breaks=summary['counter_or_clock_breaks'])


async def copy(run, entry, serial, record):
    reader = trial.isolated('read_collector_files.py', 'owned_single_chain_log_reader')
    reader.LOG_DIRECTORY = capture.LOG_DIRECTORY

    class ReadOnlySession(reader.CollectorFiles):
        async def file(self, minor, payload):
            require(minor in (11, 12, 13), 'Only owned log listing operations')
            result, data = await self.filesystem(minor, payload)
            if minor == 11 and result == 0:
                self.listing_handle = data
            if minor == 12:
                self.listing_handle = None
            return result, data

    startup = trial.stock.access.startup
    device = reader.BLEDevice(startup.ADDRESS, 'AM440 iQ', None)
    async with reader.BleakClient(device, timeout=12, pair=False,
                                  winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = ReadOnlySession(client)
        session.allowed_paths = set()
        try:
            await client.start_notify(reader.READ, session.receive)
            await asyncio.sleep(5)
            await session.read_status('Main', 40, queries=(('node_version', 96, 0), ('serial', 4698, 10)))
            version, identity = session.report['queries']
            require(version['result'] == identity['result'] == 0 and version['text'] == reader.VERSION
                    and identity['value'] == serial, 'Exact restored mower identity required')
            session.identity_verified = True
            path, size = entry['path'], entry['size']
            expected = {path: tuple(entry[key] for key in ('size', 'crc32', 'type', 'created', 'modified'))}
            require(await capture.listing(session, capture.LOG_DIRECTORY) == expected, 'Owned file listing changed')
            session.allowed_paths.add(path)
            artifact = run / 'channel8.cbor.gzip'
            file = await session.read_complete(path, artifact, size)
            require(file['bytes'] == size and await capture.listing(session, capture.LOG_DIRECTORY) == expected,
                    'Owned log changed during copy')
            raw = artifact.read_bytes()
            record['log'] = dict(bytes=size, sha256=sha(raw), **inspect(raw))
            try:
                capture.verify_log(raw)
                record['status'] = 'TWELVE_SAMPLES_VERIFIED_BY_READ_ONLY_FOLLOWUP'
            except RuntimeError as error:
                record.update(status='OWNED_CLOSED_LOG_COPIED_SAMPLE_GATE_FAILED', sample_gate=str(error))
        finally:
            await startup.close(client, session, record)
    require(not record.get('connection_cleanup'), 'Read-only link cleanup differs')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    if not args.execute:
        print('OFFLINE_SINGLE_CHAIN_LOG_READ_ONLY_READER')
        return 0
    entry, serial, restore = reviewed()
    run = trial.PRIVATE / ('log-read-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    with (trial.PRIVATE / 'log-read-attempt.json').open('x') as out:
        json.dump(dict(run=str(run), scope='One exact read-only copy of the owned closed log'), out)
    record = dict(status='SINGLE_CHAIN_LOG_READ_PENDING', capture_sha256=CAPTURE_SHA, restore_sha256=restore,
                  file=entry, acquisition_commands=0, operator_pin_requests_sent=0)
    try:
        asyncio.run(asyncio.wait_for(copy(run, entry, serial, record), timeout=70))
        code = 0
    except Exception as error:
        record.update(status='READ_ONLY_LOG_COPY_STOPPED', error=type(error).__name__ + ': ' + str(error))
        code = 1
    trial.save(run / 'result.json', record)
    print(json.dumps({key: record.get(key) for key in ('status', 'log', 'sample_gate', 'error')}))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
