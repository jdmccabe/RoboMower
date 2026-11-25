"""Exact four-byte diagnostic pair with the qualified filtered log reader.

Separate source seal; unchanged image/signature/power/identity/one-shot gates.
Both startup baselines and postchecks list only the native log prefix.
"""
import argparse
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import fota_flag_snapshot_install as install
from capture_mow_start import FastLogSession

PLAN = install.PRIVATE/'filtered-install-plan-v2.json'
SOURCES = ('fota_flag_filtered_install.py','test_fota_flag_filtered_install.py',
           'capture_mow_start.py','test_mow_log_capture.py')
standby = SimpleNamespace(classify=install.startup_review.classify,accepted=install.startup_review.accepted)


def adapter():
    runner = install.adapter()
    previous = runner.make_kernel

    def make_kernel(record):
        kernel = previous(record)
        kernel.config_cycle = standby
        observer = kernel.startup

        class FilteredStartupSession(observer.StartupSession):
            list_files, read_file = FastLogSession.list_files, FastLogSession.read_file

        class FilteredPassiveSession(kernel.PassiveSession):
            list_files, read_file = FastLogSession.list_files, FastLogSession.read_file

        observer.StartupSession = FilteredStartupSession
        kernel.PassiveSession = FilteredPassiveSession
        return kernel

    runner.make_kernel = make_kernel
    return runner


def plan_data():
    install.preparation()
    raw = (install.PRIVATE/'filtered-install-checks.txt').read_bytes()
    text = raw.decode().replace('\r\n','\n')
    install.require('Ran 4 tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                    'Four exact filtered-adapter checks required')
    public = install.ROOT.parent/'docs/verification/paused-wifi-live-cycle-2026-11-14.json'
    evidence = json.loads(public.read_text())
    key = 'firmware-research/capture_mow_start.py'
    install.require(evidence['source_sha256'][key]==install.sha((install.ROOT/'capture_mow_start.py').read_bytes()),
                    'Previously qualified filtered reader differs')
    return dict(status='FIXED_FOUR_BYTE_PAIR_FILTERED_LOG_ADAPTER',
                original_install_plan_sha256=install.sha(install.PLAN.read_bytes()),
                source_sha256={n:install.sha((install.ROOT/n).read_bytes()) for n in SOURCES},
                checks_sha256=install.sha(raw),prior_filter_live_proof_sha256=install.sha(public.read_bytes()),
                scope='Unchanged exact diagnostic/restore pair and fresh native gates. Filtered log reads before and after boot; original PIN/motion restrictions and claims retained.')


def prepared():
    install.require(json.loads(PLAN.read_text())==plan_data(), 'Filtered install source/proof seal differs')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--prepare',action='store_true')
    actions.add_argument('--execute',choices=tuple(install.SPECS))
    args = parser.parse_args(argv)
    if args.prepare:
        result = plan_data()
        with PLAN.open('x') as stream:json.dump(result,stream,indent=2)
        print('OFFLINE_EXACT_PAIR_FILTERED_INSTALL_SEALED')
    elif args.execute:
        install.require(Path(sys.executable).resolve()==install.PYTHON.resolve(), 'Fixed BLE interpreter required')
        with install.NativeOperationGate(threading.Lock(),install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),install.APP_PRIVATE/'native-activity.lock'):
            prepared()
            install.frozen.frozen.durable_claim(install.PRIVATE/('filtered-'+args.execute+'-driver-attempt.json'),
                                                {'filtered_plan_sha256':install.sha(PLAN.read_bytes())})
            runner = adapter()
            runner.preparation = prepared
            return runner.trial(args.execute)
    else:print('OFFLINE_EXACT_PAIR_FILTERED_INSTALL_NO_ACTION')
    return 0


if __name__=='__main__':raise SystemExit(main())
