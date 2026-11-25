"""Check the existing owner-signed staging route entirely offline.

Uses the exact current image, its public owner key and an archived signed inert
package. Executes native hashing, signature verification and staging code with
storage/settings I/O modeled. No radio, private key, credential, live staging,
restart, firmware write or permission change is performed.
"""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization

from decode_collector_capture import model, method_index, MODEL_SHA
import test_native_owner_staging as staging

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / 'private'
CURRENT = '96456a9008ca0c3cd5671cec80e01f01df8e160c3ea88eb766f1e391f0b52a0c'
PUBLIC_SHA = '5747bb2fcb566f516684877bfc72d8a2a209936cb353862942ea0699739d0290'


def require(value, message):
    if not value:
        raise ValueError(message)


def check(image):
    require(len(image) == 0x200000 and sha256(image).hexdigest() == CURRENT,
            'Exact independently read current image required')
    public = (staging.PRIVATE / 'auth-artifacts/owner-public-key.der').read_bytes()
    require(sha256(public).hexdigest() == PUBLIC_SHA, 'Existing owner public identity required')
    numbers = serialization.load_der_public_key(public).public_numbers()
    require(numbers.e == 65537 and image[0x1AF480:0x1AF580] == numbers.n.to_bytes(256, 'big')
            and image[0x1AF580:0x1AF583] == b'\1\0\1', 'Installed owner verifier key differs')
    methods = method_index(model())
    rows = {}
    for operation, expected in {
        (4842, 1): ('Firmware', 'ExtractInstallerFile'),
        (4842, 9): ('Firmware', 'ExtractInstallerFileWithoutSignature'),
        (4562, 0): ('SystemRestart', 'NormalRestart'),
        (5296, 10): ('Fota', 'ApplyUpdate'),
    }.items():
        selected = methods[operation]
        require(len(selected) == 1, 'Unique pinned native method required')
        row = selected[0]
        require((row['family'], row['command']) == expected, 'Native operation identity differs')
        rows['.'.join(expected)] = dict(operation=list(operation), login_levels=row['loginLevels'])
    # Keep signed extraction distinct from the unsigned Advanced-only command.
    none = 'IAUTHENTICAITON_LEVEL_NONE'  # Exact spelling in the archived model.
    require(none in rows['Firmware.ExtractInstallerFile']['login_levels']
            and none not in rows['Firmware.ExtractInstallerFileWithoutSignature']['login_levels']
            and none not in rows['Fota.ApplyUpdate']['login_levels']
            and none not in rows['SystemRestart.NormalRestart']['login_levels'],
            'Expected staging/activation boundary differs')
    output = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(staging.NativeOwnerStagingTests)
    with patch.object(staging, 'IMAGE', image):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    require(result.wasSuccessful() and result.testsRun == 3, output.getvalue())
    return dict(status='OWNER_SIGNED_STAGING_OFFLINE_VERIFIED_ON_CURRENT_IMAGE',
        hardware_contacted=False, image_sha256=CURRENT, owner_public_der_sha256=PUBLIC_SHA,
        model_sha256=MODEL_SHA, archived_payload_sha256=sha256(staging.PAYLOAD).hexdigest(),
        archived_signature_sha256=sha256(staging.SIGNATURE).hexdigest(),
        native_cases=result.testsRun, native_output=output.getvalue(), methods=rows,
        limits=['Native body verification/staging with modeled I/O is not a live RPC test.',
                'An ordinary authorized restart or Operator activation is still required.',
                'No PIN-free owner-key-only deployment or authenticated upload is qualified.',
                'The owner key was installed previously through physical SWD; no stock bootstrap claim.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    image, output = args.image.resolve(strict=True), args.output.resolve()
    require(image.is_relative_to(PRIVATE.resolve()) and output.is_relative_to(PRIVATE.resolve())
            and not output.exists(), 'Preserve private source/evidence paths')
    result = check(image.read_bytes())
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps({key: result[key] for key in ('status', 'hardware_contacted', 'native_cases')}))


if __name__ == '__main__':
    main()
