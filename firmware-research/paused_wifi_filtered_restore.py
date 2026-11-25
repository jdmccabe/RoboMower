"""Exact baseline restore with filtered startup logs and strict standby review.

The fixed signed payload, original install source seal, fresh native gates,
128-block checks and one-shot activation/retirement claims remain unchanged.
"""
import argparse
import json

import paused_wifi_service_install as install
import paused_wifi_standby_postcheck as standby
from capture_mow_start import FastLogSession

PLAN = install.PRIVATE/'filtered-restore-plan.json'
SOURCES = ('paused_wifi_filtered_restore.py','test_paused_wifi_filtered_restore.py')+standby.SOURCES


def adapter():
    runner = install.adapter()
    original = runner.make_kernel

    def make_kernel(record):
        kernel = original(record)
        kernel.config_cycle = standby
        observer = kernel.startup

        class FilteredStartupSession(observer.StartupSession):
            list_files = FastLogSession.list_files
            read_file = FastLogSession.read_file

        observer.StartupSession = FilteredStartupSession
        return kernel

    runner.make_kernel = make_kernel
    return runner


def plan_data():
    install.preparation()
    runner = adapter()
    kernel = runner.make_kernel({})
    kernel.require_diagnostic('detached')
    claim = json.loads(runner.claim('diagnostic').read_text())
    raw = (__import__('pathlib').Path(claim['run'])/'result.json').read_bytes()
    return dict(install_plan_sha256=install.sha(install.PLAN.read_bytes()),
                accepted_diagnostic_sha256=install.sha(raw),
                source_sha256={name:install.sha((install.ROOT/name).read_bytes()) for name in SOURCES},
                scope='Only the previously signed exact baseline restore; filtered startup reads and strict standby classification. No PIN/motion/gate waiver.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare',action='store_true')
    action.add_argument('--execute',action='store_true')
    for flag in ('owner-ready','assembled-safe-space','pico-detached'):parser.add_argument('--'+flag,action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        with PLAN.open('x') as stream:json.dump(plan_data(),stream,indent=2)
        print('OFFLINE_FIXED_FILTERED_RESTORE_PREPARED')
    elif args.execute:
        install.require(args.owner_ready and args.assembled_safe_space and args.pico_detached,'Existing detached safe-space authorization required')
        install.require(json.loads(PLAN.read_text()) == plan_data(),'Filtered restore source/witness seal differs')
        module = install.template()
        module.adapter = adapter
        original = module.preparation
        def preparation():
            original()
            install.require(json.loads(PLAN.read_text()) == plan_data(),'Filtered restore seal changed under lease')
        module.preparation = preparation
        return module.live('execute','restore')
    else:
        print('OFFLINE_FIXED_FILTERED_RESTORE_NO_HARDWARE_ACTION')
    return 0


if __name__ == '__main__':raise SystemExit(main())
