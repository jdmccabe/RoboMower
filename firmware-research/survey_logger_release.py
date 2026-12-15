"""Seal and sign this fixed pair with the existing installed owner key."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding
import survey_logger_package as package

ROOT,PRIVATE,PAIR=package.ROOT,package.PRIVATE,package.PAIR
KEY_DIRECTORY=ROOT/'private/owner-updater-20261024/owner-key'
PUBLIC_SHA='5747bb2fcb566f516684877bfc72d8a2a209936cb353862942ea0699739d0290'
RELEASE=PRIVATE/'release.json'
require=package.require
SOURCES=('prepare_survey_logger.py','survey_cadence.py','survey_logger_package.py','survey_logger_release.py',
         'test_survey_logger.py','test_survey_worker.py','test_survey_cadence.py',
         'survey_logger_host.py','test_survey_host.py','test_survey_staging.py','qualify_survey_logger.py',
         'native_log_reconnect_host.py','logging_network_status_host.py','native_delivery_install.py',
         'native_delivery_form.py','owner_operator_session.py','owner_power_cycle.py',
         'owner_package_transfer.py','http_native_workers.py','prepare_ram_flash_worker.py')


def public_key():
    raw=(KEY_DIRECTORY/'owner-public-key.der').read_bytes()
    require(sha256(raw).hexdigest()==PUBLIC_SHA,'Installed owner public identity differs')
    return serialization.load_der_public_key(raw)


def seal():
    require(not RELEASE.exists(),'Preserve immutable release')
    for mode in ('diagnostic','restore'):package.assets(mode)
    record=dict(status='SURVEY_PAIR_OFFLINE_SEALED',hardware_contacted=False,installed=False,
                sources={name:package.digest(ROOT/name) for name in SOURCES},
                pair_sha256=package.digest(PAIR/'manifest.json'),proofs={})
    for name,count in [('logger-tests.txt',4),('worker-tests.txt',11),('timing-tests.txt',4),('host-tests.txt',4)]:
        path=PRIVATE/name
        text=path.read_text().replace('\r','')
        require(('Ran '+str(count)+' tests in ') in text and '\nOK\n' in text and 'FAILED' not in text and 'skipped=' not in text,'Required offline test proof failed')
        record['proofs'][name]=package.digest(path)
    with RELEASE.open('x') as file:json.dump(record,file,indent=2)
    return record


def verify_release():
    record=json.loads(RELEASE.read_bytes())
    require(record['sources']=={name:package.digest(ROOT/name) for name in SOURCES},'Release source changed')
    require(record['pair_sha256']==package.digest(PAIR/'manifest.json'),'Pair seal changed')
    for name,expected in record['proofs'].items():require(package.digest(PRIVATE/name)==expected,'Test proof changed')
    for mode in ('diagnostic','restore'):package.assets(mode)
    return record


def sign():
    verify_release()
    from owner_update_key import sign as owner_sign
    key=public_key()
    for mode in ('diagnostic','restore'):
        item=package.assets(mode)
        owner_sign(KEY_DIRECTORY,PAIR/mode/item['name'])
        key.verify((PAIR/mode/item['name']).with_suffix('.sig').read_bytes(),item['payload'],padding.PKCS1v15(),hashes.SHA256())


def signed_bundle(mode):
    verify_release()
    files={}
    key=public_key()
    for which in ('diagnostic','restore'):
        item=package.assets(which)
        signature=(PAIR/which/item['name']).with_suffix('.sig').read_bytes()
        require(len(signature)==256,'Exact existing RSA2048 format required')
        key.verify(signature,item['payload'],padding.PKCS1v15(),hashes.SHA256())
        files[item['name']]=item['payload']
        files[item['name'][:-4]+'.sig']=signature
    return dict(**package.assets(mode),files=files,release_sha256=package.digest(RELEASE))


def bundle(mode):
    path=PRIVATE/'staging-tests.txt'
    text=path.read_text().replace('\r','')
    require('Ran 4 tests in ' in text and '\nOK\n' in text and 'FAILED' not in text and 'skipped=' not in text,'Native signed staging proof required')
    return signed_bundle(mode)


assets=package.assets
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('seal','sign','check'))
    action=parser.parse_args().action
    if action=='seal':seal()
    elif action=='sign':sign()
    else:
        for mode in ('diagnostic','restore'):bundle(mode)
    print('SURVEY_RELEASE_'+action.upper()+'_NO_HARDWARE')
