"""Repeat the fixed recording with one native warm-up tick before 12 samples."""
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import unittest

import cbor2
import collector_recording_trial as original
import collector_single_chain_log as log
import recover_collector_recording_log as witness


PRIVATE = original.PRIVATE.with_name('collector-twelve-samples-20261105')
OUTPUT = PRIVATE / 'packages'
PROFILE = original.patch.profile
BASE_PATH = b'Configs/RoboMowerProbe12'
COMMAND_PATH = BASE_PATH.decode('ascii') + '.jbor'
SAMPLES = 12
NATIVE_CYCLES = SAMPLES + 1
FIRST_READ_SHA = '5b12907ddb5ff1e046099d8b983d48f49b7b1faee2ceed92333ddfc4e5d08988'
FIRST_LOG_SHA = '137f08ad7c3d862468667c808f0be3bd6f72e4642d8486fabf98f332b43faeff'
IMAGE = '23d9041d751f55ec02353672f85ef5b2f884e15439e15ba1dc30f48262b1f069'
SPECS = {
    'diagnostic': ('cxu-500fc670a144a31f.bin', '9eec03d76d9a84d1053bc1795a6865f4acbb0829b4747bbd88459acf3abae86f',
                   original.BASE, IMAGE),
    'restore': ('cxu-da333bed6924a693.bin', '792d5795bdf6bf075c172477070eea37380d8aad2e0cfeaa0969841f8f08a8ad',
                IMAGE, original.BASE),
}
LEGACY = PROFILE.TIMING, PROFILE.BASE_PATH, PROFILE.COMMAND_PATH
REVISED = (5000, NATIVE_CYCLES, 1), BASE_PATH, COMMAND_PATH
require, sha = original.require, original.sha


@contextmanager
def profile_values(values):
    # Keep the archived first trial and its source seal intact. The command
    # line runs one profile at a time and never switches values across an await.
    previous = PROFILE.TIMING, PROFILE.BASE_PATH, PROFILE.COMMAND_PATH
    PROFILE.TIMING, PROFILE.BASE_PATH, PROFILE.COMMAND_PATH = values
    try:
        yield
    finally:
        PROFILE.TIMING, PROFILE.BASE_PATH, PROFILE.COMMAND_PATH = previous


def first_log():
    with profile_values(LEGACY):
        entry, _, restore_sha = witness.reviewed()
        claim = json.loads((original.PRIVATE / 'log-read-attempt.json').read_bytes())
        run = Path(claim['run']).resolve(strict=True)
        require(run.is_relative_to(original.PRIVATE.resolve()), 'Owned prior read required')
        receipt = (run / 'result.json').read_bytes()
        require(sha(receipt) == FIRST_READ_SHA, 'Original read result differs')
        report = json.loads(receipt)
        require(report['file'] == entry and report['restore_sha256'] == restore_sha
                and report['error'] == 'ValueError: Invalid record clock/counter fields.'
                and not report.get('connection_cleanup'), 'Original saved-log witness differs')
        raw = (run / 'channel8.cbor.gzip').read_bytes()
        require(len(raw) == entry['size'] and sha(raw) == FIRST_LOG_SHA, 'Owned first file differs')
        require(log.verify(raw, 11)['samples'] == 11, 'Eleven verified physical samples required')
    return raw, restore_sha


def prepare():
    first_log()
    workers = original.workers
    previous_output, previous_package = workers.OUTPUT, workers.package

    def renamed(baseline, candidate, mode):
        raw, meta, before, target = previous_package(baseline, candidate, mode)
        meta['payload_filename'] = 'cxu-' + sha(b'twelve-samples/' + mode.encode() + raw)[:16] + '.bin'
        return raw, meta, before, target

    workers.OUTPUT, workers.package = OUTPUT, renamed
    try:
        return workers.prepare()
    finally:
        workers.OUTPUT, workers.package = previous_output, previous_package


def make_trial():
    manifest = json.loads((OUTPUT / 'manifest.json').read_bytes())
    prepared = {mode: (row['payload_filename'], row['sha256'], row['expected_before_sha256'], row['target_sha256'])
                for mode, row in manifest.items()}
    require(prepared == SPECS, 'Both exact revised packages are required')
    trial = original.isolated('collector_recording_trial.py', 'owned_twelve_sample_trial')
    trial.PRIVATE, trial.PLAN = PRIVATE, PRIVATE / 'trial-plan.json'
    trial.workers = SimpleNamespace(OUTPUT=OUTPUT, SIZE=original.workers.SIZE, SECTORS=original.workers.SECTORS,
                                    outside=original.workers.outside, compact_body=original.workers.compact_body)
    trial.IMAGE, trial.SPECS = IMAGE, SPECS
    trial.SOURCES = tuple(sorted(set(original.SOURCES) | {
        'collector_twelve_sample_trial.py', 'collector_single_chain_log.py',
        'recover_collector_recording_log.py', 'test_collector_single_chain_log.py',
    }))
    trial.previous_restore = lambda: first_log()[1]

    capture = original.isolated('collector_acquisition.py', 'owned_twelve_sample_capture')
    capture.MARKER = COMMAND_PATH
    capture.LOG_NAME = re.compile(re.escape(capture.LOG_DIRECTORY + BASE_PATH.decode('ascii')) + r'_[0-9]{1,10}\.cbor\.gzip\Z')
    capture.verify_log = lambda raw: log.verify(raw, SAMPLES)
    all_logs = capture.listing

    async def owned_listing(session, prefix):
        rows = await all_logs(session, prefix)
        if prefix == capture.LOG_DIRECTORY:
            return {path: item for path, item in rows.items() if capture.LOG_NAME.fullmatch(path)}
        return rows

    capture.listing = owned_listing
    trial.capture = capture
    old_seal = trial.seal

    def seal():
        result = old_seal()
        require(b'TWELVE_SAMPLE_LOG_AND_OWNERSHIP_REGRESSION_PASSED' in (PRIVATE / 'host.txt').read_bytes(),
                'Revised log and namespace regression required')
        result.update(status='TWELVE_SAMPLE_RECORDING_OFFLINE_QUALIFIED',
                      first_read_sha256=FIRST_READ_SHA, first_log_sha256=FIRST_LOG_SHA,
                      native_repeat_cycles=NATIVE_CYCLES, required_samples=SAMPLES,
                      scope='One stationary 12-sample single-chain recording with 13 native ticks, exact rollback and restore.')
        return result

    trial.seal = seal
    return trial


def native_checks():
    import test_collector_recording as native
    import test_collector_recording_workers as workers

    class RecordingTests(native.RecordingTests):
        def test_native_start_and_stop_use_the_exact_runtime_profile(self):
            self.assertEqual(native.RecordingFixture(self.candidate).request(original.patch.START), (0, [(0, PROFILE.SLOT)]))
            self.assertEqual(native.RecordingFixture(self.candidate, state=6).request(original.patch.STOP), (0, [(9, PROFILE.SLOT)]))
            for count in (0, 12, 14):
                vm = native.RecordingFixture(self.candidate)
                vm.cpu.mem_write(vm.context + 0x34C, count.to_bytes(4, 'little'))
                self.assertEqual(vm.request(original.patch.START), (1, []))

    loader = unittest.TestLoader()
    tests = unittest.TestSuite((loader.loadTestsFromTestCase(RecordingTests),
                                loader.loadTestsFromTestCase(workers.RecordingWorkerTests)))
    return 0 if unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful() else 1


def host_checks():
    import test_collector_recording_host as host

    variant = make_trial()
    raw, _ = first_log()
    doc, _ = log.decoder.gzip_document(raw)
    last = dict(doc['recordings'][-1])
    last['ms'] += 5015
    last['st'] += 5
    doc['recordings'].append(last)
    require(variant.capture.verify_log(gzip.compress(cbor2.dumps(doc), mtime=0))['samples'] == SAMPLES,
            'Complete 12-row native single-chain fixture refused')
    try:
        variant.capture.verify_log(raw)
    except ValueError as error:
        require(str(error) == 'Owned log sample count differs', 'Unexpected refusal of 11-sample fixture')
    else:
        raise RuntimeError('First incomplete capture must not qualify')
    require(variant.capture.LOG_NAME.fullmatch('GenericDataCollector/Channel8/Configs/RoboMowerProbe12_2.cbor.gzip')
            and not variant.capture.LOG_NAME.fullmatch('GenericDataCollector/Channel8/Configs/RoboMowerProbe_1.cbor.gzip'),
            'Capture namespace overlaps the original log')
    print('TWELVE_SAMPLE_LOG_AND_OWNERSHIP_REGRESSION_PASSED', flush=True)
    host.trial = variant
    with profile_values(LEGACY):
        tests = unittest.TestLoader().loadTestsFromTestCase(host.RecordingHostTests)
        return 0 if unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful() else 1


def main():
    with profile_values(REVISED):
        if sys.argv[1:] == ['--prepare']:
            print(json.dumps(prepare(), indent=2))
        elif sys.argv[1:] == ['--native-check']:
            return native_checks()
        elif sys.argv[1:] == ['--host-check']:
            return host_checks()
        elif sys.argv[1:] == ['--recovery-check']:
            import collector_recording_recovery as recovery
            recovery.DIRECTORY = PRIVATE / 'recovery'
            print(recovery.run())
        else:
            return make_trial().main()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
