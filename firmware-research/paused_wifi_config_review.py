"""Separate review of a requested config shutdown without a countdown log.

Requires both Main starts, every ordered native config/power request, shutdown
preparation and a stable minute. Does not infer countdown timing/reset source.
Fresh target verification and every activation/retirement gate remain intact.
"""
import argparse
import asyncio
import gzip
import json
import os
from pathlib import Path
import struct
import sys
import threading

from paused_wifi_policy_cycle import controller
import paused_wifi_standby_postcheck as prior

install=controller.install
require,sha=install.require,install.sha
PLAN=controller.ROOT/'configuration-review-plan.json'
KIND='AUTO_CONFIG_REQUEST_AND_SHUTDOWN_PREPARE_TWO_MAIN_STARTS'


def classify(run,record):
    original=prior.classify(run,record)
    if prior.accepted(original):return original
    refused=lambda reason:dict(kind='UNEXPLAINED_STARTUP_SEQUENCE',reason=reason)
    if record.get('stable_version_checks',0)<12:return refused('Stable minute missing')
    events=[]
    for entry in sorted(record.get('downloaded_logs',[]),key=lambda e:int(prior.frozen.NAME.fullmatch(e['name'])[1])):
        raw=(Path(run)/entry['name'].replace('/','__')).read_bytes()
        require(len(raw)==entry['bytes'] and sha(raw)==entry['sha256'],'Changed archived log')
        text=gzip.decompress(raw).decode(errors='replace')
        events.extend(dict(file=entry['name'],line_number=n,line=line) for n,line in enumerate(text.splitlines(),1))
    starts=[i for i,e in enumerate(events) if prior.frozen.BOOT in e['line']]
    if len(starts)!=2:return refused('Exactly two Main starts required for this review')
    position=starts[0];evidence=[events[position]]
    for kind,needle in prior.frozen.CHAIN[:-1]:
        found=next((i for i in range(position+1,starts[1]) if events[i]['line'].endswith(needle)),None)
        if found is None:return refused('Missing ordered '+kind)
        evidence.append(dict(events[found],event=kind));position=found
    if any('/SystemRestart.c/175/' in e['line'] for e in events[starts[0]+1:starts[1]]):
        return refused('Additional software restart inside the configuration window')
    evidence.append(events[starts[1]])
    return dict(kind=KIND,main_starts=2,evidence=evidence,
                countdown_log_observed=False,reset_source_register_read=False,
                limits='Native config/power-cycle request and shutdown preparation are logged. Countdown ticks/timing and exact reset source are not established.')


def accepted(value):return prior.accepted(value) or value.get('kind')==KIND


def run_path():
    run=Path(json.loads(controller.claim('diagnostic').read_text())['run']).resolve(strict=True)
    require(run.parent==controller.ROOT.resolve(),'Current fixed cycle required')
    return run


def plan_data():
    controller.prepared();run=run_path()
    raw=(run/'configuration-review-original.json').read_bytes();record=json.loads(raw)
    counts=record['outgoing_rpc_counts']
    require(record['status']=='STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY'
            and record['operator_pin_requests_sent']==0 and record['stage_acknowledged'] is True
            and record['restart_frame_transmitted'] is True
            and counts.get('4842/1')==counts.get('4562/0')==1 and not counts.get('4842/2'),
            'Only the owned unretired startup-classifier stop is admitted')
    classification=classify(run,record)
    require(classification['kind']==KIND,'Complete ordered config request/shutdown sequence required')
    return dict(original_result_sha256=sha(raw),cycle_plan_sha256=sha(controller.PLAN.read_bytes()),
                source_sha256={n:sha((install.ROOT/n).read_bytes()) for n in ('paused_wifi_config_review.py','test_paused_wifi_config_review.py')},
                classification=classification,scope='Fresh exact-image verification and one owned retirement, followed by separately claimed exact restore. No diagnostic replay or inferred countdown timing.')


def prepared():
    require(json.loads(PLAN.read_text())==plan_data(),'Review source/witness seal differs')
    current=json.loads((run_path()/'result.json').read_text())
    if current['status']=='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED':
        require(current.get('configuration_review_plan_sha256')==sha(PLAN.read_bytes())
                and current['stage_retirement_acknowledged'] is True and current['final_login_level']=='00','Foreign/incomplete reviewed completion')
    else:require(sha((run_path()/'result.json').read_bytes())==json.loads(PLAN.read_text())['original_result_sha256'],'Failed result changed')


def adapter():
    runner=controller.adapter();old=runner.make_kernel
    def make_kernel(record):
        kernel=old(record);kernel.config_cycle=sys.modules[__name__]
        record['configuration_review_plan_sha256']=sha(PLAN.read_bytes())
        return kernel
    runner.make_kernel,runner.preparation=make_kernel,prepared
    return runner


async def finish():
    run=run_path();record=json.loads((run/'result.json').read_text());record['initial_postcheck_error']=record.pop('error')
    record['startup_classification']=classify(run,record)
    output=run/'configuration-review-retirement.json'
    persist=lambda:prior.completion.save(output,record)
    kernel=adapter().make_kernel(record);base=kernel.PassiveSession
    class CompletionOnly(base):
        def prepare_request(self,packet):
            if packet[8]==1 and len(packet)>=20 and packet[10]==0:
                require(struct.unpack_from('<HH',packet,12) not in ((4842,1),(4562,0)),'Completion cannot stage or restart')
            return super().prepare_request(packet)
    kernel.PassiveSession=CompletionOnly
    record['status']='CONFIGURATION_REVIEW_RETIREMENT_PENDING';persist()
    try:
        await kernel.verify_and_retire(run,adapter().bundle('diagnostic',signed=True),record,persist)
        require(record['stage_retirement_acknowledged'] is True and record['final_login_level']=='00','Retirement/logout not verified')
        record.update(status='SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED',full_image_verified_by_block_fingerprints=True)
        persist();prior.completion.save(run/'result.json',record);return 0
    except Exception as error:
        record.update(status='CONFIGURATION_REVIEW_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error));persist();return 1
    finally:print(record['status'])


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--review',action='store_true');action.add_argument('--finish',action='store_true');action.add_argument('--restore',action='store_true')
    for flag in ('owner-ready','assembled-safe-space','pico-detached'):parser.add_argument('--'+flag,action='store_true')
    args=parser.parse_args(argv)
    if args.review:
        run=run_path()
        with (run/'configuration-review-original.json').open('xb') as f:f.write((run/'result.json').read_bytes())
        with PLAN.open('x') as f:json.dump(plan_data(),f,indent=2)
        print('OFFLINE_REQUESTED_CONFIG_REVIEWED')
    elif args.finish or args.restore:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,'Current owner detached safe-space setup required')
        require(Path(sys.executable).resolve()==install.PYTHON.resolve(),'Fixed BLE interpreter required')
        with install.NativeOperationGate(threading.Lock(),install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),install.APP_PRIVATE/'native-activity.lock'):
            prepared()
            with (controller.ROOT/('config-finish-attempt.json' if args.finish else 'config-restore-driver-attempt.json')).open('x') as f:
                json.dump({'review_plan_sha256':sha(PLAN.read_bytes())},f);f.flush();os.fsync(f.fileno())
            if args.restore:return adapter().trial('restore')
            kernel=adapter().make_kernel({});kernel.no_debugger();kernel.startup.pico_absent()
            return asyncio.run(finish())
    else:print('OFFLINE_REQUESTED_CONFIG_REVIEW_NO_ACTION')
    return 0


if __name__=='__main__':raise SystemExit(main())
