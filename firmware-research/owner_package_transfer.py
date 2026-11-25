"""Exact owner-package file transfer. No radio, key, stage or restart access.

Only new, initially absent reserved package paths can be written. The four
immutable files must be closed and read back through EOF before qualification.
Uncertain writes/reads are never replayed; only known handles may be closed.
"""
from hashlib import sha256
from contextlib import asynccontextmanager
from types import MappingProxyType
import re
import struct


FS = frozenset((4826, n) for n in (0, 1, 2, 3, 4, 5, 11, 12, 13, 26)) | {(4956, 0)}
NAME = re.compile(r'cxu-[0-9a-f]{16}\.(bin|sig)\Z')


def require(value, message):
    if not value:
        raise ValueError(message)


class FixedPackageFiles:
    def __init__(self, files, *, verify_only=False):
        require(type(files) is dict and len(files) == 4, 'Two exact signed package pairs required.')
        for name, raw in files.items():
            require(NAME.fullmatch(name) and type(raw) is bytes and
                    len(raw) == (266240 if name.endswith('.bin') else 256), 'Fixed package path/size required.')
        require({name[:-4] for name in files if name.endswith('.bin')} ==
                {name[:-4] for name in files if name.endswith('.sig')}, 'Both signature companions required.')
        self.files = MappingProxyType(dict(files))
        self.verify_only = verify_only
        self.handles, self.listings = {}, {}
        self.absent, self.created, self.write_closed, self.verified = set(), set(), set(), set()
        self.written = {name: 0 for name in files}
        self.read_bytes = {name: 0 for name in files}
        self.eof = set()
        self.pending = None
        self.failed = False
        self.uncertain_opens, self.uncertain_closes = set(), set()
        self.maximum = 0
        self.calls = 0

    def path(self, raw, prefix):
        require(raw.startswith(prefix) and raw.endswith(b'\0'), 'Unexpected owner-package path encoding.')
        try:
            name = raw[len(prefix):-1].decode('ascii')
        except UnicodeError:
            raise ValueError('Invalid owner-package path.') from None
        require(name in self.files, 'Path is outside the prepared owner package pair.')
        return name

    def begin(self, op, data):
        require(op in FS and type(data) is bytes and self.pending is None, 'Serialized fixed-file RPC required.')
        require(not self.failed or op in ((4826, 3), (4826, 12)), 'Transfer failed; only known-handle close remains.')
        self.calls += 1
        require(self.calls <= 20000, 'Owner package request budget exceeded.')
        if op in ((4826, 0), (4826, 1), (4826, 26)):
            require(data == b'', 'Fixed file query has arguments.')
        elif op == (4956, 0):
            require(data == b'\0', 'Only volume0 capacity may be read.')
        elif op == (4826, 11):
            self.path(data, b'\0')
        elif op in ((4826, 12), (4826, 13)):
            require(data in self.listings, 'Unknown listing handle.')
            if op == (4826, 12):
                name, empty = self.listings.pop(data)
                self.pending = (op, data, (name, empty))
                return
        elif op == (4826, 2):
            if data.startswith(b'\0\0\1\1\1'):
                require(not self.verify_only, 'Retained-package verification cannot create files.')
                name = self.path(data, b'\0\0\1\1\1')
                require(name in self.absent and name not in self.created and self.maximum,
                        'Only one create of an absent owner package is allowed.')
                self.created.add(name)  # Before an ambiguous native open.
                mode = 'write'
            else:
                name = self.path(data, b'\0\1\0\0\0')
                require(name in self.write_closed or self.verify_only, 'Verify the completed owner file only.')
                mode = 'read'
            self.pending = (op, data, (name, mode))
            return
        elif op == (4826, 3):
            require(data in self.handles, 'Unknown file handle.')
            details = self.handles.pop(data)  # Never replay a close with a lost reply.
            self.pending = (op, data, details)
            return
        elif op in ((4826, 4), (4826, 5)):
            require(len(data) >= 8 and data[:4] in self.handles, 'Known owner file handle required.')
            name, mode = self.handles[data[:4]]
            count = int.from_bytes(data[4:8], 'little')
            require(1 <= count <= self.maximum, 'File chunk exceeds the verified native limit.')
            if op == (4826, 5):
                offset = self.written[name]
                require(mode == 'write' and len(data) == count + 8 and
                        data[8:] == self.files[name][offset:offset + count], 'Write differs from the exact package.')
            else:
                require(mode == 'read' and len(data) == 8, 'Read must use the owned read handle.')
        self.pending = (op, data, None)

    def complete(self, code, body):
        require(self.pending is not None and type(code) is int and type(body) is bytes, 'Pending file result required.')
        op, data, details = self.pending
        require(code == 0 or (op == (4826, 13) and code == 1 and body == b''), 'Owner file request refused.')
        if op == (4826, 0):
            require(body == b'\1', 'Filesystem unavailable.')
        elif op == (4826, 1):
            require(body == b'\1\0\0\0\0', 'Expected only native volume0.')
        elif op == (4956, 0):
            require(len(body) == 28, 'Capacity result width differs.')
            total, used, blocks, free, pages, deleted, result = struct.unpack('<6Ii', body)
            require(result == 0 and 0 < used <= total and free >= 4 and
                    total - used >= sum(map(len, self.files.values())) + 512*1024, 'Insufficient verified free space.')
        elif op == (4826, 26):
            require(len(body) == 4 and 64 <= int.from_bytes(body, 'little') <= 4096, 'Unexpected native payload limit.')
            self.maximum = min(1000, int.from_bytes(body, 'little'))
        elif op in ((4826, 11), (4826, 2)):
            require(len(body) == 4 and any(body) and body not in self.handles and body not in self.listings,
                    'Native open returned an invalid or reused handle.')
            if op == (4826, 11):
                self.listings[body] = (self.path(data, b'\0'), False)
            else:
                self.handles[body] = details
        elif op == (4826, 13):
            require(code == 1 and body == b'', 'Owner package path already exists; preserve it without overwrite.')
            name, _ = self.listings[data]
            self.listings[data] = (name, True)
        elif op == (4826, 12):
            require(body == b'', 'Listing close reply differs.')
            name, empty = details
            if empty:
                self.absent.add(name)
        elif op == (4826, 3):
            require(body == b'', 'File close reply differs.')
            name, mode = details
            if mode == 'write':
                if self.written[name] == len(self.files[name]):
                    self.write_closed.add(name)
            elif name in self.eof:
                self.verified.add(name)
        elif op == (4826, 5):
            require(body == data[4:8], 'Native file write length differs.')
            name, _ = self.handles[data[:4]]
            self.written[name] += int.from_bytes(body, 'little')
        elif op == (4826, 4):
            name, _ = self.handles[data[:4]]
            count, offset = int.from_bytes(data[4:8], 'little'), self.read_bytes[name]
            expected = self.files[name][offset:offset + count]
            require(body == struct.pack('<I', len(expected)) + expected, 'Owner package readback differs.')
            if offset == len(self.files[name]):
                require(count == 1, 'One-byte EOF proof required.')
                self.eof.add(name)
            else:
                self.read_bytes[name] += len(expected)
        self.pending = None
        return code, body

    async def call(self, rpc, op, data=b''):
        self.begin(op, data)
        try:
            return self.complete(*(await rpc(op, data)))
        except BaseException:
            if self.pending is not None:
                operation, arguments, details = self.pending
                if operation == (4826, 2):
                    self.uncertain_opens.add(details[0])
                elif operation == (4826, 3):
                    self.uncertain_closes.add(details[0])
            self.pending = None
            self.failed = True
            raise

    def report(self):
        return dict(requests=self.calls, chunk_bytes=self.maximum,
                    created=list(sorted(self.created)), known_open_files=len(self.handles),
                    known_open_listings=len(self.listings), failed=self.failed,
                    uncertain_opens=sorted(self.uncertain_opens), uncertain_closes=sorted(self.uncertain_closes),
                    files=[dict(name=name, bytes=len(raw), sha256=sha256(raw).hexdigest(),
                                written_bytes=self.written[name], readback_bytes=self.read_bytes[name],
                                closed=name not in self.uncertain_opens | self.uncertain_closes | {v[0] for v in self.handles.values()},
                                verified=name in self.verified) for name, raw in self.files.items()])


@asynccontextmanager
async def opened(gate, rpc, operation, data, close_operation):
    _, handle = await gate.call(rpc, operation, data)
    try:
        yield handle
    except BaseException:
        try:
            await gate.call(rpc, close_operation, handle)
        except BaseException:
            pass  # Gate retains cleanup uncertainty; preserve the primary error.
        raise
    else:
        await gate.call(rpc, close_operation, handle)


async def transfer(gate, rpc, persist=lambda: None):
    """Upload four new files. Preserve partial files and failure evidence."""
    queries = [((4826, 0), b''), ((4826, 1), b'')]
    if not gate.verify_only:
        queries.append(((4956, 0), b'\0'))
    queries.append(((4826, 26), b''))
    for op, data in queries:
        await gate.call(rpc, op, data)
    if not gate.verify_only:
        for name in gate.files:
            async with opened(gate, rpc, (4826, 11), b'\0' + name.encode('ascii') + b'\0', (4826, 12)) as listing:
                await gate.call(rpc, (4826, 13), listing)
    for name, raw in gate.files.items():
        if not gate.verify_only:
            async with opened(gate, rpc, (4826, 2), b'\0\0\1\1\1' + name.encode('ascii') + b'\0', (4826, 3)) as handle:
                for offset in range(0, len(raw), gate.maximum):
                    part = raw[offset:offset + gate.maximum]
                    await gate.call(rpc, (4826, 5), handle + struct.pack('<I', len(part)) + part)
                    if gate.calls % 32 == 0:
                        persist()
        async with opened(gate, rpc, (4826, 2), b'\0\1\0\0\0' + name.encode('ascii') + b'\0', (4826, 3)) as handle:
            while gate.read_bytes[name] < len(raw):
                count = min(gate.maximum, len(raw) - gate.read_bytes[name])
                await gate.call(rpc, (4826, 4), handle + struct.pack('<I', count))
                if gate.calls % 32 == 0:
                    persist()
            await gate.call(rpc, (4826, 4), handle + struct.pack('<I', 1))
        persist()
    require(gate.verified == set(gate.files) and not gate.handles and not gate.listings, 'Both signed package pairs must be verified and closed.')
    return gate.report()
