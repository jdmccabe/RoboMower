"""Fixed PIN-free logging-access install and exact C1 restore; offline default.

Uses the qualified native installer, signatures, full image checks, 25% power
floor, stopped/paused driver checks, startup review and one-shot ownership.
"""
import json
import inspect
from pathlib import Path

import native_autofota_install as prior
import logging_access_workers as workers
from storage_reply_wait import bind
from record_json import save

host=prior.isolated('native_autofota_install.py','_logging_access_fixed_host')
host.workers=workers
host.PRIVATE=workers.PRIVATE
host.PLAN=host.PRIVATE/'installation-plan-v2.json'
host.PLAN_DIGEST=host.PRIVATE/'installation-plan-v2.sha256'
host.HOST_TESTS=20
host.BASE_SHA=workers.patch.C1_SHA
host.DIAG_SHA=workers.patch.sha(workers.patch.build(workers.before.read_bytes()))
manifest=json.loads((workers.OUTPUT/'manifest.json').read_text())
host.SPECS={mode:(row['payload_filename'],row['sha256'],row['expected_before_sha256'],row['target_sha256'])
            for mode,row in manifest['packages'].items()}
host.EXTRA_SOURCES=tuple(sorted(set(host.EXTRA_SOURCES)|{'logging_access_install.py','test_logging_access_install.py',
                         'logging_access_workers.py','test_logging_access_workers.py','prepare_logging_access.py',
                         'test_logging_access.py','storage_reply_wait.py','test_storage_reply_wait.py','record_json.py'}))
old_adapter=host.adapter


def adapter():
    runner=old_adapter()

    async def current_image(session,record,field,persist):
        image=workers.before.read_bytes()
        host.require(workers.patch.sha(image)==host.BASE_SHA,'Exact current C1 preimage required')
        record[field]=[]
        for index,offset in enumerate(range(0,0x200000,0x4000)):
            if index%16==0:await runner.access.startup.keep_awake(session)
            digest=await runner.access.verifier.read_fingerprint(session,offset)
            host.require(digest==bytes.fromhex(workers.patch.sha(image[offset:offset+0x4000])),
                         'Internal flash differs from current C1')
            record[field].append({'offset':offset,'sha256':digest.hex()})
            if len(record[field])%32==0:persist()
        runner.access.verifier.check_blocks(record[field],image);persist()

    runner.current_image_check=current_image
    original_upload=prior.isolated('collector_read_trial.py','_logging_access_original_upload').upload
    upload_source=inspect.getsource(original_upload)
    state_anchor="record['stopped_state'] == 2"
    host.require(upload_source.count(state_anchor)==1,'Exact original stopped predicate required')
    upload_source=upload_source.replace(state_anchor,"record['stopped_state'] in (2, 5)")
    host.require(host.sha(upload_source.encode())==runner.paused_upload_source_sha256,
                 'Reconstructed upload must match the qualified Paused adapter exactly')
    anchor='await access.image_check(session, record, '
    host.require(upload_source.count(anchor)==1,'Exact existing upload image-check call required')
    upload_source=upload_source.replace(anchor,'await current_image_check(session, record, ')
    exec(compile(upload_source,str(host.ROOT/'collector_read_trial.py')+'[current-C1-preimage]','exec'),runner.__dict__)
    runner.current_upload_source_sha256=host.sha(upload_source.encode())
    def claim_upload():
        host.frozen.frozen.durable_claim(host.PRIVATE/'upload-v2-attempt.json',
            {'plan_sha256':host.sha(host.PLAN.read_bytes()),'scope':'One changed, C1-bound upload; prior pre-file failure is immutable.'})
    runner.admit_upload_attempt=claim_upload
    prior_kernel=runner.make_kernel

    def make_kernel(record):
        kernel=prior_kernel(record)
        kernel.PassiveSession=bind(kernel.PassiveSession)
        kernel.save=save
        return kernel

    runner.make_kernel=make_kernel
    return runner


host.adapter=adapter
old_seal=host.seal_data


def seal_data():
    data=old_seal()
    data.update(status='FIXED_LOGGING_ACCESS_AND_C1_RESTORE_OFFLINE_SEALED',
                current_upload_source_sha256=adapter().current_upload_source_sha256,
                scope='Only exact C1 to read-only logging-access support and exact C1 restore. No collector start, setting/backend change or motion; existing firmware installation gates and ownership retained.')
    return data


host.seal_data=seal_data


def live(action,mode):
    import sys,threading
    host.require(Path(sys.executable).resolve()==host.PYTHON.resolve(),'Fixed BLE interpreter required')
    host.require(action in ('upload','execute') and mode in host.SPECS,'Fixed action and mode required')
    with host.NativeOperationGate(threading.Lock(),host.ReadOnlyJobs(host.APP_PRIVATE/'observations.sqlite3'),host.APP_PRIVATE/'native-activity.lock'):
        host.preparation()
        suffix='-v2' if action=='upload' else ''
        host.frozen.frozen.durable_claim(host.PRIVATE/(action+'-'+mode+'-driver'+suffix+'-attempt.json'),
            {'plan_sha256':host.sha(host.PLAN.read_bytes()),'action':action,'mode':mode,'scope':'One new C1-bound action; never replay old drivers.'})
        runner=host.adapter()
        args=['--upload'] if action=='upload' else ['--execute','--mode',mode]
        return runner.main(args+['--owner-ready','--assembled-safe-space','--pico-detached'])


host.live=live


def __getattr__(name):return getattr(host,name)


if __name__=='__main__':raise SystemExit(host.main())
