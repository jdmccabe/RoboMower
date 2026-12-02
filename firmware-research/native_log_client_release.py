"""Seal/sign the complete framed logging pair with the existing owner key."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import native_log_client_package as package
release=package.isolated('native_delivery_bundle')
release.PRIVATE=package.PRIVATE;release.PAIR,release.BUILD,release.RECOVERY=package.PAIR,package.BUILD,package.RECOVERY
release.QUALIFICATION,release.RELEASE,release.SIGNATURES=(package.PRIVATE/n for n in ['installer-qualification-04.json','release-04.json','release-signatures-04.json'])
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
REQUIRED={'native-tests-03-epoch.txt':19,'worker-tests-04-epoch.txt':11,'pc-tests-03-reconnect.txt':76,'pc-extra-tests-03-reconnect.txt':28,'host-tests-03-epoch.txt':13,'form-tests-03-epoch.txt':3}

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
    previous=package.PRIVATE/'installer-qualification-02.json'
    prior=json.loads(previous.read_bytes())
    delta={name for name in set(source)|set(prior['source_sha256']) if source.get(name)!=prior['source_sha256'].get(name)}
    package.require(delta=={'native_log_client_release.py','../app/server/collector_store.py','../app/server/test_collector_recording_segments.py','../app/server/collector_http.py','../app/server/collector_plan.py','../app/server/test_collector_plan.py'}
        and record['previous_qualification_sha256']==package.digest(previous)
        and record['unchanged_signed_inputs']==_stage_inputs(),
        'Only the freshly checked PC recording-segment/exact-image compatibility and evidence binding may differ;firmware/owner pipeline bytes must stay unchanged.')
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
    readiness=json.loads((package.PRIVATE/'signed-stage-qualification-04.json').read_bytes())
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
def sign_or_reuse():
    # The firmware/payloads did not change when the host stopped requiring
    # PIN-off. Rebind their existing signatures to this stricter source seal;
    # never overwrite a signature or silently create a different key.
    _base_verify()
    package.require(not release.SIGNATURES.exists(),'Preserve the existing signature receipt.')
    old=json.loads((package.PRIVATE/'release-signatures.json').read_bytes())
    package.require(old['status']=='OWNER_LOGGING_PAIR_SIGNED_NOT_UPLOADED' and old['owner_public_sha256']==release.PUBLIC_SHA,
        'Exact existing owner signatures required.')
    key=release.public_key()
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    result=dict(status=old['status'],hardware_contacted=False,release_sha256=digest(release.RELEASE),
        owner_public_sha256=release.PUBLIC_SHA,packages={},reused_from_sha256=digest(package.PRIVATE/'release-signatures.json'))
    for mode in ['diagnostic','restore']:
        item=assets(mode);signature=(package.PAIR/mode/(item['name'][:-4]+'.sig')).read_bytes()
        expected=dict(name=item['name'],payload_sha256=sha256(item['payload']).hexdigest(),signature_sha256=sha256(signature).hexdigest())
        package.require(old['packages'][mode]==expected and len(signature)==256,'Existing signature bytes differ.')
        key.verify(signature,item['payload'],padding.PKCS1v15(),hashes.SHA256());result['packages'][mode]=expected
    with release.SIGNATURES.open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2);stream.write('\n')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['seal','sign','check']);a=p.parse_args()
    print({'seal':release.seal,'sign':sign_or_reuse,'check':verify_release}[a.action]()['status'])
