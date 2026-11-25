"""Unencrypted native gzip delivery, compiled ARM + real PC inbox, offline."""
from http.client import HTTPConnection
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.server.collector_protocol import HEADER,MEDIA_TYPE,decode_file,encode_file,verify_ack
from app.server.collector_store import CollectorProfile,CollectorStore
from app.server.onboard_receiver import server
from app.server.onboard_store import DeviceProfile,OnboardStore
from app.server.test_collector_delivery import DEVICE,KEY,MID,SERIAL,native_file
from onboard_logger.native_delivery_vm import DeliveryVM,CONTEXT,OUTPUT

BUILD=os.environ.get('NATIVE_DELIVERY_BUILD')


@unittest.skipUnless(BUILD,'Set the exact uninstalled NATIVE_DELIVERY_BUILD path')
class NativeDeliveryTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parent/'private/native-delivery-20261121'
        folder=tempfile.TemporaryDirectory(dir=root);self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'inbox.sqlite3';self.store=CollectorStore(self.path)
        self.profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY)}

    def vm(self,files):
        vm=DeliveryVM(BUILD,files);vm.initialize(DEVICE,KEY,SERIAL);return vm

    def test_native_gzip_bytes_are_not_encrypted_and_match_pc_framing(self):
        raw=native_file();vm=self.vm({12:raw});packet=vm.packet()
        self.assertEqual(packet,encode_file(DEVICE,SERIAL,12,raw,KEY))
        self.assertEqual(packet[HEADER.size:-32],raw)
        self.assertEqual(packet[HEADER.size:HEADER.size+2],b'\x1f\x8b')
        self.assertEqual(vm.status()[5],0xFFFFFFFF)
        self.assertLess(0x2003F000-vm.stack_low,4096)

    def test_compiled_sender_delivers_to_real_cleartext_receiver_and_preserves_original_files(self):
        files={12:native_file(),13:native_file(range(12,24))};vm=self.vm(files)
        host=server('127.0.0.1',0,OnboardStore(self.path),{DEVICE:DeviceProfile(MID,KEY)},
                    collector_store=self.store,collector_profiles=self.profiles,native_cleartext=True)
        worker=threading.Thread(target=host.serve_forever,daemon=True);worker.start()
        try:
            for number in files:
                packet=vm.packet();connection=HTTPConnection('127.0.0.1',host.server_port,timeout=3)
                try:
                    connection.request('POST','/upload/native-v1',packet,{'Content-Type':MEDIA_TYPE})
                    response=connection.getresponse();self.assertEqual(response.status,200);ack=response.read()
                finally:connection.close()
                self.assertTrue(verify_ack(ack,decode_file(packet,lambda device:KEY),KEY))
                self.assertEqual(vm.acknowledge(ack),1);self.assertEqual(vm.status()[5],number)
            self.assertEqual(vm.files,files)
            self.assertEqual(self.store.boot_window(MID,SERIAL)[0][0]['samples'],24)
            self.assertEqual(vm.call('rmld_poll',CONTEXT),4)
        finally:host.shutdown();host.server_close();worker.join(3)

    def test_lost_ack_disconnect_and_reboot_resend_without_duplicate_import(self):
        files={12:native_file(),13:native_file(range(12,24))};vm=self.vm(files)
        packet=vm.packet();ack,_=self.store.accept(packet,self.profiles);saved=self.store.saved_logs(MID,SERIAL)
        vm.call('rmld_retry',CONTEXT)
        self.assertEqual(vm.packet(),packet);self.assertEqual(vm.status()[5],0xFFFFFFFF)
        rebooted=self.vm(files);self.assertEqual(rebooted.packet(),packet)
        ack2,result=CollectorStore(self.path).accept(rebooted.packet(),self.profiles)
        self.assertEqual(ack,ack2);self.assertEqual(result['new_files'],0)
        self.assertEqual(self.store.saved_logs(MID,SERIAL),saved)
        self.assertEqual(rebooted.acknowledge(ack2),1)
        next_packet=rebooted.packet()
        self.assertEqual(rebooted.acknowledge(ack2),1)  # Repeated outer RPC ACK.
        self.assertEqual(rebooted.packet(),next_packet)
        self.assertEqual(rebooted.status()[5],12)

    def test_wrong_ack_and_partial_source_read_never_advance_or_remove_data(self):
        files={12:native_file()};vm=self.vm(files);packet=vm.packet()
        ack,_=self.store.accept(packet,self.profiles)
        for changed in (ack[:-1],ack[:-1]+bytes([ack[-1]^1])):
            self.assertEqual(vm.acknowledge(changed),0)
            self.assertEqual(vm.status()[5],0xFFFFFFFF)
        vm2=self.vm(files);vm2.read_fail=True
        self.assertEqual(vm2.call('rmld_poll',CONTEXT),2)
        self.assertEqual(vm2.call('rmld_poll',CONTEXT),5)
        self.assertEqual(vm2.status()[5],0xFFFFFFFF);self.assertEqual(vm2.files,files)
        vm2.read_fail=False;vm2.call('rmld_retry',CONTEXT)
        self.assertEqual(vm2.packet(),packet)

    def test_maximum_file_and_out_of_range_fragment_copy_are_bounded(self):
        raw=bytes(range(256))*128;vm=self.vm({999:raw});packet=vm.packet()
        self.assertEqual(packet,encode_file(DEVICE,SERIAL,999,raw,KEY))
        self.assertEqual(vm.call('rmld_copy',CONTEXT,len(packet)+1,OUTPUT,240),0)
        self.assertEqual(vm.files[999],raw)


if __name__=='__main__':unittest.main()
