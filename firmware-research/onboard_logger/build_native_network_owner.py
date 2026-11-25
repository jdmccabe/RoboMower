"""Build only the fixed owner helper; never signs, installs or contacts hardware."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from build_checks import ROOT, run

ADDRESS, LIMIT = 0x081EA800, 0x081EC000
SOURCE = 'native_network_owner.c'


def build(output):
    output = output.resolve()
    if not output.is_relative_to((ROOT.parent / 'private').resolve()):
        raise ValueError('Keep unpublished native artifacts in private storage')
    output.mkdir(parents=True, exist_ok=False)
    target = ['-mcpu=cortex-m4', '-mthumb', '-mfloat-abi=soft']
    common = ['-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-Wshadow',
        '-Os', '-ffreestanding', '-fno-builtin', '-fno-unwind-tables',
        '-fno-asynchronous-unwind-tables', '-fstack-usage']
    obj, elf, raw = (output / name for name in ('owner.o', 'owner.elf', 'owner.bin'))
    run(['arm-none-eabi-gcc', *target, *common, '-c', SOURCE, '-o', str(obj)])
    run(['arm-none-eabi-gcc', *target, '-nostdlib',
        f'-Wl,-Ttext={ADDRESS:#x},-e,mlog_network_tick,--no-undefined', '-o', str(elf), str(obj)])
    sections = {}
    for line in run(['arm-none-eabi-size', '-A', str(elf)]).splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[0].startswith('.'):
            sections[fields[0]] = dict(bytes=int(fields[1]), address=int(fields[2]))
    if any(sections.get(name, {}).get('bytes', 0) for name in ('.bss', '.data', '.noinit')):
        raise RuntimeError('The helper must have no writable static section')
    run(['arm-none-eabi-objcopy', '-O', 'binary', '--only-section=.text', '--only-section=.rodata', str(elf), str(raw)])
    if not 0 < raw.stat().st_size <= LIMIT - ADDRESS:
        raise RuntimeError('Fixed helper exceeds its reserved erased annex')
    symbols = {}
    for line in run(['arm-none-eabi-nm', '--defined-only', str(elf)]).splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[1].lower() in ('t', 'r'):
            symbols[fields[2]] = int(fields[0], 16)
    if any(name not in symbols for name in ('mlog_network_tick', 'mlog_network_event')):
        raise RuntimeError('Both fixed entry points required')
    (output / 'symbols.json').write_text(json.dumps(symbols, indent=2) + '\n')
    result = dict(status='UNINSTALLED_NATIVE_NETWORK_OWNER_OFFLINE_BUILD',
        address=ADDRESS, limit=LIMIT, bytes=raw.stat().st_size, sha256=sha256(raw.read_bytes()).hexdigest(),
        compiler=run(['arm-none-eabi-gcc', '--version']).splitlines()[0], sections=sections,
        source_sha256={name: sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (SOURCE, Path(__file__).name, 'build_checks.py')},
        symbols_sha256=sha256((output / 'symbols.json').read_bytes()).hexdigest(),
        stack_usage=(output / 'owner.su').read_text(), hardware_contacted=False)
    (output / 'manifest.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    result = build(parser.parse_args().output)
    print(json.dumps({k: result[k] for k in ('status', 'bytes', 'sha256', 'stack_usage')}))
