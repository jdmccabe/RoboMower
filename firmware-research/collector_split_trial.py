"""One finite two-file trial, exact settings rollback and exact firmware restore."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace

import collector_recording_trial as original
import collector_split_capture as capture
import collector_twelve_sample_trial as twelve
import prepare_collector_split as split


PRIVATE = twelve.PRIVATE.with_name('collector-split-20261106')
OUTPUT, PLAN = PRIVATE / 'packages', PRIVATE / 'trial-plan.json'
IMAGE = 'e095d36736597ec3c7c4af2d9ad27ab9c5d62574e599d0c39d9868d60725da87'
SPECS = {
    'diagnostic': ('cxu-c74e39bb51446dcc.bin', '117ab7cf9f1377c7a2692ff6a1631a6c940d408507d8345e9d67b6a8ecdb5d7f',
                   original.BASE, IMAGE),
    'restore': ('cxu-dfe0d6227aa28aa2.bin', '792d5795bdf6bf075c172477070eea37380d8aad2e0cfeaa0969841f8f08a8ad',
                IMAGE, original.BASE),
}
require, sha = original.require, original.sha


@contextmanager
def split_builder():
    patch = original.patch
    build = patch.build
    patch.build = lambda baseline, records: split.build(build(baseline, records))
    try:
        yield
    finally:
        patch.build = build


def prepare():
    workers = original.workers
    previous_output, previous_package = workers.OUTPUT, workers.package

    def named(baseline, candidate, mode):
        raw, meta, before, target = previous_package(baseline, candidate, mode)
        meta['payload_filename'] = 'cxu-' + sha(b'collector-split/' + mode.encode() + raw)[:16] + '.bin'
        return raw, meta, before, target

    workers.OUTPUT, workers.package = OUTPUT, named
    try:
        with split_builder():
            return workers.prepare()
    finally:
        workers.OUTPUT, workers.package = previous_output, previous_package


def previous_restore():
    with twelve.profile_values(twelve.REVISED):
        trial = twelve.make_trial()
        runner = trial.adapter()
        run = Path(json.loads(runner.claim('restore').read_text())['run']).resolve(strict=True)
        require(run.is_relative_to(twelve.PRIVATE.resolve()), 'Prior owned restore path differs')
        raw = (run / 'result.json').read_bytes()
        public = json.loads((original.ROOT.parent / 'docs/verification/native-collector-recording-2026-11-05.json').read_text())
        require(sha(raw) == 'f0fe0f6c562dfe8ecbc0840b133f8cb3c646bd67039e86c4bc75c1f29aa7bbae',
                'Prior exact baseline restore receipt differs')
        result = json.loads(raw)
        spec = runner.make_kernel(result).owned(run, result)
        require(spec['after_sha'] == original.BASE and result['final_login_level'] == '00'
                and result['stage_retirement_acknowledged'] and result['full_image_verified_by_block_fingerprints'],
                'Prior exact baseline and retired stage required')
        require(public['corrected']['live']['restore']['result_sha256'] == sha(raw), 'Prior public proof differs')
        return sha(raw)


def make_trial():
    manifest = json.loads((OUTPUT / 'manifest.json').read_bytes())
    prepared = {mode: (row['payload_filename'], row['sha256'], row['expected_before_sha256'], row['target_sha256'])
                for mode, row in manifest.items()}
    require(prepared == SPECS, 'Exact split image and restore packages required')
    trial = original.isolated('collector_recording_trial.py', 'owned_split_recording_trial')
    trial.PRIVATE, trial.PLAN, trial.IMAGE, trial.SPECS = PRIVATE, PLAN, IMAGE, SPECS
    workers = original.workers
    trial.workers = SimpleNamespace(OUTPUT=OUTPUT, SIZE=workers.SIZE, SECTORS=workers.SECTORS,
                                    outside=workers.outside, compact_body=workers.compact_body)
    trial.previous_restore, trial.capture = previous_restore, capture
    trial.SOURCES = tuple(sorted(set(twelve.make_trial().SOURCES) | {
        'prepare_collector_split.py', 'collector_split_capture.py', 'collector_split_trial.py',
        'test_collector_split_trial.py', 'test_collector_flush_boundary.py',
    }))
    check = trial.seal

    def seal():
        value = check()
        report = (PRIVATE / 'split.txt').read_bytes()
        require(b'Ran 5 tests' in report and report.replace(b'\r\n', b'\n').endswith(b'OK\n'),
                'Passing split policy, dispatch, timing and prior-log preservation proof required')
        value.update(status='TWO_FILE_RECORDING_OFFLINE_QUALIFIED', split_proof_sha256=sha(report),
                     required_samples=capture.SAMPLES, native_repeat_cycles=capture.SAMPLES + 1,
                     pc_disconnect_seconds=capture.GAP_SECONDS,
                     scope='Stationary channel 8. One Start and Flush, finite two-file readback, exact rollback and restore.')
        return value

    trial.seal = seal
    return trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    for name in ('prepare', 'seal', 'sign', 'run'):
        actions.add_argument('--' + name, action='store_true')
    flags = ('owner-ready', 'assembled-safe-space', 'pico-detached')
    for flag in flags:
        parser.add_argument('--' + flag, action='store_true')
    args = parser.parse_args()
    with twelve.profile_values(capture.PROFILE_VALUES):
        if args.prepare:
            print(json.dumps(prepare(), indent=2))
            return 0
        trial = make_trial()
        if args.seal:
            data = trial.seal()
            with PLAN.open('x') as stream:
                json.dump(data, stream, indent=2)
            print(data['status'])
        elif args.sign:
            trial.adapter().sign()
            print('BOTH_SPLIT_WORKERS_SIGNED_NOT_UPLOADED')
        elif args.run:
            require(all(getattr(args, flag.replace('-', '_')) for flag in flags),
                    'Current owner-authorized stopped setup and detached Pico required')
            trial.preparation()
            runner = trial.adapter()
            settings = trial.settings_trial(runner)
            ready = ['--' + flag for flag in flags]
            for step in (['--upload'], ['--execute', '--mode', 'diagnostic']):
                if runner.main(step + ready):
                    return 1
            if settings.run_phase('apply', runner):
                return 1
            records = trial.patch.recovery.prior_records()
            result = trial.run_acquisition(runner, settings, records)
            require(trial.ready_for_cleanup(result), 'Preserve incomplete capture for review before rollback')
            if settings.run_phase('rollback', runner):
                return 1
            settings.verify_phase('rollback', records)
            if runner.main(['--execute', '--mode', 'restore'] + ready):
                return 1
            return 0 if result['status'] == capture.COMPLETE else 2
        else:
            for mode in SPECS:
                trial.bundle(mode)
            print('OFFLINE_SPLIT_PAIR_VALIDATED_NO_MOWER_ACCESS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
