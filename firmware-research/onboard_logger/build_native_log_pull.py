"""Rebuild just the logger schedule without changing sealed recovery sources."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import build_native_log_client as client

ROOT = Path(__file__).resolve().parent
ORIGINAL = ROOT / 'native_log_reconnect.c'
TICK = ROOT / 'pull_tick.inc'
ORIGINAL_SHA = 'd79f3e70b476627cd51c3f2610ae113a58311b6cb4203ffc7baef6f7ab60502e'


def build(output, toolchain):
    output = output.resolve()
    if not output.is_relative_to((ROOT.parent / 'private').resolve()):
        raise ValueError('Private build path required')
    raw = ORIGINAL.read_bytes()
    if sha256(raw).hexdigest() != ORIGINAL_SHA:
        raise ValueError('Sealed reconnect client differs')
    source = raw.decode('ascii')
    start = source.index('void rmlt_tick(uint32_t cycle)')
    end = source.index('void rmlt_status_get(', start)
    # Keep the pinned release intact for comparison and exact recovery.
    with TemporaryDirectory(dir=ROOT.parent / 'private') as tmp:
        unit = Path(tmp) / 'native_log_pull.c'
        unit.write_bytes((source[:start] + TICK.read_text('ascii') + '\n' + source[end:]).encode('ascii'))
        for name in client.common.HEADERS:
            (unit.parent / name).write_bytes((ROOT / name).read_bytes())
        original = client.common.SOURCES
        try:
            client.common.SOURCES = (str(unit), *original[1:])
            result = client.build(output, toolchain)
        finally:
            client.common.SOURCES = original
        result['generated_unit_sha256'] = result['source_sha256'].pop(str(unit))
    for path in (ORIGINAL, TICK, Path(__file__)):
        result['source_sha256'][path.name] = sha256(path.read_bytes()).hexdigest()
    result['schedule'] = 'PC-pulled saved files, no source I/O on the maintenance tick'
    (output / 'manifest.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--toolchain', required=True, type=Path)
    args = parser.parse_args()
    result = build(args.output, args.toolchain)
    print(result['bytes'], result['sha256'])
