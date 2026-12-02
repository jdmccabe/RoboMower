"""Ordinary owner install/read/restore for complete native framed7/23; offline by default."""
import argparse
from pathlib import Path
import struct
import sys
import native_log_reconnect_package as package
import native_log_reconnect_release as release
from owner_package_transfer import FixedPackageFiles,transfer
host=package.isolated('logging_network_status_host')
host.package,host.release,host.__file__=package,release,__file__
install,update=host.install,host.update
install.package,install.PRIVATE,install.__file__=release,package.PRIVATE,__file__
update.install,update.PRIVATE,update.__file__=install,package.PRIVATE,__file__
# The complete update and matching restore are both normal immutable uploads.
install.FixedPackageFiles,install.transfer=FixedPackageFiles,transfer
def admit(state,role,*,files_only=False):
    checked=dict(state)
    if files_only:
        install.owner.require(state.get('connection') in (0,1,2),'Unknown transport state during file copy.')
        checked['connection']=0
    # The ordinary owner policy already requires a typed0/1 preference and
    # role0 for public preflight or role1 after the one normal PIN login.
    # Preserve the preference;never require or write a security-setting change.
    install.owner.admit(checked,role)
install.admit=admit
host.GET,host.ARGUMENT=(4826,4),struct.pack('<2I',0x4C485432,64)
FIELDS=('magic','version','phase','owned','error','last_event','pending_operation','network_state','source_phase',
        'attempts','ack_cursor','source_error','close_ack','yielded','backend_state','cycle')

def decode(raw):
    package.require(len(raw)==68,'Exact native framed status width required.')
    values=struct.unpack('<17I',raw)
    package.require(values[:3]==(64,0x31544852,2),'Native framed status schema differs.')
    result=dict(zip(FIELDS,values[1:]))
    package.require(result['phase'] in (0,1,2,5,6) and result['owned']<=1 and result['pending_operation']<=2 and
        result['source_phase']<=5 and result['close_ack']<=1 and result['yielded']<=1,'Native framed status bounds differ.')
    result['atomic_snapshot']=False
    return result
host.decode=decode
if __name__=='__main__':
    if '--activate-plan' in sys.argv:
        import json
        sys.path.insert(0,str(package.ROOT.parent))
        from app.server.collector_plan import activate
        p=argparse.ArgumentParser(description='Activate the PC receiver after independent complete readback; no mower access.')
        p.add_argument('--activate-plan',action='store_true');p.add_argument('--readback',required=True,type=Path)
        a=p.parse_args();release.bundle('diagnostic')
        print(json.dumps(activate(package.ROOT.parent/'app/private/onboard',package.assets('diagnostic')['after'],
            json.loads(a.readback.read_bytes()),package.INSTALL_BEFORE_SHA)))
    elif '--read' in sys.argv:
        p=argparse.ArgumentParser(description=__doc__);p.add_argument('--read',action='store_true');p.add_argument('--run',type=Path,required=True)
        a=p.parse_args();raise SystemExit(host.read_once(a.run))
    elif '--prepare-form' in sys.argv or '--serve-form' in sys.argv:
        p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prepare-form',action='store_true');p.add_argument('--serve-form',action='store_true')
        p.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic');p.add_argument('--run',type=Path,required=True);a=p.parse_args()
        if a.prepare_form:update.prepare(a.run,a.mode);print('HTTP_NATIVE_OWNER_FORM_PREPARED_NOT_OPENED')
        else:update.serve(a.run)
    else:raise SystemExit(install.main())
