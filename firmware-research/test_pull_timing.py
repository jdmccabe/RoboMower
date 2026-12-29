"""Offline ARM replay. Source costs are injected, never inferred hardware times."""
import gzip
import json
from hashlib import sha256
import tempfile
import unittest

import cbor2
import pull_logger_package as package
from test_native_log_reconnect import ReconnectVM, legacy
from test_http_native import BRIDGE, SOURCE_CB

OLD = package.ROOT / 'private/logging-http-native-20261128/revision-05/native-build-01'


class TimedLogger(ReconnectVM):
    def __init__(self, build, image, **kwargs):
        meta = json.loads((build / 'manifest.json').read_bytes())
        offset = meta['flash'] - 0x08000000
        assert sha256(image[offset:offset+meta['bytes']]).hexdigest() == meta['sha256']
        self.image_cache = {(meta['sha256'], True): image}
        self.work = []
        self.calls_per_get = []
        self.cost = {}
        self.inside_tick = False
        super().__init__(build, **kwargs)

    def hook(self, cpu, address, size, user):
        for name in ('select', 'read', 'close'):
            if address == SOURCE_CB[name]:
                self.work.append((self.cycles, self.inside_tick, name))
                self.now = (self.now + self.cost.get(name, 0)) & 0xffffffff
        return super().hook(cpu, address, size, user)

    def sample(self):
        self.inside_tick = True
        start = self.now
        try:
            self.tick(2500)
        finally:
            self.inside_tick = False
        return (self.now - start - 2500) & 0xffffffff

    def rpc(self, operation, arguments):
        first = len(self.work)
        result = super().rpc(operation, arguments)
        self.calls_per_get.append(sum(name != 'close' for _, _, name in self.work[first:]))
        return result


def survey_file(first):
    document = cbor2.loads(gzip.decompress(legacy.native_file(range(first, first+12))))
    for i, entry in enumerate(document['recordings'], first):
        entry.update(st=100000 + i*5//2, ms=1000 + i*2500)
    return gzip.compress(cbor2.dumps(document), mtime=0)


class PullTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pair = package.assets('diagnostic')
        cls.before, cls.target = pair['before'], pair['after']

    def test_same_file_cost_at_trigger_cycle(self):
        # Same 782-byte size and sample phase as the saved incident. The
        # synthetic service costs below are a stress case, not a measurement.
        for build, image in [(OLD, self.before), (package.BUILD, self.target)]:
            vm = TimedLogger(build, image, files={10: bytes(782)})
            vm.cycles = 14892
            vm.ready_manual()
            vm.net(0x01f20005, 0)
            vm.control()
            vm.now += 30000
            vm.cycles = 14904
            vm.cost = {'select': 120, 'read': 180}
            blocked = vm.sample()
            if build == OLD:
                self.assertEqual([name for _, _, name in vm.work], ['select', 'read', 'read', 'close'])
                self.assertEqual(blocked, 480)
            else:
                self.assertEqual(vm.work, [])
                self.assertEqual(blocked, 0)
                self.assertEqual(vm.status()[6], 0)
                for _ in range(3):
                    self.assertEqual(vm.sample(), 0)
                self.assertEqual(vm.status()[6], 1)
                self.assertEqual(vm.work, [])

    def test_no_file_work_when_empty_locked_or_pending(self):
        vm = TimedLogger(package.BUILD, self.target)
        vm.now = 0xfffff000
        vm.put(BRIDGE + 16, 1)
        vm.sample()
        self.assertFalse(any(c[0] == 'open' for c in vm.calls))
        vm.put(BRIDGE + 16, 0)
        vm.sample()
        for _ in range(62):
            vm.sample()
        self.assertEqual(sum(c[0] == 'open' for c in vm.calls), 1)
        self.assertEqual(vm.work, [])
        self.assertEqual(vm.status()[6], 1)

    def test_30_minutes_with_empty_probe_outages_and_slow_files(self):
        vm = TimedLogger(package.BUILD, self.target)
        vm.now = 0xfffff000
        vm.cost = {'select': 120, 'read': 180}
        profiles = {legacy.DEVICE: legacy.CollectorProfile(legacy.MID, legacy.SERIAL, legacy.KEY)}
        sessions = []
        with tempfile.TemporaryDirectory() as tmp:
            store = legacy.CollectorStore(legacy.Path(tmp) / 'saved.sqlite3')
            for cycle in range(1, 745):
                # Only expose closed, eligible files to the existing bridge.
                if cycle % 12 == 1 and 1 < cycle <= 721:
                    vm.files[cycle//12] = survey_file(cycle-13)
                vm.cpu.mem_write(legacy.NET+4, bytes([int(not 420 <= cycle < 540)]))
                self.assertEqual(vm.sample(), 0)
                if vm.status()[6] != 1:
                    continue
                if 120 <= cycle < 240:
                    vm.net(0x01f20003, 0)
                    vm.control()
                    continue
                vm.net(0x01f20002, 2)
                vm.control()
                peer = legacy.NativePeer(self.target, vm.rpc)
                link = legacy.FramedObservedDataLink(peer)
                result = legacy._deliver_retained_backlog(link, legacy.SERIAL, self.target, store, profiles)
                timings = link.diagnostic()['read_round_trip']
                self.assertIn('poll', timings)
                if result['new_files']:
                    self.assertGreater(timings['first']['count'], 0)
                    self.assertGreater(timings['fragment']['count'], 0)
                sessions.append((cycle, result['new_files']))
                vm.net(0x01f20005, 0)
                vm.control()
            self.assertEqual(sessions[0], (1, 0))
            self.assertTrue(any(c >= 240 and c < 420 and n >= 10 for c, n in sessions))
            self.assertTrue(any(c >= 540 and n >= 10 for c, n in sessions))
            self.assertFalse(any(tick for _, tick, _ in vm.work))
            self.assertEqual(max(vm.calls_per_get), 1)
            self.assertEqual(vm.owners(), (0, 0, 0))
            self.assertEqual(vm.source_status()[5], 60)
            with store.connect() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM collector_files').fetchone(), (60,))
                self.assertEqual([row[0] for row in db.execute('SELECT cycle FROM collector_samples ORDER BY cycle')],
                                 list(range(720)))


if __name__ == '__main__':
    unittest.main()
