"""Review or archive one previously verified Wi-Fi collector file on this PC."""
import argparse
import json
from pathlib import Path
import sys

import decode_collector_capture as decoder

REPO = decoder.ROOT.parent
sys.path.insert(0, str(REPO))
from app.server.collector_history import save_log
from app.server.store import Store

TRANSFER = 'SAVED_LOG_VERIFIED_OVER_SERVICE_AUTHENTICATED_WIFI'
ANGLE_FIELDS = (
    ('Orientation.GetOrientation', 'roll'), ('Orientation.GetOrientation', 'pitch'),
    ('Orientation.GetSlope', 'slope'),
)


def bounded_file(directory, name, limit):
    path = (directory / name).resolve(strict=True)
    decoder.require(path.parent == directory, 'The archived file escaped its capture folder.')
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    decoder.require(0 < len(raw) <= limit, 'The archived file exceeds its read bound.')
    return raw


def inspect(directory, expected_serial, metadata):
    directory = directory.resolve(strict=True)
    require = decoder.require
    require(decoder.uint(expected_serial) and expected_serial > 0, 'An expected mower serial is required.')
    transfer_raw = bounded_file(directory, 'wifi-log-result.json', 32768)
    peer_raw = bounded_file(directory, 'mower-report.json', 32768)
    transfer, peer = json.loads(transfer_raw), json.loads(peer_raw)
    require(transfer.get('status') == TRANSFER and transfer.get('expected_mower_identity_matched') is True
            and transfer.get('durable_copy_verified') is True and transfer.get('lan_login_after_logout') == 0
            and peer.get('endpoint_restored') is True and peer.get('final_login_level') == '00',
            'The archived transfer and cleanup must be verified.')

    def query(name):
        rows = [row for row in peer['queries'] if row['name'] == name]
        require(len(rows) == 1 and rows[0]['result'] == 0, 'A successful archived identity read is required.')
        return rows[0]

    serial = query('serial').get('value')
    require(type(serial) is int and serial == expected_serial and query('node_version').get('text') == decoder.VERSION,
            'The saved log belongs to a different mower or unsupported firmware.')
    raw = bounded_file(directory, 'wifi-saved-log.cbor.gzip', 32768)
    expected = transfer['expected']
    digest = decoder.sha(raw)
    require(digest == expected.get('sha256') == transfer.get('wifi_file_sha256')
            and len(raw) == expected.get('bytes') == transfer.get('wifi_file_bytes'),
            'The archived file bytes differ from the verified transfer.')
    decoded = decoder.log_records(raw, metadata)
    nodes = decoded['nodes']
    require(len(nodes) == 1 and (nodes[0]['name'], nodes[0]['type'], nodes[0]['swVersionString'])
            == ('Main', 40, decoder.VERSION), 'The archived file has a different Main node.')
    summary = decoded['summary']
    require(0 < summary['records'] == expected.get('samples'), 'The saved sample count differs from the verified transfer.')
    samples = []
    for row in decoded['recordings']:
        fields = {item['method']: item['fields'] for item in row['responses'] if item['section'] == 's' and 'fields' in item}
        sample = {key: row[key] for key in ('sc_raw', 'st_raw', 'ms_raw')}
        for method, name in ANGLE_FIELDS:
            angle = fields.get(method, {}).get(name, {})
            sample[name + '_deg'] = angle['raw'] / 10 if angle.get('unit') == '0.1 deg' else None
        samples.append(sample)
    require(any(sample['slope_deg'] is not None for sample in samples), 'No typed slope measurements are available.')
    capture = {
        'source': 'verified_wifi_file_copy', 'main_version': decoder.VERSION, 'file_bytes': len(raw),
        'receipt_sha256': decoder.sha(transfer_raw), 'identity_receipt_sha256': decoder.sha(peer_raw),
        'native_sequence_counter_present': summary['native_sequence_counter_present'],
        'counter_or_clock_breaks': summary['counter_or_clock_breaks'],
        'raw_ms_span': summary['raw_ms_span'], 'maximum_raw_ms_step': summary['maximum_raw_ms_step'],
        'samples': samples,
    }
    return digest, capture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', type=Path, required=True)
    parser.add_argument('--serial', type=int, required=True)
    parser.add_argument('--save-to-app', action='store_true')
    args = parser.parse_args()
    directory = args.capture.resolve(strict=True)
    private = (decoder.ROOT / 'private/onboard-logging-20261103').resolve()
    decoder.require(directory.is_relative_to(private), 'Select a verified private collector capture.')
    digest, capture = inspect(directory, args.serial, decoder.model())
    status = 'PREVIEW'
    if args.save_to_app:
        store = Store(REPO / 'app/private/observations.sqlite3')
        status = 'SAVED' if save_log(store, args.serial, digest, capture) else 'ALREADY_SAVED'
    print(json.dumps({'status': status, 'sha256': digest, 'samples': len(capture['samples'])}))


if __name__ == '__main__':
    main()
