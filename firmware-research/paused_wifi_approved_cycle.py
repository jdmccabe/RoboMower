"""Fresh fixed cycle with Windows approval before either installation.

Reuses the qualified signed files, fresh native/image gates and filtered
observer. Old claims remain intact. The outer owner holds the temporary rule;
the unchanged connection probe still verifies its candidate before redirect.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import threading

import paused_wifi_filtered_restore as filtered
import paused_wifi_service_probe as callback

install = filtered.install
require,sha = install.require,install.sha
ROOT = install.PRIVATE.parent/'paused-wifi-approved-20261114'
PLAN = ROOT/'cycle-plan.json'
NETWORK = {'bind':'192.168.50.10','client_network':'192.168.1.0/24','port':59747}


def claim(mode,probe_mode='detached'):
    require(mode in install.SPECS and probe_mode == 'detached','Fixed detached pair only')
    return ROOT/(mode+'-attempt.json')


def adapter():
    receipt = install.adapter()
    runner = filtered.adapter()
    runner.PRIVATE,runner.PLAN,runner.claim = ROOT,PLAN,claim
    runner.preparation,runner.upload_proof = prepared,receipt.upload_proof
    return runner


def plan_data():
    install.preparation()
    proof_path=install.ROOT.parent/'docs/verification/paused-wifi-live-cycle-2026-11-14.json'
    proof=json.loads(proof_path.read_text())
    old=proof['trials']['restore']
    old_path=install.ROOT.parent/old['run']/'result.json'
    require(sha(old_path.read_bytes()) == old['result_sha256'],'Prior restored witness changed')
    record=json.loads(old_path.read_text())
    kernel=filtered.adapter().make_kernel(record)
    require(kernel.owned(old_path.parent,record)['after_sha'] == install.BASE_SHA
            and record['stage_retirement_acknowledged'] is True and record['final_login_level'] == '00',
            'Accepted exact prior restore required')
    prior=json.loads(install.PLAN.read_text())
    sources=set(prior['sources'])|set(filtered.SOURCES)|{'paused_wifi_approved_cycle.py','test_paused_wifi_approved_cycle.py'}
    return dict(sources={n:sha((install.ROOT/n).read_bytes()) for n in sorted(sources)},
                install_plan_sha256=sha(install.PLAN.read_bytes()),prior_cycle_proof_sha256=sha(proof_path.read_bytes()),
                delivery_sha256=sha((install.PRIVATE/'upload-result.json').read_bytes()),
                callback=callback.host.prepared(NETWORK),
                scope='One new fixed diagnostic/callback/exact restore. Reuse signed files with full fresh per-activation readback. Approval follows a complete baseline gate, before install. No PIN/motion or replay.')


def prepared():
    require(json.loads(PLAN.read_text()) == plan_data(),'New cycle source/witness/network seal differs')


def save(record):
    callback.host.save(ROOT/'cycle-result.json',record)


async def baseline_gate(runner,record):
    spec=runner.bundle('diagnostic',signed=True)
    kernel=runner.make_kernel(record)
    kernel.no_debugger();kernel.startup.pico_absent()
    device=await kernel.BleakScanner.find_device_by_address(kernel.ADDRESS)
    async with kernel.BleakClient(device,timeout=12,pair=False,winrt={'use_cached_services':False,'address_type':'public'}) as client:
        session=await kernel.linked(client,spec,record)
        try:
            await kernel.fingerprint_image(session,spec['before'],record,'approval_baseline_blocks',lambda:save(record))
            await kernel.fresh_status(session,record)
        finally:await kernel.startup.close(client,session,record)


def approved_rule(rule,network):
    require(rule.process is not None and rule.process.poll() is None,'Approved firewall helper is not active')
    state=json.loads((rule.run/'firewall-state.json').read_text(encoding='utf-8-sig'))
    config=json.loads((rule.run/'test-config.json').read_text())
    require(state.get('phase') == 'ready' and config == {'mode':'private-lan',**network},'Live approved rule/config differs')


async def probe(rule,record):
    # New module namespace; do not mutate the old failed probe or its claim.
    module=install.isolated('paused_wifi_service_probe.py','_approved_cycle_callback')
    host=module.host
    class BorrowedRule:
        def __init__(self,run,network):self.network=network
        async def start(self):approved_rule(rule,self.network)
        async def close(self):pass  # Outer cycle removes the one owned rule.
    host.ScopedFirewall=BorrowedRule
    output=ROOT/'callback';output.mkdir()
    report={'status':'PREPARED_BORROWED_RULE_IDENTITY_PROBE','operator_pin_requests_sent':0,
            'firmware_actions':0,'motion_requests':0,'firewall_cleanup_owned_by_outer_cycle':True}
    try:await host.probe(output,plan_data()['callback'],report)
    finally:record['callback']=report;save(record)


def execute_cycle(record):
    runner=adapter()
    rule=callback.host.ScopedFirewall(ROOT/'firewall',NETWORK)
    primary=None
    try:
        asyncio.run(baseline_gate(runner,record))
        record['status']='WAITING_WINDOWS_APPROVAL_BEFORE_INSTALL';save(record)
        print('WINDOWS_APPROVAL_NOW_NO_INSTALLATION_STARTED',flush=True)
        asyncio.run(rule.start())
        record['status']='WINDOWS_RULE_APPROVED';save(record)
        print('WINDOWS_APPROVED_STARTING_QUALIFIED_FIXED_CYCLE',flush=True)
        require(runner.trial('diagnostic') == 0,'Diagnostic incomplete; no callback or automatic recovery')
        runner.make_kernel({}).require_diagnostic('detached')
        record['diagnostic_verified']=True;save(record)
        asyncio.run(probe(rule,record))
        require(record['callback']['status'] == 'SERVICE_VERSION_PROBE_VERIFIED_CLEAN','Callback not verified')
        require(runner.trial('restore') == 0,'Restore incomplete; preserve its claim')
        record['restore_verified']=True
        record['status']='FIXED_CYCLE_AND_IDENTITY_CALLBACK_VERIFIED'
    except BaseException as error:
        primary=error
        record.update(status='APPROVED_CYCLE_STOPPED_NO_RETRY',error=type(error).__name__+': '+str(error))
    finally:
        try:asyncio.run(rule.close());record['firewall_removed']=True
        except Exception as error:
            record['firewall_cleanup_error']=type(error).__name__+': '+str(error)
            record['status']='APPROVED_CYCLE_CLEANUP_UNCERTAIN'
        save(record)
        print(record['status'],flush=True)
    return 0 if primary is None and record.get('firewall_removed') else 1


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--prepare',action='store_true');action.add_argument('--execute',action='store_true')
    action.add_argument('--restore',action='store_true')
    for flag in ('owner-ready','assembled-safe-space','pico-detached'):parser.add_argument('--'+flag,action='store_true')
    args=parser.parse_args(argv)
    if args.prepare:
        ROOT.mkdir(exist_ok=True)
        with PLAN.open('x') as stream:json.dump(plan_data(),stream,indent=2)
        print('OFFLINE_APPROVAL_FIRST_FIXED_CYCLE_PREPARED')
    elif args.execute or args.restore:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,'Existing owner safe-space/detached readiness required')
        require(Path(sys.executable).resolve() == install.PYTHON.resolve(),'Fixed BLE interpreter required')
        with install.NativeOperationGate(threading.Lock(),install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),install.APP_PRIVATE/'native-activity.lock'):
            prepared()
            name='explicit-restore-driver-attempt.json' if args.restore else 'cycle-attempt.json'
            with (ROOT/name).open('x') as stream:
                json.dump({'plan_sha256':sha(PLAN.read_bytes()),'scope':'One owned action, no replay'},stream)
                stream.flush();os.fsync(stream.fileno())
            if args.restore:return adapter().trial('restore')
            return execute_cycle(dict(status='APPROVAL_FIRST_CYCLE_PREPARED',operator_pin_requests_sent=0,motion_requests=0))
    else:print('OFFLINE_APPROVAL_FIRST_CYCLE_NO_HARDWARE_ACTION')
    return 0


if __name__ == '__main__':raise SystemExit(main())
