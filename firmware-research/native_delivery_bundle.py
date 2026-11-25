"""Bind the existing owner-signed logging pair to its offline qualifications.

No new key or encryption. Signing reuses the owner key already installed by
physical SWD. This module has no hardware, transport or activation entrypoint.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
import prepare_native_delivery as prepare
from native_delivery_recovery import fixture
from record_json import save

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / 'private/native-delivery-20261121'
PAIR, BUILD, RECOVERY = PRIVATE / 'pair-03', PRIVATE / 'bridge-build-06', PRIVATE / 'recovery-03'
QUALIFICATION, RELEASE, SIGNATURES = (PRIVATE / name for name in
                                    ('installer-qualification.json', 'release.json', 'release-signatures.json'))
KEY_DIRECTORY = ROOT / 'private/owner-updater-20261024/owner-key'
PUBLIC_SHA = '5747bb2fcb566f516684877bfc72d8a2a209936cb353862942ea0699739d0290'
TARGET_SHA = '1ba82722d7534a691c034c39b50e4f2cc3e44383ccc849b3702bedff79de088c'
SOURCES = ('native_delivery_bundle.py', 'native_delivery_install.py', 'native_delivery_form.py',
           'owner_package_transfer.py', 'owner_operator_session.py', 'owner_power_cycle.py',
           'ble_status.py', 'capture_native_telemetry.py', 'capture_map_locations.py', 'owner_update_key.py',
           'local_pin_form.py', 'record_json.py', 'decode_collector_capture.py',
           'test_native_delivery_bundle.py', 'test_native_delivery_install.py', 'test_native_delivery_form.py',
           'test_native_delivery_staging.py',
           'test_native_owner_staging.py', 'test_owner_file_verifier.py', 'test_owner_installer_policy.py',
           'test_owner_package_transfer.py')


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def assets(mode):
    require(mode in ('diagnostic', 'restore'), 'Only the fixed logging/restore pair is permitted.')
    manifest = json.loads((PAIR / 'manifest.json').read_bytes())
    require(manifest['baseline_sha256'] == prepare.BASE_SHA and manifest['target_sha256'] == TARGET_SHA
            and manifest['sectors'] == [5, 23] and manifest['encryption_added'] is False, 'Prepared pair identity differs.')
    for name, expected in manifest['source_sha256'].items():
        require(digest(ROOT.parent / name) == expected, 'Prepared image source changed: ' + name)
    prepare.artifact(BUILD)
    row = manifest['packages'][mode]
    path = PAIR / mode / row['payload_filename']
    require(re.fullmatch(r'cxu-[0-9a-f]{16}\.bin', path.name), 'Reserved signed-package name required.')
    raw = path.read_bytes()
    before, after = ((PAIR / mode / name).read_bytes() for name in ('expected-before.bin', 'target-full.bin'))
    expected = (prepare.BASE_SHA, TARGET_SHA) if mode == 'diagnostic' else (TARGET_SHA, prepare.BASE_SHA)
    require(len(raw) == 266240 and sha256(raw).hexdigest() == row['sha256']
            and tuple(sha256(image).hexdigest() for image in (before, after)) == expected
            and row['expected_before_sha256'] == expected[0] and row['target_sha256'] == expected[1]
            and raw[0x1000:] == b''.join(after[offset:offset+0x20000] for _, offset in prepare.SECTORS),
            'Exact package or image changed.')
    return dict(name=path.name, payload=raw, before=before, after=after, before_sha256=expected[0], after_sha256=expected[1])


def qualification():
    # Read existing proof results; never rerun a consumed recovery fixture.
    _, pair_sha, target_sha = fixture(PAIR, RECOVERY)
    recovery = json.loads((RECOVERY / 'result.json').read_bytes())
    require(recovery['status'] == 'NEW_5_23_RECOVERY_15_OFFLINE_CASES_PASSED' and recovery['cases'] == 15
            and recovery['hardware_access'] is False and recovery['native_exit_code'] == 0
            and recovery['preparation_sha256'] == digest(RECOVERY / 'preparation.json')
            and recovery['log_sha256'] == digest(RECOVERY / 'openocd.log'), 'Exact offline recovery proof required.')
    record = json.loads(QUALIFICATION.read_bytes())
    require(record['status'] == 'OWNER_LOGGING_INSTALLER_OFFLINE_QUALIFIED' and record['hardware_contacted'] is False
            and record['encryption_added'] is False and record['target_sha256'] == target_sha == TARGET_SHA,
            'Fresh ordinary-owner installer qualification required.')
    source = {name: digest(ROOT / name) for name in SOURCES}
    require(record['source_sha256'] == source, 'Installer source changed after its checks.')
    for name, expected in record['proof_sha256'].items():
        path = (PRIVATE / name).resolve()
        require(path.is_relative_to(PRIVATE.resolve()) and digest(path) == expected, 'Installer proof changed: ' + name)
    for mode in ('diagnostic', 'restore'):
        assets(mode)
    return dict(status='OWNER_LOGGING_RELEASE_OFFLINE_QUALIFIED_NOT_INSTALLED', hardware_contacted=False,
                encryption_added=False, pair_manifest_sha256=pair_sha, target_sha256=TARGET_SHA,
                baseline_sha256=prepare.BASE_SHA, qualification_sha256=digest(QUALIFICATION),
                source_sha256=source, recovery_result_sha256=digest(RECOVERY / 'result.json'))


def seal():
    record = qualification()
    require(not RELEASE.exists(), 'Preserve the existing release seal.')
    with RELEASE.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, indent=2)
        stream.write('\n')
    return record


def verify_release():
    record = json.loads(RELEASE.read_bytes())
    require(record == qualification(), 'Prepared release has drifted.')
    return record


def public_key():
    raw = (KEY_DIRECTORY / 'owner-public-key.der').read_bytes()
    require(sha256(raw).hexdigest() == PUBLIC_SHA, 'Installed owner public identity differs.')
    key = serialization.load_der_public_key(raw)
    numbers = key.public_numbers()
    for image in (assets('diagnostic')['before'], assets('diagnostic')['after']):
        require(image[0x1AF480:0x1AF580] == numbers.n.to_bytes(256, 'big') and
                image[0x1AF580:0x1AF583] == b'\1\0\1' and numbers.e == 65537,
                'Owner signing key does not match the installed verifier.')
    return key


def sign():
    verify_release()
    require(not SIGNATURES.exists(), 'Preserve the existing signature receipt.')
    key = public_key()
    with (PRIVATE / 'release-signature-claim.json').open('x', encoding='utf-8') as stream:
        json.dump(dict(release_sha256=digest(RELEASE), hardware_contacted=False), stream)
    from owner_update_key import sign as owner_sign
    result = dict(status='OWNER_LOGGING_PAIR_SIGNED_NOT_UPLOADED', hardware_contacted=False,
                  release_sha256=digest(RELEASE), owner_public_sha256=PUBLIC_SHA, packages={})
    for mode in ('diagnostic', 'restore'):
        item = assets(mode)
        path = PAIR / mode / item['name']
        owner_sign(KEY_DIRECTORY, path)
        signature = path.with_suffix('.sig').read_bytes()
        require(len(signature) == 256, 'RSA2048 signature width differs.')
        key.verify(signature, item['payload'], padding.PKCS1v15(), hashes.SHA256())
        result['packages'][mode] = dict(name=item['name'], payload_sha256=sha256(item['payload']).hexdigest(),
                                       signature_sha256=sha256(signature).hexdigest())
    save(SIGNATURES, result)
    return result


def bundle(mode):
    verify_release()
    signed = json.loads(SIGNATURES.read_bytes())
    require(signed['status'] == 'OWNER_LOGGING_PAIR_SIGNED_NOT_UPLOADED' and signed['release_sha256'] == digest(RELEASE)
            and signed['owner_public_sha256'] == PUBLIC_SHA, 'Complete exact owner signatures required.')
    key, files = public_key(), {}
    for which in ('diagnostic', 'restore'):
        item = assets(which)
        signature_name = item['name'][:-4] + '.sig'
        signature = (PAIR / which / signature_name).read_bytes()
        expected = dict(name=item['name'], payload_sha256=sha256(item['payload']).hexdigest(),
                        signature_sha256=sha256(signature).hexdigest())
        require(signed['packages'][which] == expected and len(signature) == 256, 'Signed package changed.')
        key.verify(signature, item['payload'], padding.PKCS1v15(), hashes.SHA256())
        files[item['name']], files[signature_name] = item['payload'], signature
    return dict(**assets(mode), files=files, release_sha256=digest(RELEASE))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--seal', action='store_true')
    action.add_argument('--sign', action='store_true')
    action.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = seal() if args.seal else sign() if args.sign else verify_release()
    print(json.dumps(dict(status=result['status'], hardware_contacted=False, encryption_added=False)))
