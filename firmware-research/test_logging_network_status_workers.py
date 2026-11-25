"""Fresh status-image worker/loader and unchanged log-delivery ARM checks."""
from hashlib import sha256
from pathlib import Path
import struct
import tempfile
import unittest

import logging_network_status_package as package
import prepare_logging_network_status as status

legacy=package.isolated('test_native_delivery_workers')
legacy.prepare=package.package_adapter()
legacy.flash.BASE=status.BASELINE.read_bytes()


class StatusWorkerTests(legacy.NativeDeliveryWorkerTests):pass


class StatusLoaderTests(legacy.NativeDeliveryLoaderTests):pass


class StatusImageTests(unittest.TestCase):
    def test_complete_candidate_rebuild_and_existing_receiver_profile_remain_valid(self):
        from app.server.collector_listener import image_matches_profile
        from types import SimpleNamespace
        item=package.assets('diagnostic');image=item['after']
        _,_,serial,device,key,_=struct.unpack_from('<III16s32sI',image,0x1f0400)
        image_matches_profile(image,SimpleNamespace(transport='native-file',serial=serial,device=device,secret=key))
        self.assertEqual(status.candidate(item['before'],package.BUILD),image)
        self.assertEqual(sha256(package.assets('restore')['after']).hexdigest(),status.BASE_SHA)

    def test_new_dispatch_still_delivers_and_acknowledges_original_saved_packets(self):
        from app.server.collector_link import DataLink,deliver
        from app.server.collector_store import CollectorProfile,CollectorStore
        from app.server.test_collector_delivery import MID,native_file
        from app.server.test_collector_link import NativePeer
        from onboard_logger.native_delivery_bridge_vm import BridgeVM,BASE
        item=package.assets('diagnostic');image=item['after'];before=item['before']
        _,_,serial,device,key,_=struct.unpack_from('<III16s32sI',image,0x1f0400)
        files={12:native_file(),13:native_file(range(12,24)),14:native_file(range(24,36))}
        old=package.ROOT/'private/native-delivery-20261121/bridge-build-06'
        vm=BridgeVM(old,files,device,key,serial,candidate_image=before)
        # Initialize with the qualified unchanged adapter, then overlay the
        # exact new full image. Requests follow its real dispatch pointer.
        vm.cpu.mem_write(BASE,image)
        peer=NativePeer(image,lambda op,arg:vm.request('rmld_rpc_get' if op==(4826,4) else 'rmld_rpc_ack',arg))
        peer.serial=serial
        with tempfile.TemporaryDirectory(dir=package.PRIVATE) as folder:
            inbox=CollectorStore(Path(folder)/'received.sqlite3')
            result=deliver(DataLink(peer),serial,image,inbox,{device:CollectorProfile(MID,serial,key)})
            self.assertEqual(result,dict(files=2,new_files=2,new_samples=24,duplicate_files=0,empty=True))
            self.assertEqual(inbox.boot_window(MID,serial)[0][0]['samples'],24)
        self.assertFalse(vm.handles);self.assertEqual(vm.files,files)


if __name__=='__main__':unittest.main()
