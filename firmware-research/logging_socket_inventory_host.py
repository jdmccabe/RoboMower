"""Ordinary one-use owner-PIN install/restore, preserving the retained baseline."""
import argparse
from pathlib import Path
import sys
import logging_socket_inventory_package as package
import logging_socket_inventory_release as release
import owner_retained_pair_transfer as retained

host=package.isolated('logging_network_status_host')
host.package,host.release,host.__file__=package,release,__file__
install,update=host.install,host.update
install.package,install.PRIVATE,install.__file__=release,package.PRIVATE,__file__
update.install,update.PRIVATE,update.__file__=install,package.PRIVATE,__file__

def package_files(files,*,verify_only=False):
    name=package.assets('restore')['name']
    install.owner.require(name=='cxu-b02c43fd088db45b.bin','Only the already verified exact baseline pair may be retained.')
    return retained.RetainedPairFiles(files,(name,name[:-4]+'.sig'),verify_only=verify_only)

install.FixedPackageFiles,install.transfer=package_files,retained.transfer

if __name__=='__main__':
    if '--prepare-form' in sys.argv or '--serve-form' in sys.argv:
        p=argparse.ArgumentParser(description=__doc__)
        p.add_argument('--prepare-form',action='store_true');p.add_argument('--serve-form',action='store_true')
        p.add_argument('--mode',choices=('diagnostic','restore'),default='diagnostic')
        p.add_argument('--run',type=Path,required=True);a=p.parse_args()
        if a.prepare_form:update.prepare(a.run,a.mode);print('SOCKET_INVENTORY_FORM_PREPARED_NOT_OPENED')
        else:update.serve(a.run)
    else:raise SystemExit(install.main())
