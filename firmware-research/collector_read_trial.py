"""One new fixed collector-read diagnostic/restore pair; offline by default.

New sector geometry has its own qualification, source seals and attempt claims.
Existing accepted workers, modules and claims are not modified or requalified.
No collector setting, recording trigger, endpoint, operator PIN or motion
command is admitted. Package delivery uses Bluetooth, not a new Wi-Fi service.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import struct
from types import SimpleNamespace

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

import prepare_collector_diagnostics as patch
import prepare_collector_read_workers as workers
import no_keypad_install as old
import no_keypad_startup as access
import ble_package_delivery as delivery
from ble_service_read import service_key
from ble_pinless_transfer import file_job
from ble_status import READ, frame

ROOT = patch.ROOT
PRIVATE = workers.OUTPUT.parent
PLAN = PRIVATE / 'trial-plan-v5.json'
MIN_BATTERY = 25  # Explicit owner instruction; checked again before staging.
KEY_DIRECTORY = ROOT / 'private/owner-updater-20261024/owner-key'
DIAG_SHA = '4b0a7be3b990f2a3fe9df521227c14e17976706793e2bda6deb337df3adf1d05'
SPECS = {
    'diagnostic': ('cxu-aa8af0003475db46.bin', 'aa8af0003475db46288dc2a0ec880b6bb53aeb099053290b3ef6202caba0e484', patch.BASE_SHA, DIAG_SHA),
    'restore': ('cxu-9816d3946af63899.bin', '9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb', DIAG_SHA, patch.BASE_SHA),
}
NEW_SOURCES = ('prepare_collector_diagnostics.py', 'test_collector_diagnostics.py',
               'prepare_collector_read_workers.py', 'test_collector_read_workers.py',
               'collector_read_recovery.py', 'collector_read_trial.py', 'test_collector_read_trial.py',
               'read_collector_management.py', 'test_read_collector_management.py', 'decode_collector_capture.py')
PROOFS = ('policy-native-final.json', 'policy-native-final.txt', 'worker-native-v2.json', 'worker-native-v2.txt',
          'recovery/preparation.json', 'recovery/result.json', 'recovery/openocd.log',
          'packages/manifest.json', 'trial-host-checks.txt', 'management-reader-checks.txt',
          'preflight-stop-review.json', 'preflight-rejection/upload-result.json',
          'preflight-rejection/original-trial-source.py', 'preflight-rejection/original-trial-plan.json',
          'owner-power-limit.json', 'power-preflight-stop-review.json',
          'power-preflight-rejection/upload-result.json', 'power-preflight-rejection/original-trial-source.py',
          'power-preflight-rejection/original-trial-plan.json',
          'parked-preflight-stop-review.json', 'parked-preflight-rejection/upload-result.json',
          'parked-preflight-rejection/original-trial-source.py', 'parked-preflight-rejection/original-trial-plan.json',
          'trial-host-v5-normal-checks.txt')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, record):
    path.write_text(json.dumps(record, indent=2) + '\n')


def bundle(mode, signed=False):
    require(mode in SPECS, 'Only this exact collector diagnostic/restore pair is admitted')
    name, payload_sha, before_sha, after_sha = SPECS[mode]
    directory = workers.OUTPUT / mode
    payload = (directory / name).read_bytes()
    before = (directory / 'expected-before.bin').read_bytes()
    target = (directory / 'target-full.bin').read_bytes()
    require(len(payload) == 266240 and sha(payload) == payload_sha, 'Fixed worker bytes differ')
    require(len(before) == len(target) == 0x200000 and sha(before) == before_sha and sha(target) == after_sha,
            'Fixed before/after images differ')
    require(payload[0x1000:] == target[0x20000:0x40000] + target[0x1E0000:], 'New afterimage geometry differs')
    contents = {name: payload}
    if signed:
        public = (KEY_DIRECTORY / 'owner-public-key.der').read_bytes()
        require(sha(public) == old.package.PUBLIC_SHA, 'Owner public identity changed')
        signature = (directory / name).with_suffix('.sig').read_bytes()
        require(len(signature) == 256, 'RSA2048 signature required')
        serialization.load_der_public_key(public).verify(signature, payload, padding.PKCS1v15(), hashes.SHA256())
        contents[Path(name).with_suffix('.sig').name] = signature
    first = struct.pack('<5I', 1, len(payload), sum(payload) & 0xFFFFFFFF, 0, 24)
    return dict(mode=mode, name=name, payload=payload, files=contents, before=before, target=target,
                before_sha=before_sha, after_sha=after_sha, header=first + struct.pack('<I', sum(first)))


def qualification():
    # Validate the old implementation's evidence without claiming it validates
    # this patch/geometry. New native proofs below are mandatory and independent.
    old.existing_qualification()
    checks = ((PRIVATE / 'policy-native-final.json', 9), (PRIVATE / 'worker-native-v2.json', 8))
    for path, count in checks:
        item = json.loads(path.read_text())
        log_path = path.with_suffix('.txt')
        require(item['exit_code'] == 0 and item['log_sha256'] == sha(log_path.read_bytes()), 'New native test evidence differs')
        text = log_path.read_text().replace('\r\n', '\n')
        require(f'Ran {count} tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'New native tests incomplete')
        for name, expected in item['sources'].items():
            require(sha((ROOT / name).read_bytes()) == expected, 'New native source changed: ' + name)
    recovery = json.loads((PRIVATE / 'recovery/result.json').read_text())
    require(recovery['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED' and recovery['cases'] == 15
            and recovery['hardware_access'] is False and recovery['native_exit_code'] == 0
            and recovery['log_sha256'] == sha((PRIVATE / 'recovery/openocd.log').read_bytes())
            and recovery['preparation_sha256'] == sha((PRIVATE / 'recovery/preparation.json').read_bytes()),
            'Matching new-geometry recovery qualification required')
    prep = json.loads((PRIVATE / 'recovery/preparation.json').read_text())
    for name, expected in prep['sources'].items():
        require(sha((ROOT / name).read_bytes()) == expected, 'Recovery source changed: ' + name)
    for name, expected in prep['generated'].items():
        require(sha((PRIVATE / 'recovery' / name).read_bytes()) == expected, 'Recovery artifact changed: ' + name)
    host_log = (PRIVATE / 'trial-host-v5-normal-checks.txt').read_text().replace('\r\n', '\n')
    require('Ran 11 tests' in host_log and '\nOK\n' in host_log and 'FAILED' not in host_log, 'New host checks incomplete')
    reader_log = (PRIVATE / 'management-reader-checks.txt').read_text().replace('\r\n', '\n')
    require('Ran 3 tests' in reader_log and '\nOK\n' in reader_log and 'FAILED' not in reader_log,
            'Fixed management-reader checks incomplete')
    for mode in SPECS:
        bundle(mode)


def seal_data():
    qualification()
    names = sorted(set(old.SOURCES) | set(NEW_SOURCES) | {'ble_package_delivery.py', 'verified_worker_upload.py'})
    return dict(status='COLLECTOR_READ_FIXED_5_23_OFFLINE_QUALIFIED_NOT_EXECUTED',
                sources={n: sha((ROOT / n).read_bytes()) for n in names},
                proofs={n: sha((PRIVATE / n).read_bytes()) for n in PROOFS},
                baseline_sha256=patch.BASE_SHA, diagnostic_sha256=DIAG_SHA,
                sectors=[5, 23], operator_pin_requests_sent=0, minimum_battery_percent=MIN_BATTERY,
                scope='Authenticated status reads only. Exact new diagnostic and exact restore; new one-shot claims. No acquisition or settings.',
                limits='First physical test of these bytes and sectors. Existing detached physical tests apply only to their old bytes/geometry. Failed wireless recovery could require reopening for the prepared Pico restore.')


def preparation():
    require(json.loads(PLAN.read_text()) == seal_data(), 'New source/proof seal differs')


def sign():
    preparation()
    from owner_update_key import sign as owner_sign
    require(sha((KEY_DIRECTORY / 'owner-public-key.der').read_bytes()) == old.package.PUBLIC_SHA,
            'Exact installed owner public key required')
    signatures = {}
    for mode in SPECS:
        spec = bundle(mode)
        signatures[mode] = owner_sign(KEY_DIRECTORY, workers.OUTPUT / mode / spec['name'])
        bundle(mode, signed=True)
    save(PRIVATE / 'signatures.json', {'status': 'BOTH_NEW_FIXED_WORKERS_SIGNED_NOT_UPLOADED', 'signatures': signatures})


def claim(mode, probe_mode='detached'):
    require(mode in SPECS and probe_mode == 'detached', 'This new trial uses the owner-confirmed detached setup only')
    return PRIVATE / (mode + '-attempt.json')


def make_kernel(record):
    kernel = old.make_kernel(record)
    kernel.package = SimpleNamespace(ROOT=ROOT, PRIVATE=PRIVATE, BASE_SHA=patch.BASE_SHA, DIAG_SHA=DIAG_SHA,
                                     SPECS=SPECS, require=require, sha=sha, bundle=bundle)
    kernel.PRIVATE = PRIVATE
    kernel.claim = claim
    original_preimage = kernel.preimage

    def preimage(current, spec):
        preparation()
        require(current.get('owner_safe_space_confirmed') is True and current.get('new_geometry_confirmed') is True,
                'Fresh owner stopped safe-space setup for this new geometry required')
        latest = current.get('live_queries', [{}, {}, {}])[2].get('value', 0)
        measured = datetime.fromisoformat(current['power_measurement_utc'])
        age = (datetime.now(timezone.utc) - measured).total_seconds()
        require(current.get('battery_percent', 0) >= MIN_BATTERY and latest >= MIN_BATTERY
                and 0 <= age <= 30, 'Fresh battery read at or above the owner25% minimum required')
        require(current.get('operator_pin_requests_sent') == 0, 'No operator PIN path admitted')
        original_preimage(current, spec)

    kernel.preimage = preimage
    return kernel


async def upload(run, record):
    persist = lambda: save(run / 'result.json', record)
    contents = {n: data for mode in SPECS for n, data in bundle(mode, signed=True)['files'].items()}
    async with BleakClient(BLEDevice(old.accepted.ADDRESS, 'AM440 iQ', None), timeout=12, pair=False,
                           winrt={'use_cached_services': False, 'address_type': 'public'}) as client:
        session = await access.linked(client, record)
        primary = None
        try:
            await access.current(session, record)
            record['preflight_status_read'] = True
            persist()
            require(record['stopped_state'] == 2 and record['active_error'] == 0 and record['driver_owner'] == 0
                    and record['power_mode'] == 1 and record['pin_required'] == 0, 'Stopped error-free PIN-off mower required')
            require(record['live_queries'][2]['value'] >= MIN_BATTERY, 'Battery below the owner25% minimum')
            await access.image_check(session, record, 'before_blocks', persist)
            record['service_authentication_started'] = True
            persist()
            await session.authenticate_service(service_key(ROOT / 'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
            require(await session.service(4664, 0) == b'\2', 'Authenticated service session required')
            record['delivery'] = {}
            template = delivery.template(contents)
            await file_job(session, lambda rpc: template.upload(rpc, contents, record['delivery'], persist, verify_readback=True),
                           record['delivery'])
            require(record['delivery']['retained_files'] == list(contents)
                    and len(record['delivery']['files']) == 4
                    and all(x.get('verified') and x.get('closed') for x in record['delivery']['files']),
                    'Four exact signed source files must be closed and read back')
            record['status'] = 'NEW_MATCHED_PACKAGES_BLE_DELIVERED_VERIFIED_NOT_STAGED'
        except BaseException as error:
            primary = error
            record['primary_error'] = type(error).__name__ + ': ' + str(error)
            raise
        finally:
            try:
                # A fresh public link has no service login to log out. Native
                # Logout returns failure for that case; it must not mask the
                # preflight rejection. An ambiguous auth attempt is checked.
                level = await session.service(4664, 0)
                require(level in (b'\0', b'\2'), 'Unexpected cleanup login level')
                if level == b'\2':
                    require(record.get('service_authentication_started') is True, 'Unowned service session')
                    await session.service(4664, 15)
                require(await session.service(4664, 0) == b'\0', 'Final logout failed')
                record['final_login_level'] = 0
            except Exception as error:
                record['logout_error'] = type(error).__name__ + ': ' + str(error)
                if primary is None:
                    primary = error
                    raise
            finally:
                try:
                    await old.accepted.startup.close(client, session, record)
                    record['connection'] = {k: v for k, v in session.report.items()
                                            if k in ('connect_response', 'handshake_response', 'close_link_response', 'close_link_error')}
                except Exception as error:
                    record['link_cleanup_error'] = type(error).__name__ + ': ' + str(error)
                    if primary is None:
                        raise
                finally:
                    persist()


def review_stopped_upload():
    """Review only the preserved pre-file, pre-auth Paused/25% rejection."""
    directory = PRIVATE / 'preflight-rejection'
    raw = (directory / 'upload-result.json').read_bytes()
    record = json.loads(raw)
    original_plan = json.loads((directory / 'original-trial-plan.json').read_text())
    require(sha((directory / 'original-trial-source.py').read_bytes())
            == original_plan['sources']['collector_read_trial.py'], 'Original rejected helper source differs')
    require((PRIVATE / 'upload-result.json').read_bytes() == raw, 'Current delivery result differs from preserved rejection')
    require(record['status'] == 'DELIVERY_STOPPED_NOT_STAGED_NO_RETRY'
            and record['error'] == 'RuntimeError: Service operation 4664/15 failed: 1'
            and record['stopped_state'] == 5 and record['active_error'] == 0 and record['driver_owner'] == 0
            and record['pin_required'] == 0 and record['power_mode'] == 1
            and record['live_queries'][2]['value'] == 25 and record['operator_pin_requests_sent'] == 0,
            'Only this exact captured preflight rejection is reviewable')
    require(not any(record.get(k) for k in ('before_blocks', 'delivery', 'service_authentication_started',
                                            'stage_may_have_been_sent', 'restart_transmission_begun'))
            and not any(claim(mode).exists() for mode in SPECS), 'File/auth/stage ambiguity requires separate review')
    review = dict(status='PRESERVED_PREFLIGHT_REJECTION_REVIEWED_NO_FILE_OR_FLASH_ACTION',
                  upload_result_sha256=sha(raw), original_source_sha256=sha((directory / 'original-trial-source.py').read_bytes()),
                  primary_rejection='Native Paused=5 failed the required Stopped=2 gate before image/file/authentication work.',
                  additional_dependency='Original helper selected40%; owner later authorized25%, enforced by the current source seal.',
                  masked_cleanup='Unauthenticated Logout refusal1; v2 preserves primary error and reads login before logout.',
                  next_attempt='One fresh readiness/power/identity/image check. No acquisition or firmware until all gates pass.')
    with (PRIVATE / 'preflight-stop-review.json').open('x') as out:
        json.dump(review, out, indent=2)
    return review


def admit_upload_attempt():
    latest = PRIVATE / 'upload-result.json'
    if latest.exists():
        matches = []
        for filename, status, claim_name in (
            ('preflight-stop-review.json', 'PRESERVED_PREFLIGHT_REJECTION_REVIEWED_NO_FILE_OR_FLASH_ACTION', 'upload-resume-claim.json'),
            ('power-preflight-stop-review.json', 'PRESERVED_LOW_POWER_PREFLIGHT_REVIEWED_NO_FILE_OR_FLASH_ACTION', 'upload-after-charge-claim.json'),
            ('parked-preflight-stop-review.json', 'PRESERVED_PARKED_PREFLIGHT_REVIEWED_NO_FILE_OR_FLASH_ACTION', 'upload-after-stop-claim.json')):
            path = PRIVATE / filename
            if path.exists():
                review = json.loads(path.read_text())
                if review['status'] == status and review['upload_result_sha256'] == sha(latest.read_bytes()):
                    matches.append((path, claim_name))
        require(len(matches) == 1, 'Previous delivery is not one exact reviewed safe preflight stop')
        review_path, claim_name = matches[0]
        with (PRIVATE / claim_name).open('x') as out:
            json.dump(dict(review_sha256=sha(review_path.read_bytes()),
                           scope='One new readiness-checked delivery attempt after preserved preflight stop; no replay'), out)


def review_power_stop():
    """Review this exact second stop; never review an upload/auth/stage failure."""
    directory = PRIVATE / 'power-preflight-rejection'
    raw = (directory / 'upload-result.json').read_bytes()
    record = json.loads(raw)
    original_plan = json.loads((directory / 'original-trial-plan.json').read_text())
    require(sha((directory / 'original-trial-source.py').read_bytes())
            == original_plan['sources']['collector_read_trial.py']
            and original_plan['minimum_battery_percent'] == 25, 'Preserved25% source/plan differs')
    require((PRIVATE / 'upload-result.json').read_bytes() == raw, 'Latest result differs from preserved power rejection')
    require(record['status'] == 'DELIVERY_STOPPED_NOT_STAGED_NO_RETRY'
            and record['error'] == record['primary_error'] == 'RuntimeError: Battery below the owner25% minimum'
            and record['preflight_status_read'] is True and record['stopped_state'] == 2
            and record['active_error'] == 0 and record['driver_owner'] == 0 and record['pin_required'] == 0
            and record['power_mode'] == 1 and record['live_queries'][2]['value'] == 24
            and record['final_login_level'] == 0 and record['operator_pin_requests_sent'] == 0,
            'Only the captured Stopped/24% preflight is reviewable')
    require(not any(record.get(k) for k in ('before_blocks', 'delivery', 'service_authentication_started',
                                            'stage_may_have_been_sent', 'restart_transmission_begun'))
            and not any(claim(mode).exists() for mode in SPECS), 'Auth/file/stage ambiguity requires separate review')
    review = dict(status='PRESERVED_LOW_POWER_PREFLIGHT_REVIEWED_NO_FILE_OR_FLASH_ACTION',
                  upload_result_sha256=sha(raw), original_source_sha256=sha((directory / 'original-trial-source.py').read_bytes()),
                  primary_rejection='Stopped is now2, battery24% is below the owner25% threshold.',
                  next_attempt='One fresh owner-ready attempt after charge. Existing claims remain intact; no automatic retry.')
    with (PRIVATE / 'power-preflight-stop-review.json').open('x') as out:
        json.dump(review, out, indent=2)
    return review


def review_parked_stop():
    """Review a clean Paused refusal after charging, before any upload work."""
    directory = PRIVATE / 'parked-preflight-rejection'
    raw = (directory / 'upload-result.json').read_bytes()
    record = json.loads(raw)
    plan = json.loads((directory / 'original-trial-plan.json').read_text())
    source_sha = sha((directory / 'original-trial-source.py').read_bytes())
    require(plan['sources']['collector_read_trial.py'] == source_sha
            and plan['minimum_battery_percent'] == MIN_BATTERY
            and plan['baseline_sha256'] == patch.BASE_SHA and plan['diagnostic_sha256'] == DIAG_SHA,
            'Archived parked preflight source/plan differs')
    require((PRIVATE / 'upload-result.json').read_bytes() == raw, 'Latest result differs from parked refusal')
    require(record['status'] == 'DELIVERY_STOPPED_NOT_STAGED_NO_RETRY'
            and record['error'] == record['primary_error'] == 'RuntimeError: Stopped error-free PIN-off mower required'
            and record['preflight_status_read'] is True and record['stopped_state'] == 5
            and record['active_error'] == 0 and record['driver_owner'] == 0 and record['pin_required'] == 0
            and record['power_mode'] == 1 and record['live_queries'][2]['value'] >= MIN_BATTERY
            and record['final_login_level'] == 0 and record['operator_pin_requests_sent'] == 0,
            'Only a clean charged Paused refusal is reviewable')
    require(not any(record.get(k) for k in ('before_blocks', 'delivery', 'service_authentication_started',
                                            'stage_may_have_been_sent', 'restart_transmission_begun',
                                            'logout_error', 'link_cleanup_error'))
            and not any(claim(mode).exists() for mode in SPECS), 'Auth/file/stage/cleanup ambiguity requires separate review')
    review = dict(status='PRESERVED_PARKED_PREFLIGHT_REVIEWED_NO_FILE_OR_FLASH_ACTION',
                  upload_result_sha256=sha(raw), original_source_sha256=source_sha,
                  primary_rejection='Charge restored the power margin, but native Paused=5 failed Stopped=2 before file/auth work.',
                  next_attempt='One fresh preflight after owner confirms physical STOP. All earlier claims remain intact.')
    with (PRIVATE / 'parked-preflight-stop-review.json').open('x') as out:
        json.dump(review, out, indent=2)
    return review


def upload_proof():
    proof = json.loads((PRIVATE / 'upload-result.json').read_text())
    require(proof['status'] == 'NEW_MATCHED_PACKAGES_BLE_DELIVERED_VERIFIED_NOT_STAGED'
            and proof['final_login_level'] == 0, 'Verified matching source delivery required')
    contents = {n: data for mode in SPECS for n, data in bundle(mode, signed=True)['files'].items()}
    items = proof['delivery']['files']
    require(len(items) == 4 and {x['name'] for x in items} == set(contents), 'Four matching files required')
    for item in items:
        require(item['bytes'] == len(contents[item['name']]) and item['sha256'] == sha(contents[item['name']])
                and item['verified'] is True and item['closed'] is True, 'Delivery bytes differ')


def trial(mode):
    preparation()
    upload_proof()
    require(not claim(mode).exists(), 'Existing new-geometry attempt requires review; never replay')
    old.accepted.no_debugger()
    old.accepted.startup.pico_absent()
    spec = bundle(mode, signed=True)
    record = dict(status='NEW_COLLECTOR_READ_FIXED_WORKER_PREPARED', mode=mode, no_active_debugger=True,
                  probe_mode='detached', recovery_pico_present=False, usb_pico_absent=True, pico_signal_leads_detached=True,
                  owner_safe_space_confirmed=True, new_geometry_confirmed=True, operator_pin_requests_sent=0,
                  restart_transmission_begun=False, motor_isolation=False,
                  expected_before_sha256=spec['before_sha'], expected_after_sha256=spec['after_sha'],
                  preparation_sha256=sha(PLAN.read_bytes()), scope='New fixed read-only collector diagnostics, sectors5/23. No acquisition, settings or motion.')
    kernel = make_kernel(record)
    if mode == 'restore':
        kernel.require_diagnostic('detached')
    run = PRIVATE / (mode + '-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run.mkdir()
    snapshot = run / 'source-snapshot'
    snapshot.mkdir()
    for name in json.loads(PLAN.read_text())['sources']:
        shutil.copy2(ROOT / name, snapshot / name)
    save(run / 'result.json', record)
    print('RUN_DIRECTORY=' + str(run), flush=True)
    code = asyncio.run(kernel.execute(run, spec, record))
    print(record['status'], flush=True)
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    for name in ('seal', 'sign', 'upload', 'execute', 'review-preflight-stop', 'review-power-stop', 'review-parked-stop'):
        actions.add_argument('--' + name, action='store_true')
    parser.add_argument('--owner-ready', action='store_true')
    parser.add_argument('--assembled-safe-space', action='store_true')
    parser.add_argument('--pico-detached', action='store_true')
    parser.add_argument('--mode', choices=tuple(SPECS), default='diagnostic')
    args = parser.parse_args(argv)
    if args.seal:
        with PLAN.open('x') as out:
            json.dump(seal_data(), out, indent=2)
        print('NEW_COLLECTOR_READ_TRIAL_SEALED_NOT_SIGNED_OR_EXECUTED')
    elif args.sign:
        sign()
        print('BOTH_NEW_FIXED_WORKERS_SIGNED_NOT_UPLOADED')
    elif args.review_preflight_stop:
        print(review_stopped_upload()['status'])
    elif args.review_power_stop:
        print(review_power_stop()['status'])
    elif args.review_parked_stop:
        print(review_parked_stop()['status'])
    elif args.upload or args.execute:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,
                'Fresh owner-confirmed awake/stopped safe-space setup and detached Pico required')
        preparation()
        if args.execute:
            return trial(args.mode)
        admit_upload_attempt()
        record = dict(status='NEW_MATCHED_PACKAGES_DELIVERY_PENDING', operator_pin_requests_sent=0,
                      scope='Four fixed new signed files; full baseline fingerprints, service auth, exact readback. No stage/restart/settings/motion.')
        run = PRIVATE / ('upload-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        run.mkdir()
        try:
            asyncio.run(upload(run, record))
            code = 0
        except Exception as error:
            record.update(status='DELIVERY_STOPPED_NOT_STAGED_NO_RETRY', error=type(error).__name__ + ': ' + str(error))
            code = 1
        save(run / 'result.json', record)
        save(PRIVATE / 'upload-result.json', record)
        print(record['status'], flush=True)
        return code
    else:
        for mode in SPECS:
            bundle(mode)
        print('OFFLINE_NEW_FIXED_COLLECTOR_READ_PAIR_NO_HARDWARE_ACCESS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
