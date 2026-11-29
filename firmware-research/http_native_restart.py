"""One normal-owner restart for the verified HTTP image; no firmware/settings."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import http_native_package as package
ROOT=package.ROOT
ORIGINALS={'owner_power_cycle.py': 'a3bd1b0793b335102dc59b1c5ccd834a21c1e9ffc6a753b2c6ec5b61a650708d', 'owner_power_cycle_form.py': '3239107105a0a27a038005e4d6762f332d4f0bcd0e5d4ed3bf0140c91a84c6e6', 'native_delivery_ble_complete.py': '4702963eb984d4491112e172d5f55b67d7c28039840c2a3ddcc640e90c804325', 'logging_network_status_host.py': '4c1a6a0947e0b12ca464c9bddaaa62ba5e8f9c348ac2afca2f2f89945000cf33'}
for name,digest in ORIGINALS.items():
    package.require(sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Pinned restart ancestor changed: '+name)
cycle=package.isolated('owner_power_cycle')
cycle.IMAGE=package.PAIR/'diagnostic/target-full.bin'
cycle.IMAGE_SHA=package.TARGET_SHA
cycle.PRIVATE=package.PRIVATE/'runtime-diagnosis-01/restart-02'
cycle.__file__=__file__
# Keep ordinary owner policy, but use the already-qualified discovered ATT
# flow control and redacted PIN exchange rather than the old unpaced writer.
from native_delivery_ble_complete import FileSession,flow_control
from ble_status import WRITE
paced=package.isolated('logging_network_status_host')
base_session=cycle.CycleSession
class PacedCycleSession(base_session):
    def __init__(self,client):
        super().__init__(client)
        properties=client.services.get_characteristic(WRITE).properties if client is not None else ['write']
        self.flow=flow_control(properties)
        self.inspection={entry for entry in self.allowed if entry[0]==(5826,1)}
    async def exchange(self,*args):return await FileSession.exchange(self,*args)
    async def enter_pin(self):return await paced.PacedInstallSession.enter_pin(self)
cycle.CycleSession=PacedCycleSession
ui=package.isolated('owner_power_cycle_form');ui.cycle=cycle

def expected():
    return dict(helper_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        form_sha256=sha256((ROOT/'owner_power_cycle_form.py').read_bytes()).hexdigest(),
        qualification_sha256=sha256((cycle.PRIVATE/'qualification.json').read_bytes()).hexdigest(),
        preflight_sha256=sha256((cycle.PRIVATE/'public-preflight/result.json').read_bytes()).hexdigest())
def target(run):
    run=run.resolve(strict=True)
    cycle.require(run.is_dir() and run.is_relative_to(cycle.PRIVATE.resolve()),'Prepared private restart form required')
    path=run/'target.json';cycle.require(path.stat().st_size<4096,'Bounded target required')
    document=json.loads(path.read_bytes());q=json.loads((cycle.PRIVATE/'qualification.json').read_bytes())
    p=json.loads((cycle.PRIVATE/'public-preflight/result.json').read_bytes())
    cycle.require(document==expected() and not (run/'cycle').exists(),'Exact unused current-image restart form required')
    cycle.require(q['status']=='OWNER_OPERATOR_POWER_CYCLE_OFFLINE_QUALIFIED_NOT_LIVE' and q['tests']==10 and
        q['source_sha256']['http_native_restart.py']==document['helper_sha256'] and
        p['status']=='PUBLIC_OWNER_CYCLE_PREFLIGHT_VERIFIED_NOT_SENT' and p['image_sha256']==cycle.IMAGE_SHA and
        len(p['blocks'])==128 and not p['pin_submitted_once'] and not p['cycle_may_have_been_sent'],
        'Fresh offline/public qualification required')
    return document
ui.target=target

def execute(pin):
    try:
        target(ui.RUN)
        result=subprocess.run([str(ROOT/'tools/ble-venv/Scripts/python.exe'),'-B',__file__,'--execute','--run',str(ui.RUN/'cycle')],
            input=pin+'\n',capture_output=True,text=True,encoding='utf-8',cwd=ROOT.parent,timeout=220,
            creationflags=subprocess.CREATE_NO_WINDOW)
        pin=None;record=json.loads((ui.RUN/'cycle/result.json').read_bytes())
        ui.form.STATE.update(phase='helper_exited',helperExitCode=result.returncode,status=record['status'],report=str(ui.RUN/'cycle/result.json'))
    except Exception as error:ui.form.STATE.update(phase='launcher_error',errorType=type(error).__name__)
    finally:pin=None;ui.form.save_state()
ui.execute=execute
if __name__=='__main__':
    if '--prepare-form' in sys.argv or '--serve-form' in sys.argv:
        p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prepare-form',action='store_true');p.add_argument('--serve-form',action='store_true');p.add_argument('--run',required=True,type=Path);a=p.parse_args()
        if a.prepare_form:
            cycle.require(a.run.resolve().is_relative_to(cycle.PRIVATE.resolve()),'Private restart form required')
            a.run.mkdir(parents=True,exist_ok=False)
            with (a.run/'target.json').open('x') as f:json.dump(expected(),f,indent=2)
            target(a.run);print('ONE_USE_CURRENT_IMAGE_RESTART_FORM_PREPARED')
        else:ui.main(a.run)
    else:raise SystemExit(cycle.main())
