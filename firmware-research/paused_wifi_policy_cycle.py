"""Fresh approval-first cycle with a process-scoped PowerShell policy option.

The frozen helper and all firmware/transport gates stay unchanged. The new
launcher supplies ExecutionPolicy Bypass to its one elevated child and waits
up to five minutes for approval. It changes no persistent Windows policy.
"""
import inspect
import textwrap

import paused_wifi_approved_cycle as prior

install=prior.install
controller=install.isolated('paused_wifi_approved_cycle.py','_policy_corrected_wifi_cycle')
controller.ROOT=install.PRIVATE.parent/'paused-wifi-policy-20261114'
controller.PLAN=controller.ROOT/'cycle-plan.json'
controller.callback=install.isolated('paused_wifi_service_probe.py','_policy_corrected_callback')
frozen=controller.callback.host

START_SOURCE=textwrap.dedent(inspect.getsource(frozen.ScopedFirewall.start))
ANCHOR="$arguments=@('-NoProfile','-NonInteractive','-File',"
install.require(START_SOURCE.count(ANCHOR)==START_SOURCE.count('range(120)')==1,'Exact frozen child/poll anchors required')
START_SOURCE=START_SOURCE.replace(ANCHOR,"$arguments=@('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',").replace('range(120)','range(600)')
namespace=dict(frozen.__dict__)
exec(compile(START_SOURCE,str(install.ROOT/'stock_wifi_service_probe.py')+'[process-policy-and-approval-wait]','exec'),namespace)
PolicyFirewall=type('PolicyFirewall',(frozen.ScopedFirewall,),{'start':namespace['start']})
frozen.ScopedFirewall=PolicyFirewall

original_plan_data=controller.plan_data


def plan_data():
    result=original_plan_data()
    for name in ('paused_wifi_policy_cycle.py','test_paused_wifi_policy_cycle.py','request_wifi_approval.ps1'):
        result['sources'][name]=install.sha((install.ROOT/name).read_bytes())
    result['approval_launcher']={'source_sha256':install.sha(START_SOURCE.encode()),'child_policy':'Bypass for this process only',
                                 'maximum_approval_wait_seconds':300,'helper_lifetime_minutes':20,'automatic_launch_retries':0}
    return result


controller.plan_data=plan_data


if __name__=='__main__':raise SystemExit(controller.main())
