"""Build the fixed scheduled radio probe and matching Main restore offline."""
import argparse
import importlib.util
import json
from pathlib import Path
import struct

import prepare_radio_ownership as ownership


original, workers, decoder = ownership.original, ownership.workers, ownership.decoder
ROOT = original.ROOT
PREVIOUS = ownership.PRIVATE.with_name('radio-probe-20261109')
PRIVATE = PREVIOUS.with_name('radio-probe-deadline-20261109')
OUTPUT, ARM_BUILD = PRIVATE / 'packages', PRIVATE / 'arm'
START, RESULT = (6154, 5), ownership.OPERATION
INDEX = 0x524D5504
ARGUMENT = struct.pack('<I', INDEX)
ARM_ADDRESS = 0x081EF620
START_TABLE, START_LEGACY = 0x08027D0C, 0x081A7745
REPORT = struct.Struct('<23I')
SCHEMA, PREFIX_LIMIT = 3, 128
MAGIC = 0x31525052


def audit_model():
    ownership.audit_model()
    model = json.loads(original.MODEL.read_bytes())['body']
    row, = decoder.method_index(model)[START]
    decoder.require(row['family'] + '.' + row['command'] == 'WifiBle.FwUpgrade'
                    and not row['inParams'] and not row['outParams']
                    and set(row['loginLevels']) == {'IAUTHENTICATION_LEVEL_SERVICE', 'IAUTHENTICATION_LEVEL_ADVANCED'},
                    'Native Wi-Fi upgrade command differs')


def qualified_arm(directory):
    manifest = json.loads((directory / 'manifest.json').read_bytes())
    check = json.loads((directory / 'wifi-probe-check.json').read_bytes())
    raw = (directory / 'radio-probe.bin').read_bytes()
    symbols_raw = (directory / 'symbols.json').read_bytes()
    symbols = json.loads(symbols_raw)
    decoder.require(manifest['address'] == ARM_ADDRESS and manifest['bytes'] == len(raw)
                    and 0 < len(raw) <= 0x1800 and manifest['sha256'] == decoder.sha(raw)
                    and check['status'] == 'SCHEDULED_ARM_RADIO_PROBE_VERIFIED_OFFLINE'
                    and check['main_sha256'] == original.BASE_SHA
                    and check['arm_sha256'] == manifest['sha256']
                    and check['symbols_sha256'] == decoder.sha(symbols_raw)
                    and check['uart_fixture_sha256'] == decoder.sha((ROOT / 'onboard_logger/check_wifi_uart.py').read_bytes())
                    and 'SYNC deadline retains prefix and completed TX' in check['cases']
                    and check['checker_sha256'] == decoder.sha((ROOT / 'onboard_logger/check_wifi_probe.py').read_bytes()),
                    'ARM source or qualification differs')
    for name, digest in manifest['source_sha256'].items():
        decoder.require(decoder.sha((ROOT / 'onboard_logger' / name).read_bytes()) == digest, 'ARM source changed')
    entries = tuple(symbols[name] for name in ('rml_probe_arm', 'rml_probe_read'))
    decoder.require(len(set(entries)) == 2
                    and all(ARM_ADDRESS <= address < ARM_ADDRESS + len(raw) and address % 2 == 0 for address in entries),
                    'ARM diagnostic dispatch escaped its code')
    return raw, entries


def build(baseline):
    spec = importlib.util.spec_from_file_location('_scheduled_radio_probe_policy', original.__file__)
    policy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(policy)
    policy.audit_model = audit_model
    policy.CODE = workers.replace_once(ownership.POLICY, f'={ownership.INDEX}', f'={INDEX}')
    image = bytearray(policy.build(baseline))
    raw, entries = qualified_arm(ARM_BUILD)
    for table, operation, legacy, width, entry in (
        (START_TABLE, START, START_LEGACY, 65535, entries[0]),
        (ownership.DISPATCH, RESULT, ownership.LEGACY | 1, 4, entries[1]),
    ):
        offset = table - original.FLASH
        decoder.require(image[offset:offset + 12] == struct.pack('<HHII', *operation, legacy, width),
                        'Exact native probe dispatch differs')
        struct.pack_into('<I', image, offset + 4, entry | 1)
    start = ARM_ADDRESS - original.FLASH
    end = start + len(raw)
    decoder.require(end < 0x1fff00 and image[start:end] == b'\xff' * len(raw), 'Probe code slot occupied')
    image[start:end] = raw
    struct.pack_into('<II', image, 0x1fff04, end - 0x20000, sum(image[0x20000:end]) & 0xffffffff)
    struct.pack_into('<I', image, 0x1fff0c, sum(image[0x1fff00:0x1fff0c]))
    original.check_footer(image)
    return bytes(image)


def prepare(directory):
    directory = directory.resolve(strict=True)
    decoder.require(directory.is_relative_to(PRIVATE.parent.resolve()), 'Existing private ARM build required')
    qualified_arm(directory)
    ARM_BUILD.mkdir(parents=True)
    for name in ('manifest.json', 'symbols.json', 'radio-probe.bin', 'wifi-probe-check.json'):
        (ARM_BUILD / name).write_bytes((directory / name).read_bytes())
    # Keep the previous signed diagnostic and its proof reproducible.
    spec = importlib.util.spec_from_file_location('_scheduled_radio_probe_packages', ownership.snapshot.__file__)
    reuse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reuse)
    reuse.OUTPUT, reuse.build = OUTPUT, build
    package = reuse.package

    def named(mode):
        payload, metadata, before, target = package(mode)
        metadata.update(status='UNSIGNED_FIXED_RADIO_PROBE_WORKER',
                        payload_filename='cxu-' + decoder.sha(b'closed-radio-probe-v3/' + mode.encode() + payload)[:16] + '.bin')
        return payload, metadata, before, target

    reuse.package = named
    return reuse.prepare()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path)
    args = parser.parse_args()
    if args.build:
        manifest = prepare(args.build)
        print(json.dumps({mode: {key: row[key] for key in ('payload_filename', 'sha256', 'target_sha256')}
                          for mode, row in manifest['packages'].items()}))
    else:
        audit_model()
        print('RADIO_PROBE_METADATA_CHECKED_OFFLINE')
