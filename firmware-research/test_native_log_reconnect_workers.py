"""Actual ARM worker/loader for the reconnect framed7/23 update and restore."""
from hashlib import sha256
import test_http_native_workers as legacy

class NativeLogWorkerChecks(legacy.NativeHttpWorkerTests):
    def test_exact_program_and_footer_last_then_reset(self):
        vm=legacy.HttpFlashVM(self.payload,self.before)
        self.assertEqual(vm.continue_snapshot(self.snapshot),'reset')
        changed=[offset for _,offset in legacy.package.SECTORS if self.before[offset:offset+0x20000]!=self.target[offset:offset+0x20000]]
        self.assertEqual(changed,[0x60000,0x1e0000])
        self.assertEqual(vm.erases,changed)
        self.assertEqual(bytes(vm.cpu.mem_read(legacy.FLASH,0x200000)),self.target)
        self.assertEqual(vm.flag(),0xb6b6);self.assertEqual(vm.regs[0x40023c00],0x705)

class NativeLogLoaderChecks(legacy.NativeHttpLoaderTests):pass
