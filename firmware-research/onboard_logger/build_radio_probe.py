"""Build the fixed flash-resident radio probe without accessing the mower."""
from datetime import datetime, timezone
from hashlib import sha256
import json

from build_checks import ROOT, run


ADDRESS = 0x081ef620
SOURCES = ('wifi_probe.c', 'wifi_uart.c', 'wifi_uart.h', 'wifi_rom.c', 'wifi_rom.h', 'build_radio_probe.py')


def main():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    directory = ROOT.parent / 'private/onboard-logging-20261103' / f'radio-probe-arm-{stamp}'
    directory.mkdir()
    target = ['-mcpu=cortex-m4', '-mthumb', '-mfloat-abi=soft']
    common = ['-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-Wshadow', '-Os',
              '-ffreestanding', '-fno-builtin', '-fno-tree-loop-distribute-patterns', '-fstack-usage']
    objects = []
    for source in ('wifi_rom.c', 'wifi_uart.c', 'wifi_probe.c'):
        output = directory / (source[:-2] + '.o')
        run(['arm-none-eabi-gcc', *target, *common, '-c', source, '-o', str(output)])
        objects.append(str(output))
    elf = str(directory / 'probe.elf')
    run(['arm-none-eabi-gcc', *target, '-nostdlib', f'-Wl,-Ttext={ADDRESS:#x},-e,rml_probe_arm',
         '-o', elf, *objects])
    sections = {}
    for line in run(['arm-none-eabi-size', '-A', elf]).splitlines():
        columns = line.split()
        if len(columns) == 3 and columns[0].startswith('.'):
            sections[columns[0]] = int(columns[1])
    if any(sections.get(name, 0) for name in ('.bss', '.data', '.noinit')):
        raise RuntimeError('The Main probe cannot use static writable sections')
    raw = directory / 'radio-probe.bin'
    run(['arm-none-eabi-objcopy', '-O', 'binary', '--only-section=.text', '--only-section=.rodata', elf, str(raw)])
    symbols = {}
    for line in run(['arm-none-eabi-nm', '--defined-only', elf]).splitlines():
        columns = line.split()
        if len(columns) == 3 and columns[1].lower() == 't':
            symbols[columns[2]] = int(columns[0], 16)
    # The existing ARM fixture maps its candidate bytes from sector 23's start.
    (directory / 'core-flash.bin').write_bytes(b'\xff' * (ADDRESS - 0x081e0000) + raw.read_bytes())
    (directory / 'symbols.json').write_text(json.dumps(symbols, indent=2) + '\n')
    manifest = {'address': ADDRESS, 'bytes': raw.stat().st_size, 'sha256': sha256(raw.read_bytes()).hexdigest(),
                'source_sha256': {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES},
                'sections': sections}
    (directory / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({**manifest, 'output': str(directory)}))


if __name__ == '__main__':
    main()
