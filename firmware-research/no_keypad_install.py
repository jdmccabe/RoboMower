"""One fixed diagnostic/restore pair without operator PIN or a connected probe.

Reuses the sealed, accepted wireless worker implementation and signed bytes.
The owner has explicitly approved this assembled mower in a safe space with
motor motion permitted. No command here requests mowing or changes interlocks.
New claims belong only to this qualification; all earlier claims stay intact.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import shutil
import struct

from bleak.backends.device import BLEDevice
import no_keypad_startup as access
import verified_wireless_worker as accepted

package = accepted.package
ROOT = package.ROOT
PRIVATE = package.PRIVATE / 'no-keypad-write-restore-20261102'
PLAN = PRIVATE / 'qualification-plan.json'
PROOF = PRIVATE / 'adapter-offline-v1.txt'
SOURCES = tuple(sorted(set(accepted.SOURCES) | {
    'no_keypad_install.py', 'test_no_keypad_install.py',
    'no_keypad_startup.py', 'ble_pinless_transfer.py'}))
DETACHED = package.PRIVATE / 'detached-write-restore-qualification.json'
MODEL = ROOT / 'private/main-p21na-112-3-model.json'
require = package.require

# Only the existing service, read, keep-alive, exact-stage and restart paths.
# The inherited operator helper is also disabled below because its secret PIN
# path can bypass prepare_request(). No request arguments or secrets are logged.
ALLOWED = {(96, 0), (4698, 10), (4106, 20), (4586, 2), (4586, 6),
           (5000, 25), (4736, 1), (4674, 1), (4674, 2),
           (5826, 1), (4842, 1), (4842, 2), (4562, 0)}
ALLOWED |= {(5296, n) for n in (6, 7, 31, 38)}
ALLOWED |= {(4664, n) for n in (0, 8, 10, 11, 12, 15, 22)}
ALLOWED |= {(4826, n) for n in (0, 1, 2, 3, 4, 11, 12, 13)}


def claim(mode, probe_mode='detached'):
    require(mode in package.SPECS and probe_mode == 'detached',
            'Only this detached fixed-worker qualification is admitted')
    return PRIVATE / (mode + '-attempt.json')


def existing_qualification():
    # Invoke the unmodified original module, before constructing an isolated
    # adapter. It checks all original source/proof seals and attached witnesses.
    accepted.preparation()
    q = json.loads(DETACHED.read_text())
    require(q['status'] == 'DETACHED_SIGNED_WRITE_RESTORE_ACCEPTED'
            and q['baseline_sha256'] == package.BASE_SHA
            and q['owner_final_home_screen'] is True,
            'Accepted detached diagnostic and exact restore required')
    for name, digest in q['witnesses'].items():
        p = (package.PRIVATE / name).resolve(strict=True)
        require(p.is_relative_to(package.PRIVATE.resolve())
                and package.sha(p.read_bytes()) == digest,
                'Accepted detached witness changed: ' + name)


def seal_data():
    existing_qualification()
    proof = PROOF.read_text().replace('\r\n', '\n')
    require('Ran 8 tests' in proof and '\nOK\n' in proof and 'FAILED' not in proof,
            'Eight adapter admission/one-shot checks required')
    return dict(status='NO_KEYPAD_FIXED_PAIR_OFFLINE_READY',
                sources={n: package.sha((ROOT / n).read_bytes()) for n in SOURCES},
                proof_sha256=package.sha(PROOF.read_bytes()),
                detached_qualification_sha256=package.sha(DETACHED.read_bytes()),
                native_model_sha256=package.sha(MODEL.read_bytes()),
                baseline_sha256=package.BASE_SHA, diagnostic_sha256=package.DIAG_SHA,
                physical_setup='Owner authorizes assembled mower in safe space; wheel/blade motion permitted. Pico fully detached.',
                limits='Fixed qualified sectors6/23 only. One separate claim per diagnostic/restore. No PIN, motion command, automatic recovery, retry or altered worker bytes.')


def preparation():
    require(json.loads(PLAN.read_text()) == seal_data(), 'Adapter source/proof seal differs')


def isolated(filename, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def audit_request(request, record):
    if request[8] == 1 and len(request) >= 20 and request[10] == 0:
        operation = struct.unpack_from('<HH', request, 12)
        require(operation in ALLOWED, 'Outside PIN-free installation operations')
        counts = record.setdefault('outgoing_rpc_counts', {})
        key = '%s/%s' % operation
        counts[key] = counts.get(key, 0) + 1


def make_kernel(record):
    # Separate module globals let the existing implementation use new claims
    # without modifying the sealed original module or its historical evidence.
    kernel = isolated('verified_wireless_worker.py', 'no_keypad_fixed_kernel')
    observer = isolated('startup_no_pico.py', 'no_keypad_fixed_observer')

    class Guard:
        def prepare_request(self, request):
            audit_request(request, record)
            return super().prepare_request(request)

        async def request(self, *args, **kwargs):
            raise RuntimeError('Operator/PIN helper disabled for this qualification')

        async def check(self, *args, **kwargs):
            raise RuntimeError('Operator/PIN helper disabled for this qualification')

    kernel.PassiveSession = type('NoPinWorkerSession', (Guard, kernel.PassiveSession), {})
    observer.StartupSession = type('NoPinStartupSession', (Guard, observer.StartupSession), {})

    class KnownDevice:
        @staticmethod
        async def find_device_by_address(address, timeout=None):
            require(address == observer.ADDRESS, 'Only the verified public BLE address is allowed')
            return BLEDevice(address, 'AM440 iQ', None)

    kernel.BleakScanner = observer.BleakScanner = KnownDevice
    kernel.startup = observer
    kernel.claim = claim
    original_fresh = kernel.fresh_status
    original_activate = kernel.activate_once

    async def fresh_status(session, target_record):
        await original_fresh(session, target_record)
        await access.current(session, target_record)
        observer.admit(target_record['live_queries'])
        require(target_record['stopped_state'] == 2 and target_record['active_error'] == 0
                and target_record['driver_owner'] == 0 and target_record['pin_required'] == 0
                and target_record['power_mode'] == 1,
                'Stopped, PIN-off, error-free Main with no driver owner required')
        local = await access.getter(session, 4664, 12)
        trust = await access.getter(session, 4664, 8)
        require(local == trust == b'\0', 'This trial requires no local operator or safety-PIN trust')
        login = await session.service(4664, 0)
        require(login in (b'\0', b'\2'), 'Only public/service access is admitted')
        target_record.setdefault('no_keypad_state_checks', []).append(dict(
            utc=datetime.now(timezone.utc).isoformat(), local_operator=0,
            trusted_safety_pin=0, login_level=login[0], require_pin=0,
            battery_percent=target_record['live_queries'][2]['value']))

    async def activate_once(session, run, target_record, persist):
        require(target_record.get('owner_safe_space_confirmed') is True,
                'Owner safe-space confirmation required')
        require(target_record.get('operator_pin_requests_sent') == 0
                and not target_record.get('outgoing_rpc_counts', {}).get('4664/4')
                and target_record['no_keypad_state_checks'][-1]['login_level'] == 2,
                'Fresh service access without operator PIN required before staging')
        await original_activate(session, run, target_record, persist)

    def progress(*args, **kwargs):
        if args == ('ONE_WORKER_RESTART_SENT_ENTER_PIN_IF_REQUESTED',):
            args = ('ONE_WORKER_RESTART_SENT_DO_NOT_ENTER_PIN',)
        print(*args, **kwargs)

    kernel.fresh_status = fresh_status
    kernel.activate_once = activate_once
    kernel.print = progress
    return kernel


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seal', action='store_true')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--owner-ready', action='store_true')
    parser.add_argument('--assembled-safe-space', action='store_true')
    parser.add_argument('--pico-detached', action='store_true')
    parser.add_argument('--mode', choices=('diagnostic', 'restore'), default='diagnostic')
    args = parser.parse_args(argv)
    require(not (args.seal and args.execute), 'Sealing and execution are separate steps')
    if args.seal:
        data = seal_data()
        PRIVATE.mkdir(exist_ok=True)
        with PLAN.open('x') as out:
            json.dump(data, out, indent=2)
        print('NO_KEYPAD_FIXED_PAIR_SEALED_NOT_EXECUTED')
        return 0
    if not args.execute:
        existing_qualification()
        print('OFFLINE_NO_KEYPAD_FIXED_PAIR_NO_HARDWARE_ACCESS')
        return 0
    require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
            'Owner-confirmed stopped safe-space setup and detached Pico required')
    preparation()
    require(not claim(args.mode).exists(), 'Prior attempt must be reviewed; never replay')
    accepted.no_debugger()
    accepted.startup.pico_absent()
    record = dict(status='PREPARED_NO_KEYPAD_FIXED_WORKER', mode=args.mode,
                  preparation=json.loads(PLAN.read_text()), no_active_debugger=True,
                  probe_mode='detached', recovery_pico_present=False,
                  recovery_pico_inventory=[], usb_pico_absent=True, pico_signal_leads_detached=True,
                  owner_safe_space_confirmed=True, motor_isolation=False,
                  operator_pin_requests_sent=0, restart_transmission_begun=False,
                  scope='Owner-approved assembled safe space; same fixed6/23 signed diagnostic/restore, full128-block proofs, no PIN or Pico. No motion or safety-policy change.')
    kernel = make_kernel(record)
    if args.mode == 'restore':
        kernel.require_diagnostic('detached')
    spec = package.bundle(args.mode, signed=True)
    record.update(expected_before_sha256=spec['before_sha'], expected_after_sha256=spec['after_sha'])
    run = PRIVATE / (args.mode + '-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    snapshot = run / 'source-snapshot'
    snapshot.mkdir()
    for name in SOURCES:
        shutil.copy2(ROOT / name, snapshot / name)
    kernel.save(run / 'result.json', record)
    print('RUN_DIRECTORY=' + str(run), flush=True)
    code = asyncio.run(kernel.execute(run, spec, record))
    if code == 0:
        require(record['operator_pin_requests_sent'] == 0
                and not record.get('outgoing_rpc_counts', {}).get('4664/4')
                and len(record['no_keypad_state_checks']) >= 3,
                'PIN-free before/staging/after checks incomplete')
        record['no_keypad_installation_verified'] = True
        kernel.save(run / 'result.json', record)
    print(record['status'], flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
