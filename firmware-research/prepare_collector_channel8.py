"""Build the fixed, finite channel 8 probe files for offline qualification."""
import argparse
import json
from pathlib import Path
import struct

import cbor2
import decode_collector_capture as decoder


PRIVATE = decoder.ROOT / 'private/onboard-logging-20261103'
OUTPUT = PRIVATE / 'channel8-settings-20261105/profile-v1'
SLOT = 8
GROUP = 0x292
OFFSET = 0x2A8
RECORD_BYTES = 84
BASE_PATH = b'Configs/RoboMowerProbe'
COMMAND_PATH = BASE_PATH.decode('ascii') + '.jbor'
TIMING = (5000, 12, 1)
FLAGS = (1, 0, 0)  # Enabled, manual start, preserve existing logs.
SOURCES = (
    ('collector-read-20261104T152155960837Z/mower-position.jbor',
     '6439094e428984206923e7eb8fc0b8734dcc461e17bf2787d5321d64305147a3'),
    ('collector-read-20261104T152319284674Z/mower-state.jbor',
     'f7084af6339ad2128e830960e7233260599853eaead76aea683df2d01c69b11d'),
)
READS = (
    (0, (5242, 0), 'LocalPosition.GetCoordinate2D', 12),
    (0, (5242, 1), 'LocalPosition.GetCoordinateZ', 8),
    (0, (5242, 2), 'LocalPosition.GetHeading', 4),
    (0, (5844, 1), 'SafetySupervisor.IsPositionTrusted', 1),
    (0, (4958, 5), 'Orientation.GetOrientation', 6),
    (0, (4958, 2), 'Orientation.GetSlope', 2),
    (1, (4586, 2), 'MowerApp.GetState', 1),
    (1, (4586, 3), 'MowerApp.GetActivity', 1),
)


def channel_record():
    return struct.pack('<B3x3I3B64sx', 1, *TIMING, *FLAGS, BASE_PATH)


def build_config():
    model = decoder.model()
    methods = decoder.method_index(model)
    types = {item['name']: item for item in model['types']}
    documents, main_nodes = [], []
    for name, digest in SOURCES:
        raw = (PRIVATE / name).read_bytes()
        decoder.require(decoder.sha(raw) == digest, 'Pinned collector source differs')
        document = decoder.cbor_document(raw, 24 * 1024)
        main = [node for node in document['nodes'] if node['name'] == 'Main' and node['type'] == 40
                and node['tifDefinitionFile'] == decoder.VERSION]
        decoder.require(len(main) == 1, 'One exact Main node required in each source')
        documents.append(document)
        main_nodes.append(main[0])
    commands = []
    for source, operation, expected_name, width in READS:
        method, = methods[operation]
        decoder.require(method['family'] + '.' + method['command'] == expected_name and not method['inParams'],
                        'Only the fixed zero-argument sensor getters are allowed')
        decoder.require(sum(decoder.scalar(param['type'], types)[1][1] for param in method['outParams']) == width,
                        'Observed response template and exact model width differ')
        matches = [row for row in main_nodes[source]['commands']
                   if (row['msgType'], row['subCmd']) == tuple(map(str, operation)) and row['payload'] == '']
        decoder.require(len(matches) == 1 and bytes.fromhex(matches[0]['expectedRsp']) == bytes(width),
                        'Exact observed zero-argument command and response template required')
        commands.append(matches[0])
    # Preserve the observed ordering of the native envelope and node fields.
    document = dict(documents[0], nodes=[dict(main_nodes[0], commands=commands)])
    encoded = cbor2.dumps(document)
    allowed = {(*operation, b'') for _, operation, _, _ in READS}
    audit = decoder.command_config(encoded, model, allowed)['commands']
    decoder.require(len(audit) == len(READS) and all(row['in_audited_sensor_allowlist']
                    and row['known_side_effect'] is None for row in audit), 'Final config audit failed')
    return encoded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true', help='Save the exact offline profile and settings record')
    args = parser.parse_args()
    command_file = build_config()
    settings = channel_record()
    report = dict(status='CHANNEL8_OFFLINE_PROFILE_ONLY', version=decoder.VERSION, metadata_sha256=decoder.MODEL_SHA,
                  config_path=COMMAND_PATH, config_sha256=decoder.sha(command_file), config_bytes=len(command_file),
                  settings_group=GROUP, settings_offset=OFFSET, settings_bytes=len(settings),
                  settings_sha256=decoder.sha(settings), channel=SLOT, repeat_interval_ms=TIMING[0],
                  requested_cycles=TIMING[1], maximum_log_files=TIMING[2], auto_start=False,
                  remove_oldest=False, commands=[name for _, _, name, _ in READS],
                  sources=dict(SOURCES), builder_sha256=decoder.sha(Path(__file__).read_bytes()),
                  qualification='Offline assembly. Physical persistence, command-file parsing and acquisition are unrun.')
    if args.prepare:
        OUTPUT.mkdir(parents=True)
        (OUTPUT / Path(COMMAND_PATH).name).write_bytes(command_file)
        (OUTPUT / 'channel8.record.bin').write_bytes(settings)
        (OUTPUT / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
