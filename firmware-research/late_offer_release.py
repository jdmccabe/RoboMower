"""Offline qualification of the fixed late-offer pair. No device or app activation."""
import argparse
from hashlib import sha256
import json
import os
from types import SimpleNamespace
from uuid import uuid4

import late_offer_pair as pair

prior = pair.candidate.prior
ROOT, PRIVATE, PAIR = prior.ROOT, pair.candidate.OUTPUT, pair.candidate.PAIR
RELEASE = PRIVATE/'release.json'
require, digest = prior.require, prior.digest
checks = {'test_late_offer':5, 'test_late_offer_acceptance':5,
          'test_native_log_reconnect':34, 'test_late_offer_app':3}


def assets(mode):
    return pair.assets()[mode]


# Isolate the original release globals. Never change the prior signed release.
runner = prior.isolated('pull_logger_release')
runner.package = SimpleNamespace(assets=assets, require=require, digest=digest,
                                 BUILD=pair.candidate.BUILD)
runner.PRIVATE, runner.PAIR, runner.RELEASE = PRIVATE, PAIR, RELEASE
workflow = runner.workflow
workflow.PRIVATE, workflow.PAIR, workflow.RELEASE = PRIVATE, PAIR, RELEASE
workflow.package = runner.package
runner.assets, runner.tests = assets, checks
workflow.SOURCES += (
    'prepare_late_offer.py','late_offer_pair.py','late_offer_release.py',
    'test_late_offer.py','test_late_offer_acceptance.py','test_late_offer_app.py',
    'test_late_offer_staging.py','test_late_offer_signed_app.py',
    'test_app_pull_worker.py','test_native_owner_staging.py','test_native_staged_loader.py',
    'owner_update_key.py','owner_retained_pair_transfer.py','app_pull_worker.py',
    'app_pull_observation.py','../app/server/logger_install.py','../app/server/firmware_jobs.py',
    '../app/server/firmware_launcher.py','../app/server/service.py','../app/server/main.py',
    'onboard_logger/check_fix_watch.py','onboard_logger/check_return_review.py',
    'onboard_logger/fix_watch.c','onboard_logger/return_review.c')


def check_build():
    pair.assets()
    meta = json.loads((pair.candidate.BUILD/'manifest.json').read_bytes())
    require(digest(pair.candidate.BUILD/'delivery.bin') == meta['sha256'] == pair.candidate.CLIENT,
            'Compiled client changed')
    for name, expected in meta['source_sha256'].items():
        require(digest(ROOT/'onboard_logger'/name) == expected, 'Client source changed')
    require(workflow.public_key().key_size == 2048, 'Unexpected owner signing identity')


def verify():
    check_build()
    record = workflow.verify_release()
    require(record['status']=='PULL_LOGGER_OFFLINE_SEALED' and record['hardware_contacted'] is False
            and record['installed'] is False and record['pair_sha256']==pair.MANIFEST
            and len(record['proofs'])==len(checks), 'Incomplete offline release')
    for module, count in checks.items():
        proof, = [PRIVATE/name for name in record['proofs'] if name.endswith('/'+module+'.txt')]
        text = proof.read_text()
        require(f'Ran {count} tests in ' in text and text.endswith('\nOK\n'), 'Missing release proof')


def signed(mode):
    verify()
    item = workflow.signed_bundle(mode)
    for path in PAIR.glob('*/cxu-*.bin'):
        receipt = json.loads(path.with_suffix('.signing.json').read_bytes())
        require(receipt['payload_sha256']==digest(path) and receipt['signature_sha256']==digest(path.with_suffix('.sig'))
                and receipt['public_der_sha256']==workflow.PUBLIC_SHA and receipt['hardware_access'] is False,
                'Owner signature receipt changed')
    return item


def qualify():
    verify()
    for mode in ('diagnostic','restore'):
        signed(mode)
    proof_dir = PRIVATE/('signed-proofs-'+uuid4().hex)
    proof_dir.mkdir()
    proofs = {}
    for module,count in [('test_late_offer_staging',4),('test_late_offer_signed_app',3)]:
        path = proof_dir/(module+'.txt')
        proofs[path.relative_to(PRIVATE).as_posix()] = runner.proof(module,count,path.relative_to(PRIVATE))
        print(module,'passed',flush=True)
    verify()
    files = signed('diagnostic')['files']
    require(files == signed('restore')['files'], 'Different signature sets')
    with (proof_dir/'qualification.json').open('x') as stream:
        json.dump(dict(release_sha256=digest(RELEASE),pair_sha256=pair.MANIFEST,proofs=proofs,
                       files={name:sha256(data).hexdigest() for name,data in files.items()},
                       hardware_contacted=False,installed=False),stream,indent=2)
    print('Signed proof directory',proof_dir.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('seal','verify','sign','qualify'))
    action = parser.parse_args().action
    require(__debug__, 'Assertions required')
    os.environ.update(PYTHONUNBUFFERED='1',PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='1')
    check_build()
    if action == 'seal':
        runner.seal()
    verify()
    if action == 'sign':
        require(not list(PAIR.rglob('*.sig')) and not list(PAIR.rglob('*.signing.json')),
                'Preserve previous signing evidence')
        workflow.sign()
        for mode in ('diagnostic','restore'):
            signed(mode)
    elif action == 'qualify':
        os.environ['NATIVE_DELIVERY_SIGNED_CHECK']='1'
        qualify()
    print('Offline',action,'passed',digest(RELEASE))
