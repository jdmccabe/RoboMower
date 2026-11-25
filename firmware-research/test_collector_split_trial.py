"""Exercise the exact split permissions, native entry and disconnected evidence gates."""
from functools import partial
import gzip
import struct
import sys
import unittest
from unittest.mock import AsyncMock, patch

import cbor2
import collector_split_trial as trial
import test_collector_recording as recording
import test_collector_recording_host as host
import test_collector_recording_workers as workers
from test_collector_acquisition_route import FRAME, INPUT, REGS
from test_collector_flush_boundary import FLUSH as PROVIDER
from unicorn import arm_const as arm


capture, split = trial.capture, trial.split
native, policy = recording.native, recording.PolicyVM


class SplitFixture(recording.RecordingFixture):
    def __init__(self, image, **kwargs):
        super().__init__(image, **kwargs)
        self.flushes = []
        self.cpu.hook_add(native.UC_HOOK_CODE, self.flush, begin=PROVIDER, end=PROVIDER)

    def flush(self, cpu, address, size, user):
        self.flushes.append(cpu.reg_read(REGS[0]))
        cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def request_flush(self, image):
        address, = struct.unpack_from('<I', image, split.FLUSH_ENTRY + 4 - native.BASE)
        self.cpu.mem_write(FRAME, struct.pack('<IHHHHI', 0, *split.FLUSH, 0, 4, INPUT))
        self.call(address & ~1, FRAME, native.CALLBACK | 1)
        return self.reply, self.flushes


class SplitTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(trial.twelve.profile_values(capture.PROFILE_VALUES))
        cls.baseline = split.recording.original.BASELINE.read_bytes()
        cls.candidate = trial.make_trial().bundle('diagnostic')['target']

    def test_policy_allows_exact_flush_only_at_service_level(self):
        old, new = policy(self.baseline), policy(self.candidate)
        for level in (0, 1, 3, 4, 5):
            self.assertEqual(new.run(split.FLUSH, level=level, payload=capture.base.CHANNEL),
                             old.run(split.FLUSH, level=level, payload=capture.base.CHANNEL))
        self.assertEqual(new.run(split.FLUSH, payload=capture.base.CHANNEL), 0)
        self.assertEqual(new.run((4512, 9), payload=b''), 0)
        for channel in (0, 7, 9, 10, 0xFFFFFFFF):
            self.assertEqual(new.run(split.FLUSH, payload=struct.pack('<I', channel)), 5)
        for width in (0, 3, 5):
            self.assertEqual(new.run(split.FLUSH, payload=capture.base.CHANNEL, declared=width), 5)
        self.assertEqual(new.run(split.FLUSH, payload=capture.base.CHANNEL, input_pointer=0), 5)
        for op in ((5412, 8), (5412, 9), (5412, 14), (5612, 3)):
            self.assertEqual(new.run(op, payload=capture.base.CHANNEL), old.run(op, payload=capture.base.CHANNEL))

    def test_dispatch_checks_exact_profile_and_stationary_gates(self):
        r = split.recording.records
        self.assertEqual(SplitFixture(self.candidate, state=7).request_flush(self.candidate), (0, [8]))
        for channel in (0, 9):
            self.assertEqual(SplitFixture(self.candidate, channel=channel, state=7).request_flush(self.candidate), (1, []))
            self.assertEqual(SplitFixture(self.candidate, channel=channel, state=7, level=3).request_flush(self.candidate),
                             SplitFixture(self.baseline, channel=channel, state=7, level=3).request_flush(self.baseline))
        for address, value in ((r.CHANNEL_INTERNAL, 1), (r.CHANNEL_USED, 0), (r.POWER, 0),
                               (r.STATE, 5), (r.ERROR, 1), (r.DRIVER_OWNER, 1)):
            vm = SplitFixture(self.candidate, state=7)
            vm.values[address] = value
            self.assertEqual(vm.request_flush(self.candidate), (1, []))
        for offset, value in ((0x88, b'X'), (0xD4, b'\1'), (0x343, b'\1'), (0x344, b'\1'),
                              (0x34C, struct.pack('<I', capture.SAMPLES)), (0x350, struct.pack('<I', 1))):
            vm = SplitFixture(self.candidate, state=7)
            vm.cpu.mem_write(vm.context + offset, value)
            self.assertEqual(vm.request_flush(self.candidate), (1, []), hex(offset))

    def test_exact_two_segment_count_cadence_and_clock_continuity(self):
        raw, _ = trial.twelve.first_log()
        doc, _ = capture.log.decoder.gzip_document(raw)
        rows = [dict(doc['recordings'][i % 11], ms=1000 + i * 5016) for i in range(capture.SAMPLES)]

        def segment(items):
            return capture.verify_segment(gzip.compress(cbor2.dumps(dict(doc, recordings=items)), mtime=0))

        first, second = segment(rows[:5]), segment(rows[5:])
        self.assertEqual(capture.verify_pair(first, second)['segment_boundary_ms'], 5016)
        for bad in (dict(second, first_ms=10), dict(second, samples=18), dict(second, first_ms=second['first_ms'] + 5000)):
            with self.assertRaises(RuntimeError):
                capture.verify_pair(first, bad)

    def test_disconnect_proof_charges_all_possible_connected_samples(self):
        before = dict(request_started=31.0, successes=48)
        after = dict(reply_received=71.0, successes=112)
        self.assertEqual(capture.offline_samples(before, after, 33.0, 63.0), 5)
        self.assertEqual(capture.offline_samples(before, dict(after, successes=64), 33.0, 63.0), 0)
        with self.assertRaises(RuntimeError):
            capture.offline_samples(before, after, 34.0, 63.0)

    async def test_owned_listing_preserves_existing_logs_and_flags_unexpected_indices(self):
        previous = capture.base.LOG_DIRECTORY + 'Configs/RoboMowerProbe12_1.cbor.gzip'
        unexpected = capture.paths[1].replace('_2.cbor.gzip', '_3.cbor.gzip')
        rows = {name: (12, 0, 0, 0, 0) for name in (previous, unexpected, *capture.paths)}
        with patch.object(capture.base, 'listing', new=AsyncMock(return_value=rows)):
            self.assertEqual(set(await capture.owned_listing(None)), {unexpected, *capture.paths})


def native_tests(loader):
    class RecordingTests(recording.RecordingTests):
        def test_pinned_profile_runs_stock_parser_despite_other_filesystem_bytes(self):
            fixture = partial(recording.CommandFileFixture, name=capture.MARKER)
            with patch.object(recording, 'CommandFileFixture', fixture):
                super().test_pinned_profile_runs_stock_parser_despite_other_filesystem_bytes()

        def test_native_start_and_stop_use_the_exact_runtime_profile(self):
            start, stop = split.recording.START, split.recording.STOP
            self.assertEqual(recording.RecordingFixture(self.candidate).request(start), (0, [(0, 8)]))
            self.assertEqual(recording.RecordingFixture(self.candidate, state=7).request(stop), (0, [(9, 8)]))
            self.assertEqual(recording.RecordingFixture(self.candidate, state=7).request(start), (1, []))
            for offset, value in ((0x341, b'\0'), (0x343, b'\1'), (0x344, b'\1'), (0x88, b'X'), (0xD4, b'\1'),
                                  (0x34C, struct.pack('<I', capture.SAMPLES)), (0x350, struct.pack('<I', 1))):
                vm = recording.RecordingFixture(self.candidate)
                vm.cpu.mem_write(vm.context + offset, value)
                self.assertEqual(vm.request(start), (1, []), hex(offset))

    return unittest.TestSuite(loader.loadTestsFromTestCase(case) for case in (RecordingTests, workers.RecordingWorkerTests))


def main():
    with trial.twelve.profile_values(capture.PROFILE_VALUES):
        loader = unittest.TestLoader()
        if sys.argv[1:] == ['--native']:
            with trial.split_builder():
                return not unittest.TextTestRunner(verbosity=2).run(native_tests(loader)).wasSuccessful()
        if sys.argv[1:] == ['--recovery']:
            import collector_recording_recovery as recovery

            recovery.DIRECTORY = trial.PRIVATE / 'recovery'
            with trial.split_builder():
                print(recovery.run())
            return 0
        if sys.argv[1:] == ['--host']:
            host.trial = trial.make_trial()
            with trial.twelve.profile_values(trial.twelve.LEGACY):
                return not unittest.TextTestRunner(verbosity=2).run(loader.loadTestsFromTestCase(host.RecordingHostTests)).wasSuccessful()
        return not unittest.TextTestRunner(verbosity=2).run(loader.loadTestsFromTestCase(SplitTests)).wasSuccessful()


if __name__ == '__main__':
    raise SystemExit(main())
