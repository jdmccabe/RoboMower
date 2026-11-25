"""Continue only unstarted phases after the preserved read-only preflight loss.

Uses the existing owner-approved rule. Never replays the failed outer cycle;
each phase and each native activation retain separate exclusive claims.
"""
import argparse
import asyncio
import json
import os
import re
import subprocess
import threading

from paused_wifi_policy_cycle import controller

install=controller.install
require,sha=install.require,install.sha
ROOT=controller.ROOT
PLAN=ROOT/'phase-continuation-plan.json'
RULE=install.PRIVATE.parent/'owner-wifi-approval-20261114/firewall'


def review_data():
    controller.prepared()
    failed=json.loads((ROOT/'cycle-result.json').read_text())
    counts=failed['outgoing_rpc_counts']
    require(failed['status']=='APPROVED_CYCLE_STOPPED_NO_RETRY' and failed['error']=='TimeoutError: '
            and len(failed['approval_baseline_blocks'])==122 and failed['firewall_removed'] is True
            and not any(counts.get(op) for op in ('4664/10','4664/11','4826/2','4842/1','4842/2','4562/0'))
            and failed.get('diagnostic_verified') is None,'Only the captured public-read-only preflight stop is admitted')
    return {'cycle_plan_sha256':sha(controller.PLAN.read_bytes()),'failed_preflight_sha256':sha((ROOT/'cycle-result.json').read_bytes()),
            'rule_config_sha256':sha((RULE/'test-config.json').read_bytes()),
            'sources':{n:sha((install.ROOT/n).read_bytes()) for n in ('paused_wifi_policy_phases.py','test_paused_wifi_policy_phases.py')},
            'scope':'Unstarted exact diagnostic, one callback on already-approved rule, and exact restore. Fresh per-phase native gates; no failed cycle replay.'}


def ready_rule():
    state=json.loads((RULE/'firewall-state.json').read_text(encoding='utf-8-sig'))
    require(state.get('phase')=='ready' and type(state.get('pid')) is int
            and re.fullmatch(r'MowerLanTest-[0-9a-f]{32}',state.get('ruleName','')),'Expected live owned rule receipt required')
    require(json.loads((RULE/'test-config.json').read_text())=={'mode':'private-lan',**controller.NETWORK},'Rule network differs')
    command=("$ErrorActionPreference='Stop'; $r=Get-NetFirewallRule -Name '"+state['ruleName']+"'; "
             "$p=$r | Get-NetFirewallPortFilter; $a=$r | Get-NetFirewallAddressFilter; $x=$r | Get-NetFirewallApplicationFilter; "
             "[pscustomobject]@{enabled=[string]$r.Enabled;action=[string]$r.Action;direction=[string]$r.Direction;port=[string]$p.LocalPort;"
             "local=@($a.LocalAddress);remote=@($a.RemoteAddress);program=$x.Program} | ConvertTo-Json -Compress")
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],capture_output=True,text=True,check=True,timeout=20)
    actual=json.loads(result.stdout)
    require(actual['enabled']=='True' and actual['action']=='Allow' and actual['direction']=='Inbound'
            and actual['port']==str(controller.NETWORK['port']) and actual['local']==[controller.NETWORK['bind']]
            and actual['remote']==['LocalSubnet'] and actual['program'].lower()==str(install.PYTHON).lower(),
            'Effective owned rule does not match the approved program/address/port/subnet')
    return state


class ExistingRule:
    def __init__(self,run,network):
        require(network==controller.NETWORK,'Exact sealed network required')
        self.name=None
    async def start(self):self.name=ready_rule()['ruleName']
    async def close(self):
        state=json.loads((RULE/'firewall-state.json').read_text(encoding='utf-8-sig'))
        require(self.name is None or state.get('ruleName')==self.name,'Foreign rule change; preserve it')
        (RULE/'stop-firewall').touch(exist_ok=True)
        for _ in range(20):
            state=json.loads((RULE/'firewall-state.json').read_text(encoding='utf-8-sig'))
            if state.get('phase')=='removed' and not state.get('cleanupError'):return
            await asyncio.sleep(.5)
        raise RuntimeError('Owned firewall removal not verified')


async def probe():
    module=install.isolated('paused_wifi_service_probe.py','_continued_policy_callback')
    host=module.host
    host.ScopedFirewall=ExistingRule
    run=ROOT/'continued-callback';run.mkdir()
    report={'operator_pin_requests_sent':0,'firmware_actions':0,'motion_requests':0}
    await host.probe(run,controller.plan_data()['callback'],report)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--review',action='store_true');action.add_argument('--execute',choices=('diagnostic','probe','restore'))
    for flag in ('owner-ready','assembled-safe-space','pico-detached'):parser.add_argument('--'+flag,action='store_true')
    args=parser.parse_args(argv)
    if args.review:
        with PLAN.open('x') as f:json.dump(review_data(),f,indent=2)
        print('OFFLINE_UNSTARTED_PHASES_REVIEWED')
    elif args.execute:
        require(args.owner_ready and args.assembled_safe_space and args.pico_detached,'Existing owner detached safe-space setup required')
        require(__import__('pathlib').Path(__import__('sys').executable).resolve()==install.PYTHON.resolve(),'Fixed BLE interpreter required')
        with install.NativeOperationGate(threading.Lock(),install.ReadOnlyJobs(install.APP_PRIVATE/'observations.sqlite3'),install.APP_PRIVATE/'native-activity.lock'):
            require(json.loads(PLAN.read_text())==review_data(),'Continuation source/witness seal differs')
            with (ROOT/(args.execute+'-phase-driver-attempt.json')).open('x') as f:
                json.dump({'continuation_plan_sha256':sha(PLAN.read_bytes())},f);f.flush();os.fsync(f.fileno())
            runner=controller.adapter()
            if args.execute=='diagnostic':ready_rule();return runner.trial('diagnostic')
            if args.execute=='restore':return runner.trial('restore')
            runner.make_kernel({}).require_diagnostic('detached')
            result=asyncio.run(probe());print(result['status'])
    else:print('OFFLINE_PHASE_CONTINUATION_NO_ACTION')
    return 0


if __name__=='__main__':raise SystemExit(main())
