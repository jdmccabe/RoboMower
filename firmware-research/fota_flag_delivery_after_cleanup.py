"""One changed delivery after verified removal of obsolete archived sources.

Preserves the original failed claim/result. Same signed bytes and all admission
gates; records actual write acknowledgements and bounds the full pair to600s.
No staging, firmware activation, endpoint, PIN, GC or motion operation.
"""
import argparse
from collections import deque
import inspect
import json
from pathlib import Path
import struct
import sys
import threading
from types import SimpleNamespace

import fota_flag_snapshot_install as host
import retire_paused_wifi_sources as retirement

PLAN = host.PRIVATE/'delivery-after-cleanup-plan.json'
FAILED = host.PRIVATE/'upload-20261114T184932673157Z/result.json'
SOURCES = ('fota_flag_delivery_after_cleanup.py','test_fota_flag_delivery_after_cleanup.py',
           'retire_paused_wifi_sources.py','test_retire_paused_wifi_sources.py')


def template(contents):
    module = host.legacy.prior.delivery.template(contents)
    original = module.upload

    def upload(rpc, payloads, report, persist, verify_readback=True):
        tail = deque(maxlen=8)
        writes = 0

        def observed(major,minor,data):
            nonlocal writes
            result,body = rpc(major,minor,data)
            row = {'operation':[major,minor], 'input_bytes':len(data), 'result':result, 'output_bytes':len(body)}
            if (major,minor)==(4826,5):
                writes += 1
                row.update(expected_written=int.from_bytes(data[4:8],'little'),reply_hex=body.hex())
                report['last_write_ack'] = dict(row)
            elif (major,minor)==(4956,0) and result==0 and len(body)==28:
                report['volume_before'] = dict(zip(('total','used','blocks','free_blocks','allocated_pages','deleted_pages','retval'),struct.unpack('<6Ii',body)))
            elif (major,minor)==(4826,26) and result==0 and len(body)==4:
                report['maximum_write_payload'] = int.from_bytes(body,'little')
            tail.append(row)
            report['rpc_tail'] = list(tail)
            if (major,minor)==(4826,5) and (writes%16==0 or result!=0 or body!=data[4:8]):
                persist()
            return result,body

        return original(observed,payloads,report,persist,verify_readback=verify_readback)

    module.upload = upload
    return module


def adapted_file_job():
    module = host.isolated('ble_pinless_transfer.py','_fixed_pair_600s_file_job')
    source = inspect.getsource(module.file_job)
    anchor = 'deadline=time.monotonic()+240'
    host.require(source.count(anchor)==1, 'Exact bounded file-job deadline required')
    source = source.replace(anchor,'deadline=time.monotonic()+600')
    exec(compile(source,str(host.ROOT/'ble_pinless_transfer.py')+'[fixed-600s-budget]','exec'),module.__dict__)
    return module.file_job,host.sha(source.encode())


def adapter():
    runner = host.adapter()
    runner.delivery = SimpleNamespace(template=template)
    runner.file_job,_ = adapted_file_job()

    def claim():
        host.frozen.frozen.durable_claim(host.PRIVATE/'delivery-after-cleanup-attempt.json',
                                         {'plan_sha256':host.sha(PLAN.read_bytes()),'previous_failure_sha256':host.sha(FAILED.read_bytes())})
    runner.admit_upload_attempt = claim
    return runner


def plan_data():
    host.preparation()
    checks = {}
    for name,count in (('source-retirement-checks.txt',5),('observed-delivery-checks.txt',3)):
        raw = (host.PRIVATE/name).read_bytes()
        text = raw.decode().replace('\r\n','\n')
        host.require(f'Ran {count} tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                     'Matching passing cleanup/delivery checks required')
        checks[name] = host.sha(raw)
    old = json.loads(FAILED.read_text())
    host.require(old['status']=='DELIVERY_STOPPED_NOT_STAGED_NO_RETRY'
                 and old['error']=='RuntimeError: Write acknowledgement differs; no retry'
                 and old['delivery']['failure_files_removed_verified'] is True and old['final_login_level']==0
                 and old['delivery']['installer_staged'] is False and old['delivery']['reset_requested'] is False,
                 'Only the preserved cleaned delivery failure is admitted')
    cleanup_path = retirement.ROOT/'result.json'
    cleanup = json.loads(cleanup_path.read_text())
    expected = retirement.contents()
    retirement.verified_sources(cleanup,expected)
    host.require(cleanup['status']=='FOUR_OBSOLETE_ARCHIVED_SOURCES_REMOVED_VERIFIED'
                 and set(cleanup['removed_verified'])==set(expected) and cleanup['final_login_level']==0
                 and cleanup['volume_after']['used'] < cleanup['volume_before']['used']
                 and cleanup['firmware_actions']==cleanup['settings_writes']==cleanup['service_authentication_attempts']==0,
                 'Verified changed storage state required; no unchanged replay')
    host.adapter().make_kernel({}).verifier.check_blocks(cleanup['baseline_blocks'],host.adapter().bundle('diagnostic')['before'])
    for mode in host.SPECS:
        adapter().bundle(mode,signed=True)
    return dict(status='REVIEWED_STORAGE_CHANGED_FIXED_DELIVERY',
                source_sha256={name:host.sha((host.ROOT/name).read_bytes()) for name in SOURCES},
                check_sha256=checks, original_plan_sha256=host.sha(host.PLAN.read_bytes()), failed_result_sha256=host.sha(FAILED.read_bytes()),
                cleanup_result_sha256=host.sha(cleanup_path.read_bytes()), adapted_file_job_sha256=adapted_file_job()[1],
                scope='One fresh gated delivery of the unchanged exact four signed files after verified obsolete-source cleanup. No stage/restart. Original failure remains archived.',
                limits='Storage pressure is a hypothesis. The original failed write acknowledgement was not captured. New delivery preserves actual result/body and retains full byte verification.')


def prepared():
    host.require(json.loads(PLAN.read_text())==plan_data(), 'Delivery source/witness seal differs')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare',action='store_true')
    action.add_argument('--upload',action='store_true')
    args = parser.parse_args(argv)
    if args.prepare:
        with PLAN.open('x') as f:json.dump(plan_data(),f,indent=2)
        print('OFFLINE_STORAGE_CHANGED_DELIVERY_SEALED')
    elif args.upload:
        host.require(Path(sys.executable).resolve()==host.PYTHON.resolve(), 'Fixed BLE interpreter required')
        with host.NativeOperationGate(threading.Lock(),host.ReadOnlyJobs(host.APP_PRIVATE/'observations.sqlite3'),host.APP_PRIVATE/'native-activity.lock'):
            prepared()
            return adapter().main(['--upload','--owner-ready','--assembled-safe-space','--pico-detached'])
    else:
        print('OFFLINE_STORAGE_CHANGED_DELIVERY_NO_ACTION')
    return 0


if __name__=='__main__':raise SystemExit(main())
