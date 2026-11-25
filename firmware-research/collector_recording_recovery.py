"""Prepare and test the fixed three-sector emergency restore without a target."""
import json
import subprocess

import collector_read_recovery as previous
import prepare_collector_recording_workers as workers


ROOT, DIRECTORY = workers.ROOT, workers.patch.PRIVATE / 'recovery'
replace, sha = workers.base.replace_once, workers.base.sha
require = workers.patch.require


def controller():
    text = replace(previous.controller(), '{0 0x20000 0x40000 0x1A0000}',
                   '{0 0x20000 0x40000 0x20000 0x80000 0x160000}')
    require(text.count('{5 0x20000 23 0x1E0000}') == 2, 'Recovery geometry anchors differ')
    return (text.replace('{5 0x20000 23 0x1E0000}', '{5 0x20000 7 0x60000 23 0x1E0000}')
            .replace('5/23', '5/7/23').replace('two exact sector files', 'three exact sector files')
            .replace('$writes>2', '$writes>3'))


def mock():
    text = previous.mock_prefix().replace('s5 s23', 's5 s7 s23')
    text = replace(text, 'set state running; set s5 original; set s23 original',
                   'set state running; set s5 original; set s7 original; set s23 original')
    text = replace(text, 'in {5 23}', 'in {5 7 23}')
    return replace(text, 'if {$sector==5} { set s5 erased } else { set s23 erased }',
                   'switch -- $sector {5 {set s5 erased} 7 {set s7 erased} 23 {set s23 erased}}')


def fixtures():
    text = previous.fault_test().replace('s5 s23', 's5 s7 s23')
    text = text.replace('collector-read-recovery', 'collector-recording-recovery')
    text = text.replace('$s5 eq "original" && $s23 eq "original"',
                        '$s5 eq "original" && $s7 eq "original" && $s23 eq "original"')
    text = replace(text, '(05|23)', '(05|07|23)')
    text = replace(text, '$number eq "05" ? 5 : 23', '$number eq "05" ? 5 : ($number eq "07" ? 7 : 23)')
    text = replace(text, '($sector==23 && $offset==0x1E0000)',
                   '($sector==7 && $offset==0x60000) || ($sector==23 && $offset==0x1E0000)')
    text = replace(text, 'if {$sector==5} {set s5 original} else {set s23 original}',
                   'switch -- $sector {5 {set s5 original} 7 {set s7 original} 23 {set s23 original}}')
    text = replace(text, '"$s5-$s23.bin"', '"$s5-$s7-$s23.bin"')
    text = replace(text, '{134348800 136183808}', '{134348800 134610944 136183808}')
    text = replace(text, 'set number 05;if {$address==0x081E0000} {set number 23}',
                   'set number 05;if {$address==0x08060000} {set number 07};if {$address==0x081E0000} {set number 23}')
    text = replace(text, 'set s5 candidate;set s23 candidate', 'set s5 candidate;set s7 candidate;set s23 candidate')
    text = replace(text, '{set s5 erased;set s23 original}', '{set s5 original;set s7 erased;set s23 original}')
    text = replace(text, '{set s5 original;set s23 original}', '{set s5 original;set s7 original;set s23 original}')
    return replace(text, '$erases eq "5" && $writes eq "5"', '$erases eq "7" && $writes eq "7"')


def run():
    from wireless_verifier_host import probe

    baseline = workers.patch.original.BASELINE.read_bytes()
    candidate = workers.patch.build(baseline, workers.patch.recovery.prior_records())
    DIRECTORY.mkdir(parents=True)
    (DIRECTORY / 'baseline-full.bin').write_bytes(baseline)
    for sector, offset in workers.SECTORS:
        (DIRECTORY / f'baseline-sector-{sector:02d}.bin').write_bytes(baseline[offset:offset + 0x20000])
    for name, contents in (('mock', mock()), ('test', fixtures()), ('', controller())):
        suffix = '-' + name if name else ''
        (DIRECTORY / f'collector-recording-recovery{suffix}.tcl').write_text(contents)
    folder = DIRECTORY / 'fixtures'
    folder.mkdir()
    for states in (('candidate',) * 3, ('original', 'erased', 'original'),
                   ('candidate', 'candidate', 'erased'), ('original',) * 3):
        image = bytearray(baseline)
        for (_, offset), state in zip(workers.SECTORS, states):
            if state != 'original':
                image[offset:offset + 0x20000] = (candidate[offset:offset + 0x20000] if state == 'candidate'
                                                 else b'\xff' * 0x20000)
        (folder / ('-'.join(states) + '.bin')).write_bytes(image)
    outside = bytearray(baseline)
    outside[0x40000] ^= 1
    (folder / 'outside-bad.bin').write_bytes(outside)
    (folder / 'bad-sector.bin').write_bytes(bytes(0x20000))
    hashes = {p.relative_to(DIRECTORY).as_posix(): sha(p.read_bytes()) for p in DIRECTORY.rglob('*') if p.is_file()}
    command = [str(probe.EXE), '-s', str(DIRECTORY), '-s', str(ROOT), '-c', 'noinit',
               '-c', f'set recovery_test_root {probe.tcl_path(DIRECTORY)}; set recovery_artifacts {probe.tcl_path(DIRECTORY)}',
               '-f', str(DIRECTORY / 'collector-recording-recovery-test.tcl')]
    native = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=60)
    output = native.stdout + native.stderr
    (DIRECTORY / 'openocd.log').write_bytes(output)
    cases = output.count(b'OFFLINE_RAM_RECOVERY_PASS ')
    passed = native.returncode == 0 and cases == 15 and b'OFFLINE_RAM_RECOVERY_TESTS_PASSED_15' in output
    result = dict(status='THREE_SECTOR_RECOVERY_VERIFIED_OFFLINE' if passed else 'THREE_SECTOR_RECOVERY_TEST_FAILED',
                  cases=cases, hardware_access=False, baseline_sha256=sha(baseline), candidate_sha256=sha(candidate),
                  log_sha256=sha(output), fixture_sha256=hashes)
    (DIRECTORY / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    if not passed:
        print(output.decode(errors='replace')[-2200:])
    require(passed, 'Exact three-sector recovery offline checks failed')
    return result['status']


if __name__ == '__main__':
    print(run())
