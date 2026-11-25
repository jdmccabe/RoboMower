"""Reuse one exact signed pair read-only; create only the other absent pair.

Existing files are never overwritten, appended, removed or trusted by name.
Both retained files must match every byte, EOF and close before any creation.
The original capacity, chunk, one-shot and uncertain-handle guards remain.
"""
import struct

import owner_package_transfer as base


class RetainedPairFiles(base.FixedPackageFiles):
    def __init__(self, files, retained, *, verify_only=False):
        super().__init__(files, verify_only=verify_only)
        self.retained = frozenset(retained)
        base.require(len(self.retained) == 2 and self.retained <= files.keys(),
                     'Exactly one fixed retained pair required.')
        binaries = [n for n in self.retained if n.endswith('.bin')]
        base.require(len(binaries) == 1 and binaries[0][:-4]+'.sig' in self.retained,
                     'The retained payload needs its exact signature companion.')

    def begin(self, op, data):
        if op == (4826, 2):
            if data.startswith(b'\0\0\1\1\1'):
                base.require(self.path(data, b'\0\0\1\1\1') not in self.retained,
                             'Retained files are read-only.')
            elif data.startswith(b'\0\1\0\0\0'):
                name = self.path(data, b'\0\1\0\0\0')
                if name in self.retained:
                    # Only this exact read-open uses the existing verify-only
                    # admission. Subsequent byte/EOF/close checks are unchanged.
                    previous = self.verify_only
                    self.verify_only = True
                    try:
                        return super().begin(op, data)
                    finally:
                        self.verify_only = previous
        return super().begin(op, data)

    def report(self):
        return dict(super().report(), retained_read_only=sorted(self.retained))


async def read_back(gate, rpc, name, persist):
    async with base.opened(gate, rpc, (4826, 2), b'\0\1\0\0\0'+name.encode()+b'\0', (4826, 3)) as handle:
        while gate.read_bytes[name] < len(gate.files[name]):
            count = min(gate.maximum, len(gate.files[name])-gate.read_bytes[name])
            await gate.call(rpc, (4826, 4), handle+struct.pack('<I', count))
            if gate.calls % 32 == 0:
                persist()
        await gate.call(rpc, (4826, 4), handle+struct.pack('<I', 1))
    persist()


async def transfer(gate, rpc, persist=lambda: None):
    if gate.verify_only:
        return await base.transfer(gate, rpc, persist)
    for op, data in (((4826, 0), b''), ((4826, 1), b''),
                     ((4956, 0), b'\0'), ((4826, 26), b'')):
        await gate.call(rpc, op, data)
    fresh = [n for n in gate.files if n not in gate.retained]
    # Check both fresh paths first, preserving unexpected files without writes.
    for name in fresh:
        async with base.opened(gate, rpc, (4826, 11), b'\0'+name.encode()+b'\0', (4826, 12)) as listing:
            await gate.call(rpc, (4826, 13), listing)
    # A stale, partial, extended or changed retained pair prevents all writes.
    for name in gate.files:
        if name in gate.retained:
            await read_back(gate, rpc, name, persist)
    base.require(gate.retained <= gate.verified, 'Retained pair not completely verified.')
    for name in fresh:
        raw = gate.files[name]
        async with base.opened(gate, rpc, (4826, 2), b'\0\0\1\1\1'+name.encode()+b'\0', (4826, 3)) as handle:
            for offset in range(0, len(raw), gate.maximum):
                part = raw[offset:offset+gate.maximum]
                await gate.call(rpc, (4826, 5), handle+struct.pack('<I', len(part))+part)
                if gate.calls % 32 == 0:
                    persist()
        await read_back(gate, rpc, name, persist)
    base.require(gate.verified == set(gate.files) and not gate.handles and not gate.listings,
                 'Both signed pairs must be closed and byte-verified.')
    return gate.report()
