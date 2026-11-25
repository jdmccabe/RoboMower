"""Build the same finite profile with the native file-type field first."""
import argparse
import json
from pathlib import Path

import cbor2
import prepare_collector_channel8 as profile


OUTPUT = profile.OUTPUT.with_name('profile-v2')


def build_config():
    decoder = profile.decoder
    original = profile.build_config()
    document = decoder.cbor_document(original, 24 * 1024)
    decoder.require(document['fileType'] == 'GenericDataCollector', 'Unexpected file type')
    reordered = cbor2.dumps({'fileType': document['fileType'], **document})
    decoder.require(decoder.cbor_document(reordered, 24 * 1024) == document,
                    'File-type ordering must preserve the exact decoded profile')
    return reordered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true', help='Retain the offline profile and settings bytes')
    args = parser.parse_args()
    config, record = build_config(), profile.channel_record()
    report = dict(status='CHANNEL8_FILE_TYPE_FIRST_OFFLINE_PROFILE', config_bytes=len(config),
                  config_path=profile.COMMAND_PATH, config_sha256=profile.decoder.sha(config),
                  original_config_sha256=profile.decoder.sha(profile.build_config()),
                  settings_sha256=profile.decoder.sha(record), settings_bytes=len(record),
                  builder_sha256=profile.decoder.sha(Path(__file__).read_bytes()))
    if args.prepare:
        OUTPUT.mkdir()
        (OUTPUT / Path(profile.COMMAND_PATH).name).write_bytes(config)
        (OUTPUT / 'channel8.record.bin').write_bytes(record)
        (OUTPUT / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
