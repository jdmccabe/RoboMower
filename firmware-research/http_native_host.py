"""Ordinary owner install/read/restore for fixed native HTTP7/23; no default I/O."""
import argparse
from pathlib import Path
import struct
import sys
import http_native_package as package
import http_native_release as release
import owner_retained_pair_transfer as retained
host=package.isolated('logging_network_status_host')
host.package,host.release,host.__file__=package,release,__file__
install,update=host.install,host.update
install.package,install.PRIVATE,install.__file__=release,package.PRIVATE,__file__
update.install,update.PRIVATE,update.__file__=install,package.PRIVATE,__file__
# Retain only the identical, byte-verified7/23 baseline restore already copied
# during v1. Never substitute the incompatible old5/23 restore.
def package_files(files,*,verify_only=False):
    restore=package.assets('restore');name=restore['name']
    package.require(name=='cxu-3d5dc10c4962f015.bin' and
        package.digest(package.PAIR/'restore'/name)=='cadcfb62fdbf7c0e7accde3a89893396b9d5b6269884deff7b175dbadf6d30b2',
        'Only the identical qualified7/23 restore may be retained.')
    return retained.RetainedPairFiles(files,(name,name[:-4]+'.sig'),verify_only=verify_only)
install.FixedPackageFiles,install.transfer=package_files,retained.transfer
host.GET,host.ARGUMENT=(4826,4),struct.pack('<2I',0x4C485432,64)
FIELDS=('magic','version','phase','owned','error','root_id','root_state','network_state','rx_count',
        'attempts','completed_files','http_error','close_ack','yielded','backend_state','cycle')
def decode(raw):
    package.require(len(raw)==68,'Exact native HTTP status width required.')
    values=struct.unpack('<17I',raw)
    package.require(values[:3]==(64,0x31544852,1),'Native HTTP status schema differs.')
    result=dict(zip(FIELDS,values[1:]))
    package.require(result['phase']<=6 and result['owned']<=1 and result['rx_count']<=768 and
                    result['close_ack']<=1 and result['yielded']<=1,'Native HTTP status bounds differ.')
    result['atomic_snapshot']=False
    return result
host.decode=decode
if __name__=='__main__':
    if '--read' in sys.argv:
        p=argparse.ArgumentParser(description=__doc__);p.add_argument('--read',action='store_true');p.add_argument('--run',type=Path,required=True)
        a=p.parse_args();raise SystemExit(host.read_once(a.run))
    elif '--prepare-form' in sys.argv or '--serve-form' in sys.argv:
        p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prepare-form',action='store_true');p.add_argument('--serve-form',action='store_true')
        p.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic');p.add_argument('--run',type=Path,required=True);a=p.parse_args()
        if a.prepare_form:update.prepare(a.run,a.mode);print('HTTP_NATIVE_OWNER_FORM_PREPARED_NOT_OPENED')
        else:update.serve(a.run)
    else:raise SystemExit(install.main())
