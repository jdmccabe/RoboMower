"""Seal/sign the complete framed logging pair with the existing owner key."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import native_log_reconnect_package as package
release=package.isolated('native_delivery_bundle')
release.PRIVATE=package.PRIVATE;release.PAIR,release.BUILD,release.RECOVERY=package.PAIR,package.BUILD,package.RECOVERY
release.QUALIFICATION,release.RELEASE,release.SIGNATURES=(package.PRIVATE/n for n in ['installer-qualification-01.json','release-01.json','release-signatures-01.json'])
release.TARGET_SHA=package.TARGET_SHA;release.assets=package.assets
release.SOURCES=tuple(dict.fromkeys(release.SOURCES+(
 'native_log_client_package.py','native_log_client_release.py','native_log_client_host.py','http_native_package.py','http_native_workers.py','prepare_http_native.py',
 'test_native_log_client.py','test_native_log_client_host.py','test_native_log_client_form.py','test_native_log_client_workers.py','test_native_log_client_staging.py','test_http_native_workers.py',
 'logging_network_status_host.py','native_delivery_ble_complete.py','native_delivery_wifi_upload.py','native_delivery_inspect.py',
 'onboard_logger/native_log_client.c','onboard_logger/build_native_log_client.py',
 'onboard_logger/native_delivery.c','onboard_logger/native_delivery.h',
 '../app/server/collector_http.py','../app/server/collector_plan.py','../app/server/collector_delivery.py',
 '../app/server/test_collector_framed.py','../app/server/test_collector_plan.py',
 'test_http_native.py','test_http_native_network.py','test_ram_flash_worker.py','test_stock_wifi_service_loader.py',
 '../app/server/collector_link.py','../app/server/collector_runtime.py','../app/server/collector_listener.py',
 '../app/server/collector_store.py','../app/server/collector_protocol.py','../app/server/collector_decode.py',
 '../app/server/onboard_receiver.py','../app/server/onboard_host.py','../app/server/onboard_protocol.py',
 '../app/server/test_collector_http.py','../app/server/test_collector_link.py','../app/server/test_collector_delivery.py','../app/server/test_collector_recording_segments.py')))
release.SOURCES=tuple(dict.fromkeys(release.SOURCES+(
 'native_log_reconnect_package.py','native_log_reconnect_release.py','native_log_reconnect_host.py',
 'native_log_reconnect_form_keepalive.py','test_native_log_reconnect_form_keepalive.py',
 'test_native_log_reconnect.py','test_native_log_reconnect_host.py','test_native_log_reconnect_form.py',
 'test_native_log_reconnect_workers.py','test_native_log_reconnect_staging.py',
 'onboard_logger/native_log_reconnect.c','onboard_logger/build_native_log_reconnect.py')))
REQUIRED={'native-tests-02.txt':28,'worker-tests-01.txt':11,'pc-tests-01.txt':76,'pc-extra-tests-01.txt':28,
          'host-tests-01.txt':13,'form-tests-01.txt':3,'keeper-tests-01.txt':7}


def qualification():
    for mode in ['diagnostic','restore']:package.assets(mode)
    recovery=json.loads((package.RECOVERY/'result.json').read_bytes())
    package.require(recovery['status']=='NEW_7_23_RECOVERY_15_OFFLINE_CASES_PASSED' and recovery['cases']==15 and
        recovery['hardware_access'] is False and recovery['native_exit_code']==0 and
        recovery['preparation_sha256']==package.digest(package.RECOVERY/'preparation.json') and
        recovery['log_sha256']==package.digest(package.RECOVERY/'openocd.log'),'Exact recovery checks required.')
    prepared=json.loads((package.RECOVERY/'preparation.json').read_bytes())
    package.require(prepared['pair_manifest_sha256']==package.digest(package.PAIR/'manifest.json'),'Recovery pair differs.')
    for name,expected in prepared['sources'].items():package.require(package.digest(package.ROOT/name)==expected,'Recovery source drift:'+name)
    for name,expected in prepared['generated'].items():package.require(package.digest(package.RECOVERY/name)==expected,'Recovery fixture drift:'+name)
    record=json.loads(release.QUALIFICATION.read_bytes());source={name:package.digest(package.ROOT/name) for name in release.SOURCES}
    package.require(record['status']=='NATIVE_FRAMED_OWNER_INSTALLER_OFFLINE_QUALIFIED' and record['hardware_contacted'] is False and
        record['encryption_added'] is False and record['target_sha256']==package.TARGET_SHA and record['source_sha256']==source,
        'Complete current-source owner pipeline qualification required.')
    package.require(set(record['proof_sha256'])==set(REQUIRED),'All required checks must be present.')
    for name,count in REQUIRED.items():
        raw=(package.PRIVATE/name).read_bytes();text=raw.decode('utf-8').replace('\r','')
        package.require(sha256(raw).hexdigest()==record['proof_sha256'][name] and ('Ran '+str(count)+' tests in ') in text and
            '\nOK\n' in text and 'FAILED' not in text and 'skipped=' not in text,'Required check failed:'+name)
    return dict(status='NATIVE_FRAMED_OWNER_RELEASE_OFFLINE_QUALIFIED_NOT_INSTALLED',hardware_contacted=False,encryption_added=False,
        pair_manifest_sha256=package.digest(package.PAIR/'manifest.json'),target_sha256=package.TARGET_SHA,baseline_sha256=package.patch.BASE_SHA,
        sectors=[7,23],qualification_sha256=package.digest(release.QUALIFICATION),source_sha256=source,
        recovery_result_sha256=package.digest(package.RECOVERY/'result.json'))
release.qualification=qualification
assets,digest=package.assets,release.digest
_signed_bundle_for_offline_checks=release.bundle
_base_verify=release.verify_release

def _stage_inputs():
    result={}
    for mode in ['diagnostic','restore']:
        item=assets(mode);signature=package.PAIR/mode/(item['name'][:-4]+'.sig')
        result[mode]=dict(name=item['name'],before_sha256=item['before_sha256'],after_sha256=item['after_sha256'],
            payload_sha256=sha256(item['payload']).hexdigest(),signature_sha256=digest(signature))
    return result

def verify_release():
    record=_base_verify()
    readiness=json.loads((package.PRIVATE/'signed-stage-qualification-01.json').read_bytes())
    package.require(readiness['status']=='NATIVE_FRAMED_SIGNED_STAGE_OFFLINE_QUALIFIED' and
        readiness['hardware_contacted'] is False and readiness['target_sha256']==package.TARGET_SHA and
        readiness['release_sha256']==digest(release.RELEASE) and readiness['signatures_sha256']==digest(release.SIGNATURES),
        'Complete actual-package native signature/stage qualification required.')
    package.require(readiness['stage_input_sha256']==_stage_inputs(),'Signed-stage input bytes changed.')
    for name,expected in readiness['native_source_sha256'].items():
        package.require(digest(package.ROOT/name)==expected,'Native verifier fixture source changed:'+name)
    path=package.PRIVATE/'native-sdk-tests-01.txt';raw=path.read_bytes();text=raw.decode('utf-8').replace('\r','')
    package.require(digest(path)==readiness['proof_sha256'] and 'Ran 4 tests in ' in text and '\nOK\n' in text and
        'FAILED' not in text and 'skipped=' not in text,'Native signed-stage checks did not pass.')
    return record

def bundle(mode):
    verify_release()
    return _signed_bundle_for_offline_checks(mode)
def sign():
    # Existing installed owner key and ordinary RSA2048 signature only.
    # No new key, cipher or firmware authentication policy.
    return release.sign()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['seal','sign','check']);a=p.parse_args()
    print({'seal':release.seal,'sign':sign,'check':verify_release}[a.action]()['status'])
