"""Seal/sign this fixed HTTP pair using the existing owner key; offline only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import http_native_package as package
release=package.isolated('native_delivery_bundle')
release.PRIVATE=package.PRIVATE
release.PAIR,release.BUILD,release.RECOVERY=package.PAIR,package.BUILD,package.RECOVERY
release.QUALIFICATION,release.RELEASE,release.SIGNATURES=(package.PRIVATE/n for n in
    ('installer-qualification.json','release.json','release-signatures.json'))
release.TARGET_SHA=package.TARGET_SHA
release.assets=package.assets
release.SOURCES=tuple(dict.fromkeys(release.SOURCES+(
    'http_native_package.py','http_native_release.py','http_native_host.py','http_native_workers.py',
    'prepare_http_native.py','test_http_native.py','test_http_native_workers.py','test_http_native_host.py',
    'test_http_native_form.py','logging_network_status_host.py','native_delivery_ble_complete.py',
    'native_delivery_wifi_upload.py','native_delivery_inspect.py','test_logging_network_status_form.py',
    'onboard_logger/http_native.c','onboard_logger/build_http_native.py',
    'onboard_logger/http_delivery.c','onboard_logger/http_delivery.h','onboard_logger/http_raw_sdk.c',
    'onboard_logger/http_raw_sdk.h','onboard_logger/native_delivery.c','onboard_logger/native_delivery.h',
    '../app/server/onboard_receiver.py','../app/server/collector_http.py','../app/server/collector_delivery.py',
    '../app/server/service.py','../app/server/test_collector_http.py',
    'owner_retained_pair_transfer.py','test_owner_retained_pair_transfer.py')))

def qualification():
    for mode in ('diagnostic','restore'):package.assets(mode)
    recovery=json.loads((package.RECOVERY/'result.json').read_bytes())
    package.require(recovery['status']=='NEW_7_23_RECOVERY_15_OFFLINE_CASES_PASSED' and recovery['cases']==15 and
        recovery['hardware_access'] is False and recovery['native_exit_code']==0 and
        recovery['preparation_sha256']==package.digest(package.RECOVERY/'preparation.json') and
        recovery['log_sha256']==package.digest(package.RECOVERY/'openocd.log'),'Fresh fixed7/23 recovery proof required.')
    prepared=json.loads((package.RECOVERY/'preparation.json').read_bytes())
    package.require(prepared['pair_manifest_sha256']==package.digest(package.PAIR/'manifest.json'),'Recovery pair differs.')
    for name,expected in prepared['sources'].items():package.require(package.digest(package.ROOT/name)==expected,'Recovery source drift: '+name)
    for name,expected in prepared['generated'].items():package.require(package.digest(package.RECOVERY/name)==expected,'Recovery fixture drift: '+name)
    record=json.loads(release.QUALIFICATION.read_bytes())
    source={name:package.digest(package.ROOT/name) for name in release.SOURCES}
    package.require(record['status']=='NATIVE_HTTP_OWNER_INSTALLER_OFFLINE_QUALIFIED' and
        record['hardware_contacted'] is False and record['encryption_added'] is False and
        record['target_sha256']==package.TARGET_SHA and record['source_sha256']==source,'Current owner installer proof required.')
    expected={'native-tests-01.txt':20,'worker-tests-01.txt':11,'combined-tests-02.txt':12,
              'host-tests-01.txt':10,'form-tests-01.txt':3}
    package.require(set(record['proof_sha256'])==set(expected),'Required exact offline checks differ.')
    for name,count in expected.items():
        path=package.PRIVATE/name;raw=path.read_bytes();text=raw.decode()
        package.require(sha256(raw).hexdigest()==record['proof_sha256'][name] and
            ('Ran '+str(count)+' tests in ') in text and '\nOK\n' in text.replace('\r','') and
            'skipped=' not in text and 'FAILED' not in text,'Offline check did not pass: '+name)
    return dict(status='NATIVE_HTTP_OWNER_RELEASE_OFFLINE_QUALIFIED_NOT_INSTALLED',hardware_contacted=False,
        encryption_added=False,pair_manifest_sha256=package.digest(package.PAIR/'manifest.json'),
        target_sha256=package.TARGET_SHA,baseline_sha256=package.patch.BASE_SHA,sectors=[7,23],
        qualification_sha256=package.digest(release.QUALIFICATION),source_sha256=source,
        recovery_result_sha256=package.digest(package.RECOVERY/'result.json'))
release.qualification=qualification
assets,bundle,digest,verify_release=package.assets,release.bundle,release.digest,release.verify_release
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('seal','sign','check'));a=p.parse_args()
    print({'seal':release.seal,'sign':release.sign,'check':release.verify_release}[a.action]()['status'])
