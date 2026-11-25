"""Offline by default; capture only24 SPI-header bytes before payload execution.

The fixed native controller uses hardware breakpoints and RAM boot flags. It
never calls erase/program/staging functions. A failure holds for inspection.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import subprocess

import first_write_host as proven
import owner_auth_host as owner

BASE = Path(__file__).resolve().parent
ROOT = BASE / 'private/owner-updater-20261024'
SCRIPT = BASE / '440iq_spi_header_capture.tcl'
SOURCES = ('spi_header_capture_host.py', '440iq_spi_header_capture.tcl',
           'test_spi_header_capture.py', 'test_spi_header_capture.tcl', 'run_spi_header_offline_tests.py')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def describe_header(data, read_ok):
    if len(data) != 24:
        raise ValueError('Exact24-byte header capture required')
    result = {'header_hex': data.hex(), 'header_sha256': hashlib.sha256(data).hexdigest(),
              'native_spi_read_success': read_ok}
    if not read_ok:
        result['classification'] = 'READ_FAILED_CONTENTS_UNKNOWN'
    elif data == b'\xff' * 24:
        result['classification'] = 'ERASED_HEADER_NO_VALID_STAGED_INSTALLER'
    else:
        fmt, size, checksum, flags, offset, header_sum = struct.unpack('<6I', data)
        result.update(classification='NON_ERASED_HEADER_PRESERVE_BEFORE_OVERWRITE',
            format=fmt, declared_bytes=size, payload_byte_sum=checksum, flags=flags, data_offset=offset,
            header_byte_sum=header_sum,
            native_length_and_checksum_accept=0 < size <= 0x100000 and sum(data[:20]) == header_sum)
    return result


def validate_preparation():
    owner.validate_preparation()
    plan = json.loads((ROOT / 'header-capture-plan.json').read_text())
    if plan.get('mode') != 'read-only-native-spi-header-v1' or set(plan['sources']) != set(SOURCES):
        raise ValueError('Wrong header-capture preparation')
    for name, expected in plan['sources'].items():
        if sha(BASE / name) != expected:
            raise ValueError('Prepared header source changed: ' + name)
    installed = json.loads((ROOT / 'live-20261025T014246308645Z-install/result.json').read_text())
    if (not installed.get('owner_screen_normal') or installed.get('native_exit_code') != 0
            or installed.get('verified_readbacks', {}).get('candidate-after-boot.bin') != owner.CANDIDATE_SHA):
        raise ValueError('Accepted current owner-auth image required')
    trace = ROOT / 'watchdog-trace-20261025T024224916364Z'
    proof = json.loads((trace / 'result.json').read_text())
    if (proof.get('status') != 'NATIVE_WATCHDOG_SELF_TEST_STARTUP_CONFIRMED_NORMAL_APP_RESTORED'
            or proof.get('native_exit_code') != 0 or not proof.get('debug_settings_restored')
            or proof.get('installer_access') is not False
            or sha(trace / 'openocd.log') != proof.get('log_sha256')):
        raise ValueError('Accepted native startup self-test trace required')
    return plan


def command(run):
    return [str(proven.EXE), '-s', str(proven.TOOL / 'openocd/scripts'), '-s', str(BASE),
            '-f', str(proven.CFG), '-f', str(SCRIPT), '-c',
            f'init; mower_spi_header_capture {proven.tcl_path(run)}; shutdown']


def verify(run, log):
    lines = log.splitlines()
    required = ('HEADER_CAPTURE_HARDWARE_BREAKPOINT_PROVEN', 'HEADER_CAPTURE_BYTES_SAVED_BEFORE_PAYLOAD',
        'HEADER_CAPTURE_NORMAL_APPLICATION_RESUMED', 'HEADER_CAPTURE_DEBUG_SETTINGS_RESTORED',
        'HEADER_CAPTURE_OPERATION_COMPLETE')
    if any(lines.count(marker) != 1 for marker in required) or 'HEADER_CAPTURE_STOPPED_KEEP_POWER_AND_PICO_CONNECTED' in log:
        raise ValueError('Read-only capture completion/cleanup not established')
    flags = [x for x in lines if x.startswith('HEADER_CAPTURE_SPI_READ_RESULT_')]
    if len(flags) != 1 or flags[0] not in ('HEADER_CAPTURE_SPI_READ_RESULT_0', 'HEADER_CAPTURE_SPI_READ_RESULT_1'):
        raise ValueError('Native SPI read result missing or ambiguous')
    return describe_header((Path(run) / 'spi-header.bin').read_bytes(), flags[0].endswith('_1'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true'); parser.add_argument('--owner-ready', action='store_true')
    args = parser.parse_args(argv)
    plan = validate_preparation()
    if not args.execute:
        print('OFFLINE_SPI_HEADER_PREPARATION_VERIFIED_NO_USB_OR_MOWER_ACCESS')
        return 0
    if not args.owner_ready:
        raise ValueError('Owner physical readiness required')
    inventory = proven.probe_inventory(); validate_preparation()
    run = ROOT / ('header-live-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    record = {'status':'STARTING_READ_ONLY_HEADER_CAPTURE','preparation':plan,'usb_inventory':inventory}
    def save(): (run / 'result.json').write_text(json.dumps(record, indent=2))
    save(); print('RUN_DIRECTORY=' + str(run), flush=True)
    with (run / 'openocd.log').open('wb') as output:
        process = subprocess.Popen(command(run), cwd=BASE, stdout=output, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
        record.update(status='RUNNING_KEEP_POWER_AND_PICO_CONNECTED',openocd_pid=process.pid); save()
        code = process.wait()  # No forced termination/retry.
    record.update(native_exit_code=code,log_sha256=sha(run / 'openocd.log'))
    try:
        if code: raise ValueError('Native capture failed; inspect before recovery')
        record['header'] = verify(run, (run / 'openocd.log').read_text(errors='replace'))
        record.update(status='HEADER_CAPTURED_NORMAL_APP_RESUMED',
            limits='Header only; no complete SPI/payload backup or physical installer execution. No erase/program/staging command.')
        save(); print(record['status'],flush=True); return 0
    except Exception as error:
        record.update(status='STOPPED_REVIEW_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED',error=str(error))
        save(); print(record['status'] + ': ' + str(error),flush=True); return 1


if __name__ == '__main__':
    raise SystemExit(main())
