"""Owner-PIN retry diagnostic, reusing the exact restore pair without writes.

The original signed firmware release is unchanged. A separate local review
binds the new host adapter and tests before any hardware path is available.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import logging_retry_probe_package as package
import logging_retry_probe_release as release
import owner_retained_pair_transfer as retained

host = package.isolated('logging_retry_probe_host')
install, update = host.install, host.update
REVIEW = package.PRIVATE/'retained-host-review-01.json'
SOURCES = ('owner_retained_pair_transfer.py', 'test_owner_retained_pair_transfer.py',
           'logging_retry_retained_host.py', 'test_logging_retry_retained_host.py',
           'test_logging_retry_retained_form.py')


def source_hashes():
    return {n: sha256((package.ROOT/n).read_bytes()).hexdigest() for n in SOURCES}


def verify_host():
    doc = json.loads(REVIEW.read_bytes())
    install.owner.require(doc['sources'] == source_hashes()
        and doc['firmware_release_sha256'] == release.digest(release.release.RELEASE)
        and doc['status'] == 'OFFLINE_RETAINED_RESTORE_HOST_CHECKED_NOT_INSTALLED',
        'Exact separately checked host adapter required.')
    for row in doc['checks']:
        path = (package.PRIVATE/row['path']).resolve(strict=True)
        install.owner.require(path.is_relative_to(package.PRIVATE.resolve())
            and row['exit_code'] == 0 and sha256(path.read_bytes()).hexdigest() == row['sha256'],
            'The saved host test evidence changed.')
    install.owner.require(len(doc['checks']) == 2, 'Transfer/installer and loopback form checks required.')
    return doc


def bundle(mode):
    verify_host()
    return release.bundle(mode)


def package_files(files, *, verify_only=False):
    name = package.assets('restore')['name']
    install.owner.require(name == 'cxu-b02c43fd088db45b.bin', 'Only the observed exact restore may be retained.')
    return retained.RetainedPairFiles(files, (name, name[:-4]+'.sig'), verify_only=verify_only)


install.FixedPackageFiles, install.transfer = package_files, retained.transfer
install.package = SimpleNamespace(bundle=bundle, assets=release.assets)
install.__file__ = update.__file__ = host.host.__file__ = __file__


if __name__ == '__main__':
    if '--check-host' in sys.argv:
        verify_host(); release.verify_release()
        print('OFFLINE_RETAINED_RESTORE_HOST_AND_SIGNED_FIRMWARE_VERIFIED')
    elif '--prepare-form' in sys.argv or '--serve-form' in sys.argv:
        p = argparse.ArgumentParser(description=__doc__)
        p.add_argument('--prepare-form', action='store_true'); p.add_argument('--serve-form', action='store_true')
        p.add_argument('--mode', choices=('diagnostic','restore'), default='diagnostic')
        p.add_argument('--run', type=Path, required=True); a = p.parse_args()
        if a.prepare_form:
            update.prepare(a.run, a.mode); print('RETAINED_RESTORE_FORM_PREPARED_NOT_OPENED')
        else: update.serve(a.run)
    else:
        raise SystemExit(install.main())
