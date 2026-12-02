"""Compiled native framed client; no live mower or owner credential access."""
import os
from pathlib import Path
import unittest
import struct
import tempfile
from unittest.mock import patch
from test_http_native import BRIDGE,RAM,OUTPUT,SOURCE_CB,ROOT
from test_http_native_network import NativeNetwork
from app.server.collector_http import FramedObservedDataLink,_deliver_retained_backlog
from app.server.collector_store import CollectorStore,CollectorProfile
from app.server.onboard_protocol import AuthenticationError
from app.server.test_collector_link import NativePeer
from app.server.test_collector_delivery import DEVICE,KEY,MID,SERIAL,native_file
from test_http_native import NativeVM,TOKEN,CONTEXT,NET,DEFAULT,OLD_HOST,BACKEND

class FramedVM(NativeVM):
    def hook(self,c,a,n,u):
        # Execute the preserved source adapter and original read trampoline.
        # Allocation/source filesystem and public hash transport remain explicit
        # fixture boundaries; real framed receiver, C source and ACK run below.
        if 0x081f0800<=a<0x081f1800 and a!=0x081f13d4:return
        if 0x081efd40<=a<0x081efd48:return
        return super().hook(c,a,n,u)
    def rpc(self,operation,arguments):
        self.cpu.mem_write(RAM+0x500,arguments)
        self.cpu.mem_write(RAM+0x800,struct.pack('<I4HI',123,*operation,0,len(arguments),RAM+0x500))
        self.response=None
        if operation==(4826,4):self.call('rmlt_status_get',RAM+0x800,SOURCE_CB['reply']|1)
        else:
            assert operation==(4826,5)
            manifest=__import__('json').loads((ROOT/'private/native-delivery-20261121/bridge-build-06/manifest.json').read_bytes())
            self.call_address(manifest['symbols']['rmld_rpc_ack'],RAM+0x800,SOURCE_CB['reply']|1)
        assert self.response is not None
        return self.response

    def ready_manual(self):
        self.open();self.net(0x01f20002,2);self.control()

class NativeLogClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.build=Path(os.environ['RML_NATIVE_BUILD']).resolve()
    def vm(self,**kwargs):return FramedVM(self.build,**kwargs)
    def test_connect_failure_terminal_releases_without_redundant_idle_disconnect(self):
        vm=self.vm();vm.open();vm.net(0x01f20003,0);vm.control()
        self.assertEqual(vm.owners(),(0,0,0))
        self.assertEqual(vm.u32(NET+8),DEFAULT)
        self.assertEqual(bytes(vm.cpu.mem_read(NET+0x36,100)),OLD_HOST)
        self.assertFalse(any(row[0]=='disconnect' for row in vm.calls))
        self.assertFalse(any(row[0]=='root_open' for row in vm.calls))

    def test_native_session_never_registers_raw_or_creates_an_extra_root(self):
        vm=self.vm();before=bytes(vm.cpu.mem_read(0x20038960,24))
        vm.ready_manual();self.assertEqual(vm.status()[2],5)
        self.assertEqual(bytes(vm.cpu.mem_read(0x20038960,24)),before)
        self.assertFalse(vm.links)
        self.assertFalse(any(row[0] in ('root_open','root_close','route','raw_register') for row in vm.calls))
    def test_idle_without_a_terminal_receipt_does_not_release(self):
        vm=self.vm();vm.ready_manual();vm.put(NET+0xb8,0);vm.call('rmlt_io_close',CONTEXT);vm.control()
        self.assertEqual(vm.owners(),(TOKEN,0,0))
        self.assertEqual(vm.status()[6],2)
        vm.net(0x01f20006,0);vm.control();self.assertEqual(vm.owners(),(TOKEN,0,0))
        vm.net(0x01f20004,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))
    def test_peer_close_terminal_releases_without_redundant_idle_disconnect(self):
        vm=self.vm();vm.ready_manual();vm.net(0x01f20005,0);vm.control()
        self.assertEqual(vm.owners(),(0,0,0))
        self.assertFalse(any(row[0]=='disconnect' for row in vm.calls))
    def test_pending_open_is_not_overlapped_with_close(self):
        vm=self.vm();vm.open();vm.call('rmlt_io_close',CONTEXT);vm.control()
        self.assertFalse(any(row[0]=='disconnect' for row in vm.calls))
        vm.net(0x01f20002,2);vm.control();self.assertEqual(vm.status()[6],2)
        self.assertEqual(sum(row[0]=='disconnect' for row in vm.calls),1)
        vm.net(0x01f20004,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))
    def test_peer_close_does_not_acknowledge_an_outstanding_disconnect(self):
        vm=self.vm();vm.ready_manual();vm.call('rmlt_io_close',CONTEXT);vm.control()
        vm.net(0x01f20005,0);vm.control();self.assertEqual(vm.owners(),(TOKEN,0,0))
        vm.net(0x01f20004,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))
    def test_close_queue_refusal_can_retry_but_accepted_request_is_not_replayed(self):
        vm=self.vm();vm.ready_manual();vm.network_post=False;vm.call('rmlt_io_close',CONTEXT);vm.control()
        self.assertEqual(vm.status()[6],0);vm.network_post=True;vm.control()
        calls=sum(row[0]=='disconnect' for row in vm.calls)
        for _ in range(5):vm.control()
        self.assertEqual(sum(row[0]=='disconnect' for row in vm.calls),calls)
        vm.net(0x01f20004,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))
    def test_stale_callback_after_retirement_is_not_forwarded_or_applied_to_new_open(self):
        vm=self.vm();vm.open();vm.net(0x01f20003,0);vm.control();before=len(vm.calls)
        vm.net(0x01f20006,0);self.assertFalse(any(row[0]=='default_callback' for row in vm.calls[before:]))
        vm.now+=60000;vm.open();vm.net(0x01f20006,0);vm.net(0x01f20004,0)
        self.assertEqual(vm.status()[6],1);self.assertEqual(vm.owners(),(TOKEN,0,0))
        vm.net(0x01f20002,2);vm.control();self.assertEqual(vm.status()[2],5)
    def test_timer_queue_refusal_delays_retirement_but_does_not_issue_new_disconnect(self):
        vm=self.vm();vm.open();vm.net(0x01f20003,0);vm.timer_accept=False;vm.control()
        self.assertEqual(vm.owners(),(TOKEN,0,0));self.assertFalse(any(row[0]=='disconnect' for row in vm.calls))
        vm.timer_accept=True;vm.control();self.assertEqual(vm.owners(),(0,0,0))
    def test_native_demand_yields_then_both_hooks_forward_after_retirement(self):
        vm=self.vm();vm.ready_manual();vm.call_address(0x08070718,BACKEND,123,456);vm.control()
        self.assertEqual(vm.status()[13],1);vm.net(0x01f20004,0);vm.control()
        self.assertEqual(vm.call_address(0x0806f044,2,777),77)
        self.assertEqual(vm.call_address(0x08070718,BACKEND,123,456),77)
    def test_session_deadline_and_wraparound_request_one_disconnect(self):
        for at in [10000,0xffff0000]:
            vm=self.vm();vm.now=at;vm.ready_manual();vm.now=(at+135001)&0xffffffff;vm.control()
            self.assertEqual(vm.status()[2],6);self.assertEqual(sum(row[0]=='disconnect' for row in vm.calls),1)
            vm.net(0x01f20004,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))
    def test_foreign_availability_tls_fota_and_power_are_not_overwritten(self):
        for kind in ['foreign','tls','unavailable','power','fota','auto_on','bad_location']:
            vm=self.vm()
            if kind=='foreign':vm.put(BACKEND+24,777)
            elif kind=='tls':vm.cpu.mem_write(NET+0xd9,b'\1')
            elif kind=='unavailable':vm.cpu.mem_write(NET+4,b'\0')
            elif kind=='power':vm.power=4
            elif kind=='fota':vm.fota=1
            elif kind=='auto_on':vm.cpu.mem_write(0x20012000+19,b'\1');vm.auto_value=1
            else:vm.put(NET+0xd4,13)
            before=vm.owners();vm.open();self.assertEqual(vm.owners(),before)
            self.assertFalse(any(row[0]=='open' for row in vm.calls));self.assertEqual(vm.u32(NET+8),DEFAULT)
    def test_actual_framed_receiver_reads_compiled_source_and_commits_before_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=CollectorStore(Path(tmp)/'received.sqlite3');profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY)}
            vm=self.vm(files={10:native_file(),11:native_file(range(12,24))})
            vm.tick();vm.net(0x01f20002,2);vm.control()
            image=bytes(vm.cpu.mem_read(0x08000000,0x200000));peer=NativePeer(image,vm.rpc)
            result=_deliver_retained_backlog(FramedObservedDataLink(peer),SERIAL,image,store,profiles)
            self.assertEqual(result['new_files'],2);self.assertEqual(result['new_samples'],24)
            self.assertEqual(vm.source_status()[5],11);self.assertTrue(peer.closed)
            self.assertEqual(sum(op==(5826,1) for op,_ in peer.operations),128)
            vm.net(0x01f20005,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))
            self.assertEqual(store.boot_window(MID,SERIAL)[0][0]['samples'],24)

    def test_pc_outage_uses_bounded_backoff_and_never_retains_a_failed_lease(self):
        vm=self.vm(files={10:native_file()});vm.auto=True
        for _ in range(12):vm.tick()
        self.assertLessEqual(sum(row[0]=='open' for row in vm.calls),4)
        self.assertEqual(vm.owners(),(0,0,0))
        self.assertFalse(any(row[0]=='disconnect' for row in vm.calls))
    def test_wrong_image_and_wrong_file_key_never_advance_compiled_cursor(self):
        for wrong in ['image','key']:
            with tempfile.TemporaryDirectory() as tmp:
                store=CollectorStore(Path(tmp)/'received.sqlite3')
                vm=self.vm(files={10:native_file()},key=b'X'*32 if wrong=='key' else KEY)
                vm.tick();vm.net(0x01f20002,2);vm.control()
                image=bytes(vm.cpu.mem_read(0x08000000,0x200000));peer=NativePeer(image,vm.rpc)
                if wrong=='image':peer.wrong_hash=0
                with self.assertRaises(ValueError if wrong=='image' else AuthenticationError):
                    _deliver_retained_backlog(FramedObservedDataLink(peer),SERIAL,image,store,{DEVICE:CollectorProfile(MID,SERIAL,KEY)})
                self.assertEqual(vm.source_status()[5],0xffffffff)
                self.assertFalse(peer.ack_sent)
                self.assertFalse(store.saved_logs(MID,SERIAL)['files'])
    def test_lost_ack_keeps_exact_compiled_pending_packet_and_later_import_is_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=CollectorStore(Path(tmp)/'received.sqlite3');profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY)}
            vm=self.vm(files={10:native_file()});vm.tick();vm.net(0x01f20002,2);vm.control()
            image=bytes(vm.cpu.mem_read(0x08000000,0x200000));original=vm.rpc
            def dropped(operation,data):
                if operation==(4826,5):raise ConnectionError('Synthetic lost ACK before MCU')
                return original(operation,data)
            peer=NativePeer(image,dropped)
            with self.assertRaises(ConnectionError):_deliver_retained_backlog(FramedObservedDataLink(peer),SERIAL,image,store,profiles)
            self.assertEqual(vm.source_status()[5],0xffffffff)
            self.assertEqual(len(store.saved_logs(MID,SERIAL)['files']),1)
            vm.net(0x01f20005,0);vm.control();vm.now+=60000;vm.tick()
            vm.net(0x01f20002,2);vm.control();peer=NativePeer(image,vm.rpc)
            result=_deliver_retained_backlog(FramedObservedDataLink(peer),SERIAL,image,store,profiles)
            self.assertEqual(result['new_samples'],0);self.assertEqual(result['duplicate_files'],1)
            self.assertEqual(vm.source_status()[5],10)
    def test_thirty_minute_saved_log_stream_delivery_outages_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'received.sqlite3';store=CollectorStore(path);profiles={DEVICE:CollectorProfile(MID,SERIAL,KEY)}
            files={};vm=self.vm();vm.files=files;acked=[];boot=42;sample_cycle=0;duplicates=0
            for cycle in range(1,361):
                if cycle==97:
                    # The logger state is volatile; saved source files and PC
                    # commits survive the ordinary simulated mower restart.
                    vm=self.vm(files=files);vm.files=files;boot=43;sample_cycle=0
                if cycle%12==0:
                    first=max(0,sample_cycle-11);files[cycle//12]=native_file(range(first,sample_cycle+1),boot=boot)
                    while len(files)>64:del files[min(files)]
                pc_online=not 60<=cycle<120;wifi_online=not 180<=cycle<240
                vm.cpu.mem_write(NET+4,bytes([int(wifi_online)]));vm.tick()
                state=vm.status()
                if state[6]==1:
                    vm.net(0x01f20002 if pc_online and wifi_online else 0x01f20003,2 if pc_online and wifi_online else 0);vm.control()
                if vm.status()[2]==5:
                    self.assertTrue(pc_online and wifi_online)
                    image=bytes(vm.cpu.mem_read(0x08000000,0x200000));peer=NativePeer(image,vm.rpc)
                    result=_deliver_retained_backlog(FramedObservedDataLink(peer),SERIAL,image,store,profiles)
                    duplicates+=result['duplicate_files'];acked.extend([vm.source_status()[5]])
                    vm.net(0x01f20005,0);vm.control()
                if cycle==120:store=CollectorStore(path) #PC app restart, same durable database.
                if vm.status()[2]==0:self.assertNotIn(TOKEN,vm.owners())
                sample_cycle+=1
            # Final drain waits only the bounded retry cooldown, not a new owner action.
            for _ in range(15):
                vm.tick()
                if vm.status()[6]==1:vm.net(0x01f20002,2);vm.control()
                if vm.status()[2]==5:
                    image=bytes(vm.cpu.mem_read(0x08000000,0x200000));peer=NativePeer(image,vm.rpc)
                    _deliver_retained_backlog(FramedObservedDataLink(peer),SERIAL,image,store,profiles)
                    vm.net(0x01f20005,0);vm.control();break
            with store.connect() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM collector_files').fetchone()[0],30)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM collector_samples').fetchone()[0],360)
                self.assertEqual(db.execute('SELECT COUNT(DISTINCT boot) FROM collector_samples').fetchone()[0],2)
            self.assertGreater(duplicates,0)
            self.assertEqual(vm.owners(),(0,0,0));self.assertEqual(vm.u32(NET+8),DEFAULT)
            self.assertFalse(any(row[0] in ('root_open','root_close') for row in vm.calls))

class TerminalNetwork(NativeNetwork):
    def hook(self,c,a,n,u):
        if 0x08087e3e<=a<0x08087e52:return
        return super().hook(c,a,n,u)

class NativePeerCloseContractTests(unittest.TestCase):
    def test_actual_native_peer_close_posts_terminal_then_idle(self):
        vm=TerminalNetwork();vm.run(0x08087c8a,fragment=True)
        self.assertEqual([event[0] for event in vm.events],[0x01f20005,0x01f20006])
        self.assertEqual(vm.state(),0)
    def test_actual_native_peer_close_already_idle_still_posts_terminal(self):
        vm=TerminalNetwork(0);vm.run(0x08087c8a,fragment=True)
        self.assertEqual([event[0] for event in vm.events],[0x01f20005]);self.assertEqual(vm.state(),0)

if __name__=='__main__':unittest.main(verbosity=2)
