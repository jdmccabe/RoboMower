"""Offline exact-image adapter fixture; filesystem and OS boundaries are mocked.

The compiled new adapter and unchanged native profile matcher/timer-descriptor
creation execute as ARM code. This cannot establish hardware timing or I/O.
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import zlib

from .native_delivery_vm import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
from .native_delivery_vm import UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_PROT_READ, UC_PROT_EXEC, arm

BASE, RAM, EXT, CACHE = 0x08000000, 0x20000000, 0xC0800000, 0xC068CDF8
POOL, HEAP, FREE, END = 0x20022AB4, 0x20009698, 0x200096B0, 0x2001DEA8
FRAME, INPUT, STACK = RAM + 0x1000, RAM + 0x1100, RAM + 0x4F000
RETURN, ANSWER = 0x081FF000, 0x081FF004
CONFIG, TOKEN = 0x081F0400, 0x4C474338
IMAGE_SHA256 = '96456a9008ca0c3cd5671cec80e01f01df8e160c3ea88eb766f1e391f0b52a0c'
IMAGE = Path(__file__).resolve().parents[1] / 'private/logging-owner-tls-20261120/packages/diagnostic/target-full.bin'
REGS = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)
BOUNDARIES = (0x0804157A, 0x0804158A, 0x08044B12, 0x08044DC8, 0x08041EF4,
              0x080B67C0, 0x080E49BA, 0x08051C36, 0x08051E5C, 0x08051DC4,
              0x08051C86, 0x08051C48, 0x0817268A, 0x08172718)


class BridgeVM:
    def __init__(self, build, files, device, key, serial, *, candidate_image=None):
        build = Path(build)
        self.manifest = json.loads((build / 'manifest.json').read_text())
        text = (build / 'delivery.bin').read_bytes()
        baseline = IMAGE.read_bytes()
        assert sha256(baseline).hexdigest() == IMAGE_SHA256
        image = baseline if candidate_image is None else candidate_image
        assert type(image) is bytes and len(image) == 0x200000
        self.dispatch = candidate_image is not None
        assert sha256(text).hexdigest() == self.manifest['sha256']
        assert self.manifest['encryption_added'] is False
        self.symbols = self.manifest['symbols']
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
        self.cpu.mem_map(BASE, len(image), UC_PROT_READ | UC_PROT_EXEC)
        self.cpu.mem_write(BASE, image)
        offset = self.manifest['flash'] - BASE
        assert image[offset:offset+len(text)] == (text if self.dispatch else b'\xff' * len(text))
        self.cpu.mem_write(self.manifest['flash'], text)
        self.cpu.mem_map(RAM, 0x50000)
        self.cpu.mem_map(EXT, 0x10000)
        self.cpu.mem_map(CACHE & ~4095, 0x2000)
        document = struct.pack('<III16s32s', 0x31444D52, 1, serial, device, key)
        document += struct.pack('<I', zlib.crc32(document))
        if self.dispatch:
            assert image[CONFIG-BASE:CONFIG-BASE+64] == document
            for offset, minor, name in ((0x24EB4, 4, 'rmld_rpc_get'), (0x24EC0, 5, 'rmld_rpc_ack')):
                assert image[offset-4:offset] == struct.pack('<HH', 4826, minor)
                assert struct.unpack_from('<I', image, offset)[0] == self.symbols[name] | 1
        else:
            self.cpu.mem_write(CONFIG, document)
        self.cpu.mem_write(CACHE + 0x341, b'\1' * 4)
        self.cpu.mem_write(CACHE + 0x348, struct.pack('<III', 5000, 0, 64))
        self.cpu.mem_write(CACHE + 4, b'\1')
        self.cpu.mem_write(CACHE + 0x88, b'Configs/RoboMowerTelemetry1'.ljust(64, b'\0'))
        self.cpu.mem_write(POOL + 395 * 28 + 4, b'\1')
        self.cpu.mem_write(HEAP, struct.pack('<6I', FREE, 0, END, 1024, 1024, 0x80000000))
        self.cpu.mem_write(FREE, struct.pack('<2I', END, 1024))
        self.files = dict(files)
        self.handles = {}
        self.next_handle = 10
        self.calls = []
        self.depth = self.allocations = self.frees = self.timers = 0
        self.allocated = 0
        self.null_allocation = self.close_failure = self.read_failure = False
        self.done = False
        self.reply = None
        self.stack_low = STACK
        for address in (*BOUNDARIES, RETURN, ANSWER):
            self.cpu.hook_add(UC_HOOK_CODE, self.boundary, begin=address, end=address)
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, self.write)

    def u32(self, address):
        return struct.unpack('<I', self.cpu.mem_read(address, 4))[0]

    def set32(self, address, value):
        self.cpu.mem_write(address, struct.pack('<I', value))

    def string(self, address, maximum=100):
        raw = bytes(self.cpu.mem_read(address, maximum))
        assert b'\0' in raw
        return raw.split(b'\0', 1)[0].decode('ascii')

    def write(self, cpu, access, address, size, value, user):
        stack = STACK - 8192 <= address and address + size <= STACK
        if stack:
            self.stack_low = min(self.stack_low, address)
        assert (stack or EXT <= address and address + size <= EXT + self.allocated or
                POOL <= address and address + size <= POOL + 395 * 28 + 4), hex(address)

    def boundary(self, cpu, address, size, user):
        r0, r1, r2, r3 = (cpu.reg_read(reg) for reg in REGS)
        result = 1
        if address == RETURN:
            self.done = True
            cpu.emu_stop()
            return
        if address == ANSWER:
            assert r0 == FRAME and r2 <= 280
            self.reply = (r1, bytes(cpu.mem_read(r3, r2)) if r2 else b'')
        elif address == 0x0804157A:
            self.depth += 1
        elif address == 0x0804158A:
            assert self.depth > 0
            self.depth -= 1
        elif address == 0x08044B12:
            assert self.depth == 1 and 32916 < r0 < 34000 and self.allocations == 0
            self.allocations += 1
            self.allocated = r0 if not self.null_allocation else 0
            result = EXT if self.allocated else 0
        elif address == 0x08044DC8:
            assert self.depth == 1 and r0 == EXT
            self.frees += 1
        elif address == 0x08041EF4:
            assert self.depth == 1 and (r0, r1, r2) == (0, 100, 0)
            assert POOL <= r3 < POOL + 395 * 28 and (r3 - POOL) % 28 == 0
            assert self.u32(cpu.reg_read(arm.UC_ARM_REG_SP)) == 0x08040519
            self.timers += 1
            result = RAM + 0x10000
        elif address in (0x0817268A, 0x08172718):
            assert (r0, r1) == (FRAME, ANSWER | 1)
            self.calls.append(('delegate', address))
            self.reply = (-1, b'')
        elif address == 0x080B67C0:
            assert r0 == 8
            cpu.mem_write(r1, bytes(96))
            cpu.mem_write(r1 + 22, struct.pack('<I', 4))
        elif address == 0x080E49BA:
            assert r0 == 4
            # Model a valid empty counter range separately from an unavailable
            # native range (false return); false does not establish emptiness.
            cpu.mem_write(r1, struct.pack('<I', min(self.files, default=0)))
            cpu.mem_write(r2, struct.pack('<I', max(self.files, default=0)))
        elif address == 0x08051C36:
            assert (r0, r3) == (0, 9) and not self.handles
            assert self.u32(cpu.reg_read(arm.UC_ARM_REG_SP) + 4) == 0
            match = re.fullmatch(r'GenericDataCollector/Channel8/Configs/RoboMowerTelemetry1_([1-9][0-9]{0,9})\.cbor\.gzip', self.string(r2))
            assert match
            number = int(match[1])
            self.calls.append(('open', number, r3))
            result = int(number in self.files)
            if result:
                handle = self.next_handle
                self.next_handle += 1
                self.handles[handle] = [number, 0]
                cpu.mem_write(r1, struct.pack('<I', handle))
        elif address == 0x08051E5C:
            assert r0 in self.handles
            cpu.mem_write(r1, struct.pack('<I', len(self.files[self.handles[r0][0]])) + bytes(208))
        elif address == 0x08051DC4:
            assert r0 in self.handles and r2 == 0
            number, _ = self.handles[r0]
            assert r1 <= len(self.files[number])
            self.handles[r0][1] = r1
            cpu.mem_write(r3, struct.pack('<I', r1))
        elif address == 0x08051C86:
            assert r0 in self.handles and 0 < r1 <= 512
            assert EXT <= r2 and r2 + r1 <= EXT + self.allocated
            number, offset = self.handles[r0]
            raw = b'' if self.read_failure else self.files[number][offset:offset + r1]
            cpu.mem_write(r3, struct.pack('<I', len(raw)))
            if raw:
                cpu.mem_write(r2, raw)
            self.handles[r0][1] += len(raw)
            self.calls.append(('read', number, offset, len(raw)))
            result = int(bool(raw))
        elif address == 0x08051C48:
            assert r0 in self.handles
            self.calls.append(('close', r0))
            result = int(not self.close_failure)
            if result:
                del self.handles[r0]
        else:
            raise AssertionError(hex(address))
        cpu.reg_write(REGS[0], result)
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request(self, name, body):
        assert len(body) <= 512
        self.cpu.mem_write(FRAME, struct.pack('<I4HI', 1, 4826, 4 if name == 'rmld_rpc_get' else 5, 0, len(body), INPUT))
        self.cpu.mem_write(INPUT, body)
        for reg, value in zip(REGS, (FRAME, ANSWER | 1, 0, 0)):
            self.cpu.reg_write(reg, value)
        self.cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        self.reply = None
        self.done = False
        entry = self.u32(BASE + (0x24EB4 if name == 'rmld_rpc_get' else 0x24EC0)) if self.dispatch else self.symbols[name] | 1
        self.cpu.emu_start(entry, RETURN + 16, count=20000000, timeout=5000000)
        assert self.done and self.reply is not None, hex(self.cpu.reg_read(arm.UC_ARM_REG_PC))
        assert self.cpu.reg_read(arm.UC_ARM_REG_SP) == STACK and self.depth == 0
        return self.reply

    def get(self, offset=0, maximum=240):
        code, raw = self.request('rmld_rpc_get', struct.pack('<2I', TOKEN, offset | (maximum << 16)))
        if code == 0:
            assert len(raw) >= 4 and int.from_bytes(raw[:4], 'little') == len(raw)-4
            raw = raw[4:]
        return code, raw

    def packet(self):
        for _ in range(80):
            code, raw = self.get()
            assert code == 0 and len(raw) >= 36
            state = struct.unpack_from('<8I', raw)
            if state[0] == 3:
                break
        else:
            raise AssertionError(state)
        total, parts = state[6], []
        for offset in range(0, total, 240):
            code, raw = self.get(offset)
            assert code == 0 and struct.unpack_from('<8I', raw) == state
            assert struct.unpack_from('<I', raw, 32)[0] == offset
            assert len(raw) == 36 + min(240, total - offset)
            parts.append(raw[36:])
        return b''.join(parts)

    def acknowledge(self, ack):
        return self.request('rmld_rpc_ack', struct.pack('<II', TOKEN, 140) + ack)
