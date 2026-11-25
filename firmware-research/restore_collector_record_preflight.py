"""Restore firmware after the rejected first write and verified padding-only drift."""
import argparse
import json

import collector_record_trial as trial


WITNESSES = {
    'apply': ('apply-record-20261106T015003155322Z/result.json',
              '1e211c41946d390c824e02200febe29479529c1a5d98a191b900bfd8e8550f78'),
    'rollback': ('rollback-record-20261106T015108633278Z/result.json',
                 '3df0c5b6c1a474e58046d99962ac8e249bb3065047efd91c0995c1890e4e066c'),
    'capture': ('recovery-observation-20261106T015522660823Z/result.json',
                'd2c993b49a6016036ac9f25a12fc25132e0baf5a3301b3343cab87943fc529bc'),
    'padding': ('record-padding-native.json', 'f07b3c32eb89979309cf77b2ab1ab53f5ebbbb1d1413463960feb5076ec7242d'),
}
REVIEW = trial.PRIVATE / 'padding-restore-review.json'


def fields(record):
    trial.require(len(record) == 84, 'Exact native channel record width required')
    # Native loader reads byte 0 and bytes 4–82. Keep the unobserved byte 83
    # in this comparison and exclude only the padding that drifted live.
    return record[:1] + record[4:]


def reviewed():
    trial.preparation()
    runner = trial.adapter()
    runner.upload_proof()
    runner.make_kernel({}).require_diagnostic('detached')
    witness = {}
    for label, (name, digest) in WITNESSES.items():
        raw = (trial.PRIVATE / name).read_bytes()
        trial.require(trial.sha(raw) == digest, 'Original receipt differs: ' + label)
        witness[label] = json.loads(raw)
    apply, rollback, capture, padding = (witness[name] for name in WITNESSES)
    original = trial.patch.prior_records()
    originals = [dict(index=i, sha256=trial.sha(value), matches=True) for i, value in enumerate(original)]
    trial.require(apply['mutation_transmission_begun'] is True and not apply.get('mutation_acknowledged')
                  and not apply.get('restart_transmission_begun') and apply['before_records'] == originals
                  and apply['error'] == 'RuntimeError: Native mutation refused or malformed', 'Unexpected first stop')
    trial.require(rollback['already_original_before_recovery'] is True and not rollback.get('mutation_transmission_begun')
                  and rollback['before_records'] == rollback['cache_after_records'] == originals
                  and rollback['restart_frame_transmitted'] is True and rollback['stable_version_checks'] >= 12
                  and len(rollback['main_startup_markers']) == 1 and rollback['final_login_level'] == 0
                  and rollback['error'] == 'RuntimeError: Cached record differs at index 0', 'Unexpected recovery stop')
    trial.require(padding['status'] == 'NATIVE_RECORD_PADDING_IGNORED_ON_LOAD_AND_COPIED_FROM_STACK_ON_SAVE'
                  and padding['differing_offsets'] == [1, 2, 3] and padding['loaded_runtime_contexts_identical'] == 10,
                  'Native padding evidence differs')
    trial.require(capture['status'] == 'EXACT_CACHED_SETTINGS_TWO_MATCHING_READ_SWEEPS'
                  and capture['failed_rollback_sha256'] == WITNESSES['rollback'][1]
                  and capture['collector_before'] == capture['collector_after'] and capture['final_login_level'] == 0
                  and len(capture['settings_reads']) == 72 and len(capture['records']) == 12,
                  'Complete owned recovery read required')
    values = [bytes.fromhex(row['bytes_hex']) for row in capture['records']]
    for i, row in enumerate(capture['records']):
        trial.require(row['index'] == i and row['sha256'] == trial.sha(values[i])
                      and fields(values[i]) == fields(original[i]), 'Collector settings differ outside padding')
    trial.require(values[8][0] == 0, 'Original channel 8 unused flag required')
    spec = runner.bundle('diagnostic', signed=True)
    kernel = runner.make_kernel({})
    for blocks in (rollback['after_blocks'], capture['diagnostic_blocks']):
        kernel.verifier.check_blocks(blocks, spec['target'])
    return dict(status='ALL_ORIGINAL_RECORD_FIELDS_VERIFIED_AFTER_ORDINARY_RESTART',
                witness_sha256={key: digest for key, (_, digest) in WITNESSES.items()},
                ignored_padding=[1, 2, 3], records=12, slot8_unused=True,
                rollback_write_sent=False, diagnostic_sha256=spec['after_sha'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    for flag in ('owner-ready', 'assembled-safe-space', 'pico-detached'):
        parser.add_argument('--' + flag, action='store_true')
    args = parser.parse_args()
    proof = reviewed()
    if not args.execute:
        print(proof['status'])
        return 0
    trial.require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                  'Current owner STOP, safe-space and detached Pico required')
    with REVIEW.open('x') as stream:
        json.dump(proof, stream, indent=2)
    return trial.adapter().trial('restore')


if __name__ == '__main__':
    raise SystemExit(main())
