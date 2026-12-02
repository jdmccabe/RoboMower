"""Compiled disconnect correction; no hardware, PIN or radio access.

Native handler bytes execute. Queue delivery/preemption and radio replies are
explicit fixtures; these tests do not claim a real RTOS scheduling guarantee.
"""
import unittest
import test_native_log_client as legacy
from test_http_native import CONTEXT, NET, TOKEN, DEFAULT, OLD_HOST

class ReconnectVM(legacy.FramedVM):
    control_once=legacy.FramedVM.control

class ReconnectRegressionTests(legacy.NativeLogClientTests):
    def vm(self,**kwargs):return ReconnectVM(self.build,**kwargs)
    def test_idle_without_a_terminal_receipt_does_not_release(self):
        vm=self.vm();vm.ready_manual();vm.put(NET+0xb8,0)
        vm.call('rmlt_io_close',CONTEXT);vm.control()
        self.assertEqual(vm.owners(),(TOKEN,0,0));self.assertEqual(vm.status()[6],0)
        for event in [0x01f20006,0x01f20004]:
            vm.net(event,0);vm.control();self.assertEqual(vm.owners(),(TOKEN,0,0))
        self.assertFalse(any(row[0]=='disconnect' for row in vm.calls))
        vm.net(0x01f20005,0);vm.control();self.assertEqual(vm.owners(),(0,0,0))

class DisconnectOrderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.build=legacy.Path(legacy.os.environ['RML_NATIVE_BUILD']).resolve()
    def vm(self):
        vm=ReconnectVM(self.build);vm.ready_manual();return vm
    def requests(self,vm):return sum(row[0]=='disconnect' for row in vm.calls)
    def released(self,vm):
        self.assertEqual(vm.owners(),(0,0,0));self.assertEqual(vm.u32(NET+8),DEFAULT)
        self.assertEqual(bytes(vm.cpu.mem_read(NET+0x36,100)),OLD_HOST)
        self.assertEqual(self.requests(vm),0)
    def test_idle_before_peer_receipt_never_queues_idle_disconnect(self):
        vm=self.vm();vm.put(NET+0xb8,0);vm.now+=135001;vm.control_once()
        self.assertEqual(vm.status()[2:4],(6,1));self.assertEqual(vm.status()[6],0)
        for _ in range(5):vm.now+=5000;vm.control_once()
        self.assertEqual(self.requests(vm),0)
        vm.net(0x01f20005,0);vm.control_once();self.released(vm)
    def test_peer_receipt_before_idle_waits_then_retires_without_disconnect(self):
        vm=self.vm();vm.net(0x01f20005,2);vm.control_once()
        self.assertEqual(self.requests(vm),0);self.assertEqual(vm.owners(),(TOKEN,0,0))
        vm.now+=999;vm.control_once();self.assertEqual(self.requests(vm),0)
        vm.put(NET+0xb8,0);vm.control_once();self.released(vm)
    def test_idle_after_terminal_allows_retirement_without_another_command(self):
        vm=self.vm();vm.net(0x01f20005,2);vm.control_once();vm.now+=1000
        vm.put(NET+0xb8,0);vm.control_once();self.released(vm)
    def test_terminal_waits_for_idle_even_if_native_handler_is_delayed(self):
        vm=self.vm();vm.net(0x01f20005,2);vm.control_once()
        for elapsed in [1000,60000,600000,0xffff0000]:
            vm.now=elapsed;vm.control_once();self.assertEqual(self.requests(vm),0)
            self.assertEqual(vm.owners(),(TOKEN,0,0))
        vm.put(NET+0xb8,0);vm.control_once();self.released(vm)
    def test_new_open_reply_supersedes_terminal_that_arrived_while_open_pending(self):
        vm=ReconnectVM(self.build);vm.open();vm.net(0x01f20005,2);vm.control_once()
        self.assertEqual(vm.status()[6],1);self.assertEqual(self.requests(vm),0)
        vm.net(0x01f20002,2);vm.control_once()
        self.assertEqual(vm.status()[6],2);self.assertEqual(self.requests(vm),1)
        vm.net(0x01f20005,0);vm.control_once();self.assertEqual(vm.owners(),(TOKEN,0,0))
        vm.net(0x01f20004,0);vm.control_once();self.assertEqual(vm.owners(),(0,0,0))
    def test_queue_refusal_can_retry_but_accepted_close_never_replays(self):
        vm=self.vm();vm.network_post=False;vm.call('rmlt_io_close',CONTEXT);vm.control_once()
        self.assertEqual(self.requests(vm),1);self.assertEqual(vm.status()[6],0)
        vm.network_post=True;vm.control_once();self.assertEqual(self.requests(vm),2)
        for _ in range(5):vm.now+=60000;vm.control_once()
        self.assertEqual(self.requests(vm),2);self.assertEqual(vm.status()[6],2)
    def test_pending_open_waits_for_its_own_reply_before_any_close(self):
        vm=ReconnectVM(self.build);vm.open();vm.net(0x01f20005,0);vm.control_once()
        vm.now+=600000;vm.control_once();self.assertEqual(vm.status()[6],1)
        self.assertEqual(vm.owners(),(TOKEN,0,0));self.assertEqual(self.requests(vm),0)
        vm.net(0x01f20003,0);vm.control_once();self.released(vm)
    def test_each_native_terminal_handler_may_preempt_before_idle_state_store(self):
        for address,event,preparation in [(0x08087c8a,0x01f20005,'ready'),
                (0x08087c5a,0x01f20003,'open'),(0x08087c2a,0x01f20004,'close')]:
            with self.subTest(event=hex(event)):
                vm=ReconnectVM(self.build)
                if preparation=='open':vm.open()
                else:vm.ready_manual()
                if preparation=='close':vm.call('rmlt_io_close',CONTEXT);vm.control()
                requests=self.requests(vm)
                outer=self
                class Preempted(legacy.TerminalNetwork):
                    def hook(self,c,a,n,u):
                        if a==0x080368e2:
                            posted=self.reg(0)
                            if posted==event:
                                outer.assertEqual(self.state(),2)
                                vm.net(posted,self.state());vm.control_once()
                                outer.assertEqual(outer.requests(vm),requests)
                                outer.assertEqual(vm.owners(),(TOKEN,0,0))
                        return super().hook(c,a,n,u)
                native=Preempted();native.run(address,fragment=True)
                self.assertEqual(native.state(),0);vm.put(NET+0xb8,native.state());vm.control_once()
                self.assertEqual(vm.owners(),(0,0,0));self.assertEqual(self.requests(vm),requests)
    def test_every_delivery_releases_then_a_later_saved_file_reconnects(self):
        with legacy.tempfile.TemporaryDirectory() as tmp:
            store=legacy.CollectorStore(legacy.Path(tmp)/'saved.sqlite3')
            profiles={legacy.DEVICE:legacy.CollectorProfile(legacy.MID,legacy.SERIAL,legacy.KEY)}
            vm=ReconnectVM(self.build,files={10:legacy.native_file()})
            for number in range(10,15):
                vm.files[number]=legacy.native_file(range((number-10)*12,(number-9)*12))
                vm.tick(60000);vm.net(0x01f20002,2);vm.control_once()
                image=bytes(vm.cpu.mem_read(0x08000000,0x200000))
                peer=legacy.NativePeer(image,vm.rpc)
                legacy._deliver_retained_backlog(legacy.FramedObservedDataLink(peer),legacy.SERIAL,image,store,profiles)
                # Alternating real failure orderings. No synthetic disconnect
                # completion is supplied: a closed peer must suffice.
                if number%2:
                    vm.put(NET+0xb8,0);vm.call('rmlt_io_close',CONTEXT);vm.control_once()
                    vm.net(0x01f20005,0)
                else:
                    vm.net(0x01f20005,2);vm.control_once();vm.put(NET+0xb8,0)
                vm.control_once();self.released(vm)
            with store.connect() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM collector_files').fetchone()[0],5)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM collector_samples').fetchone()[0],60)

class NativeTerminalContractTests(legacy.NativePeerCloseContractTests):pass

if __name__=='__main__':unittest.main(verbosity=2)
