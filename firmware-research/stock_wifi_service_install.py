"""Fixed candidate/restore adapter; offline unless an explicit action is selected.

Reuses the sealed sector5/23 installer in isolated namespaces. It adds no
arbitrary-image, operator-PIN, radio-ROM, movement or automatic-retry path.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import collector_settings_snapshot_trial as legacy
import prepare_stock_wifi_service as patch
from stock_wifi_service_probe import APP_PRIVATE, PYTHON, ReadOnlyJobs
from app.server.native_lease import NativeOperationGate


ROOT = patch.original.ROOT
PRIVATE = ROOT/'private/stock-wifi-service-20261113'
PLAN = PRIVATE/'installation-plan.json'
PLAN_DIGEST = PRIVATE/'installation-plan.sha256'
BASE_SHA = patch.original.BASE_SHA
DIAG_SHA = '35b0e7e08f3239ea411d6244addf29cb46d3aa1311fc5f342e2e05517abbc506'
SPECS = {
    'diagnostic': ('cxu-e4c0c962251d9814.bin', '309b7cbd1b476c66c518cc17df7e65cd3eb7d5c9ae004047eb7bcd45e78d423b', BASE_SHA, DIAG_SHA),
    'restore': ('cxu-1d87761c0b4277ce.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb', DIAG_SHA, BASE_SHA),
}
QUALIFICATIONS = ('docs/verification/stock-wifi-service-preparation-2026-11-12.json',
                  'docs/verification/stock-wifi-live-probe-2026-11-12.json',
                  'docs/verification/stock-wifi-install-adapter-2026-11-12.json')
EXTRA_SOURCES = ('stock_wifi_service_install.py', 'test_stock_wifi_service_install.py',
                 'continue_collector_capacity_trial.py', 'finish_collector_read_trial.py',
                 'collector_settings_snapshot_trial.py', 'collector_read_trial.py')
require, isolated = legacy.require, legacy.prior.old.isolated


def sha(raw):
    return sha256(raw).hexdigest()


def durable_claim(path, data):
    import os
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())


def adapter():
    reuse = isolated('collector_settings_snapshot_trial.py', '_stock_wifi_service_snapshot_adapter')
    reuse.PRIVATE, reuse.PLAN, reuse.DIAG_SHA, reuse.SPECS = PRIVATE, PLAN, DIAG_SHA, dict(SPECS)
    reuse.snapshot = SimpleNamespace(OUTPUT=PRIVATE/'packages')
    reuse.preparation = preparation
    policy = isolated('continue_collector_capacity_trial.py', '_stock_wifi_service_local_operator')
    policy.trial = SimpleNamespace(reuse_trial=lambda: reuse, isolated=isolated, sha=sha)
    policy.PLAN = PLAN
    runner = policy.adapter()

    def upload_claim():
        durable_claim(PRIVATE/'upload-attempt.json', {'plan_sha256': sha(PLAN.read_bytes()),
                      'scope': 'One fixed four-file Bluetooth delivery; no replay or installer activation.'})
    runner.admit_upload_attempt = upload_claim
    return runner


def seal_data():
    # Validate the unchanged historical implementation as a dependency. It does
    # not give physical credit to this new image or these new package names.
    legacy.prior.old.existing_qualification()
    proofs, qualified_sources = {}, {}
    for name in QUALIFICATIONS:
        path = ROOT.parent/name
        document = json.loads(path.read_text())
        for source, expected in document['source_sha256'].items():
            require(sha((ROOT.parent/source).read_bytes()) == expected, 'Qualified dependency changed: '+source)
            qualified_sources[source] = expected
        proofs[name] = sha(path.read_bytes())
    sources = set(legacy.SOURCES) | set(EXTRA_SOURCES)
    require(all('/' not in name and '\\' not in name and name not in ('.', '..') for name in sources),
            'Installer snapshots require fixed flat source names')
    for mode, (_, _, before, after) in SPECS.items():
        spec = adapter().bundle(mode)
        require(spec['before_sha'] == before and spec['after_sha'] == after, 'Fixed package/image direction differs')
    return {'status': 'STOCK_WIFI_SERVICE_INSTALL_PAIR_OFFLINE_SEALED_NOT_SIGNED_OR_EXECUTED',
            'sources': {name: sha((ROOT/name).read_bytes()) for name in sorted(sources)},
            'qualified_sources': qualified_sources, 'proofs': proofs, 'packages': SPECS,
            'baseline_sha256': BASE_SHA, 'diagnostic_sha256': DIAG_SHA, 'sectors': [5, 23],
            'minimum_battery_percent': 25, 'operator_pin_requests_sent': 0,
            'scope': 'Only this candidate and exact restore; new claims and shared native ownership. No Wi-Fi check or movement.'}


def preparation():
    raw = PLAN.read_bytes()
    require(sha(raw) == PLAN_DIGEST.read_text().strip(), 'Installation plan digest differs')
    require(json.loads(raw) == json.loads(json.dumps(seal_data())), 'Installation source/proof seal differs')


def live(action, mode):
    require(Path(sys.executable).resolve() == PYTHON.resolve(), 'Fixed BLE Python interpreter required')
    gate = NativeOperationGate(threading.Lock(), ReadOnlyJobs(APP_PRIVATE/'observations.sqlite3'), APP_PRIVATE/'native-activity.lock')
    with gate:
        preparation()
        durable_claim(PRIVATE/(action+'-'+mode+'-driver-attempt.json'),
                      {'plan_sha256': sha(PLAN.read_bytes()), 'action': action, 'mode': mode,
                       'scope': 'One explicit detached fixed-pair action; no resume or replay.'})
        runner = adapter()
        argv = ['--upload'] if action == 'upload' else ['--execute', '--mode', mode]
        return runner.main(argv+['--owner-ready', '--assembled-safe-space', '--pico-detached'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--seal', action='store_true')
    action.add_argument('--sign', action='store_true')
    action.add_argument('--upload', action='store_true')
    action.add_argument('--execute', choices=tuple(SPECS))
    for flag in ('owner-ready', 'assembled-safe-space', 'pico-detached'):
        parser.add_argument('--'+flag, action='store_true')
    args = parser.parse_args(argv)
    if args.seal:
        result = seal_data()
        with PLAN.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2)
        with PLAN_DIGEST.open('x', encoding='ascii') as stream:
            stream.write(sha(PLAN.read_bytes())+'\n')
        print(result['status'])
    elif args.sign:
        preparation()
        adapter().sign()
        print('FIXED_STOCK_WIFI_SERVICE_PAIR_SIGNED_NOT_UPLOADED')
    elif args.upload or args.execute:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Current owner readiness and detached safe-space setup required')
        return live('upload' if args.upload else 'execute', args.execute or 'diagnostic')
    else:
        for mode in SPECS:
            adapter().bundle(mode)
        print('OFFLINE_FIXED_STOCK_WIFI_SERVICE_PAIR_NO_HARDWARE_ACTION')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
