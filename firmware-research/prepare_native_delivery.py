"""Offline owned-data adapter image and unsigned fixed5/23 recovery pair.

No signing, commissioning, Bluetooth, radio, installation or control entrypoint.
Saved files and firmware remain unencrypted. The private image contains the
owner-specific authentication key, so generated artifacts must remain private.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from app.server.onboard_host import read_profile
import prepare_collector_read_workers as workers

BASELINE = ROOT / 'private/logging-owner-tls-20261120/packages/diagnostic/target-full.bin'
BASE_SHA = '96456a9008ca0c3cd5671cec80e01f01df8e160c3ea88eb766f1e391f0b52a0c'
FLASH, LOW, HIGH = 0x08000000, 0x081F0800, 0x081FE000
SECTORS = workers.SECTORS


def require(value, message):
    if not value:
        raise ValueError(message)


def artifact(build):
    build = Path(build)
    manifest = json.loads((build / 'manifest.json').read_bytes())
    text = (build / 'delivery.bin').read_bytes()
    require(manifest['status'] == 'UNINSTALLED_NATIVE_FILE_DELIVERY_BUILD' and manifest['encryption_added'] is False
            and manifest['flash'] == LOW and manifest['limit'] == HIGH and manifest['bytes'] == len(text)
            and sha256(text).hexdigest() == manifest['sha256'] and 0 < len(text) <= HIGH - LOW,
            'Exact unencrypted compiled adapter required.')
    for name, digest in manifest['source_sha256'].items():
        require(sha256((ROOT / 'onboard_logger' / name).read_bytes()).hexdigest() == digest, 'Adapter source changed: ' + name)
    require(all(not manifest['sections'].get(name, {}).get('bytes', 0) for name in ('.bss', '.data', '.noinit')),
            'No writable static storage allowed.')
    for name in ('rmld_rpc_get', 'rmld_rpc_ack'):
        require(LOW <= manifest['symbols'][name] < LOW + len(text), 'Adapter entry lies outside its blob.')
    return text, manifest


def candidate(before, profile, build):
    require(len(before) == 0x200000 and sha256(before).hexdigest() == BASE_SHA, 'Exact current96456a image required.')
    require(profile.transport == 'native-file' and type(profile.serial) is int and 0 < profile.serial < 2**32
            and len(profile.device) == 16 and any(profile.device) and len(profile.secret) == 32 and any(profile.secret),
            'Unique owner native-file receiver profile required.')
    text, manifest = artifact(build)
    check = workers.isolated_builder().check_footer
    check(before)
    record = struct.pack('<III16s32s', 0x31444D52, 1, profile.serial, profile.device, profile.secret)
    record += struct.pack('<I', zlib.crc32(record))
    image = bytearray(before)
    allowed = set()
    for address, raw in ((0x081F0400, record), (LOW, text)):
        offset = address - FLASH
        require(before[offset:offset + len(raw)] == b'\xff' * len(raw), 'Adapter would overwrite occupied flash.')
        image[offset:offset + len(raw)] = raw
        allowed.update(range(offset, offset + len(raw)))
    for offset, command, old, name in ((0x24EB4, 4, 0x0817268B, 'rmld_rpc_get'),
                                       (0x24EC0, 5, 0x08172719, 'rmld_rpc_ack')):
        require(before[offset - 4:offset] == struct.pack('<HH', 4826, command)
                and struct.unpack_from('<I', before, offset)[0] == old, 'Pinned SDK dispatch entry differs.')
        struct.pack_into('<I', image, offset, manifest['symbols'][name] | 1)
        allowed.update(range(offset, offset + 4))
    old_length = struct.unpack_from('<I', before, 0x1FFF04)[0]
    body_end = (LOW - FLASH + len(text) + 3) & ~3
    length = max(old_length, body_end - 0x20000)
    require(length <= 0x1DFF00, 'Adapter overlaps the native footer.')
    struct.pack_into('<I', image, 0x1FFF04, length)
    struct.pack_into('<I', image, 0x1FFF08, sum(image[0x20000:0x20000 + length]) & 0xFFFFFFFF)
    struct.pack_into('<I', image, 0x1FFF0C, sum(image[0x1FFF00:0x1FFF0C]))
    allowed.update(range(0x1FFF04, 0x1FFF10))
    check(image)
    require(all(n in allowed for n, (a, b) in enumerate(zip(before, image)) if a != b), 'Adapter delta escaped its fixed scope.')
    require(before[0x1F0000:0x1F0008] == image[0x1F0000:0x1F0008], 'Occupied annex prefix changed.')
    return bytes(image)


def payload(before, target, mode):
    require(mode in ('diagnostic', 'restore'), 'Fixed install/restore pair required.')
    builder = workers.isolated_builder()
    builder.BASE_SHA, builder.BASELINE = BASE_SHA, BASELINE
    builder.diagnostic = lambda data: target if data == before else None
    destination = target if mode == 'diagnostic' else before
    raw, metadata = builder.build(before, destination)
    require(raw[0x1000:] == b''.join(destination[offset:offset + 0x20000] for _, offset in SECTORS),
            'Worker payload differs from its complete afterimage.')
    metadata.update(status='UNSIGNED_NATIVE_DELIVERY_WORKER_UNQUALIFIED', encryption_added=False,
                    expected_before_sha256=sha256(before if mode == 'diagnostic' else target).hexdigest(),
                    payload_filename='cxu-' + sha256(b'native-delivery-v1/' + mode.encode() + raw).hexdigest()[:16] + '.bin',
                    adapter=builder.collector_adapter)
    return raw, metadata


def prepare(output, build, profile):
    output = Path(output).resolve()
    require(output.is_relative_to((ROOT / 'private').resolve()), 'Keep owner-key-bearing artifacts private.')
    before = BASELINE.read_bytes()
    target = candidate(before, profile, build)
    output.mkdir(parents=True, exist_ok=False)
    manifest = dict(status='UNSIGNED_NATIVE_DELIVERY_PAIR_REQUIRES_QUALIFICATION', hardware_contacted=False,
                    signed=False, commissioned=False, encryption_added=False, sectors=[5, 23], packages={},
                    baseline_sha256=BASE_SHA, target_sha256=sha256(target).hexdigest(),
                    adapter_manifest_sha256=sha256((Path(build) / 'manifest.json').read_bytes()).hexdigest())
    for mode in ('diagnostic', 'restore'):
        raw, metadata = payload(before, target, mode)
        directory = output / mode
        directory.mkdir()
        (directory / metadata['payload_filename']).write_bytes(raw)
        (directory / 'expected-before.bin').write_bytes(before if mode == 'diagnostic' else target)
        (directory / 'target-full.bin').write_bytes(target if mode == 'diagnostic' else before)
        for sector, offset in SECTORS:
            (directory / f'target-sector-{sector:02d}.bin').write_bytes(
                (target if mode == 'diagnostic' else before)[offset:offset + 0x20000])
        (directory / 'manifest.json').write_text(json.dumps(metadata, indent=2) + '\n')
        manifest['packages'][mode] = metadata
    manifest['source_sha256'] = {str(path.relative_to(ROOT.parent)).replace('\\', '/'): sha256(path.read_bytes()).hexdigest()
                               for path in (Path(__file__), ROOT / 'prepare_collector_read_workers.py',
                                            ROOT / 'prepare_ram_flash_worker.py', ROOT.parent / 'app/server/collector_listener.py')}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--profile', type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args.output, args.build, read_profile(args.profile))
    print(json.dumps({name: result[name] for name in
                      ('status', 'hardware_contacted', 'signed', 'commissioned', 'encryption_added', 'target_sha256')}))
