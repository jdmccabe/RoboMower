"""Build the fixed simulator module only. Never creates an installable image."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOGGER = HERE.parent / 'onboard_logger'
DEST = ROOT / 'app/private/simulation'
TOOLS = HERE.parent / 'private/native-delivery-20261121/dependencies/arm-gnu-14.3/bin'


def build():
    def tool(name):
        exe = 'arm-none-eabi-' + name
        return shutil.which(exe) or str(TOOLS / (exe + '.exe'))

    DEST.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=DEST) as tmp:
        def run(command):
            return subprocess.check_output(command, cwd=tmp, timeout=30, text=True)
        run([tool('gcc'), '-std=c11', '-mcpu=cortex-m4', '-mthumb', '-Os', '-Wall', '-Wextra',
             '-Werror', '-ffreestanding', '-fno-builtin', '-nostdlib', '-I', str(LOGGER),
             '-I', str(HERE.parent/'routing'), str(HERE.parent/'routing/route.c'),
             str(HERE/'pattern.c'), str(LOGGER/'logger.c'), '-Wl,-Ttext=0x100000,-e,simulate',
             '-o', 'core.elf'])
        run([tool('objcopy'), '-O', 'binary', '-j', '.text', '-j', '.rodata', 'core.elf', 'core.bin'])
        symbols = run([tool('nm'), 'core.elf']).splitlines()
        entry = next(int(s.split()[0],16) for s in symbols if s.endswith(' T simulate'))
        code = (Path(tmp)/'core.bin').read_bytes()
        paths = [HERE/'pattern.c', LOGGER/'logger.c', LOGGER/'logger.h',HERE.parent/'routing/route.c',HERE.parent/'routing/route.h']
        order = next(int(s.split()[0],16) for s in symbols if s.endswith(' T rm_order'))
        rank = next(int(s.split()[0],16) for s in symbols if s.endswith(' T rm_rank'))
        grip = next(int(s.split()[0],16) for s in symbols if s.endswith(' T simulate_grip'))
        info = dict(entry=entry, grip=grip, order=order, rank=rank, code=code.hex(), sources=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths])
        artifact = Path(tmp)/'core.json'
        artifact.write_text(json.dumps(info),encoding='utf-8')
        artifact.replace(DEST/'core.json')
        print(f'Built {len(code)} bytes for offline Cortex-M4 simulation.')


if __name__ == '__main__':
    build()
