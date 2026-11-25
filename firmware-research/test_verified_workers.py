"""Execute the new exact RAM payloads with the accepted flash/MMIO model.

Fresh validation snapshots belong to the new bytes and outside-sector image.
Only modeled faults after that exact checkpoint reuse a snapshot. No hardware.
"""
import unittest
import prepare_ram_flash_worker as accepted_builder
import prepare_verified_workers as package
from test_ram_flash_worker import FlashVM,FLASH

class NewWorkers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=package.admitted_baseline();cls.diag=package.bundle('diagnostic');cls.restore=package.bundle('restore')
        cls.snapshots={}
        for mode,spec in (('diagnostic',cls.diag),('restore',cls.restore)):
            vm=FlashVM(spec['payload'],flash=spec['before'],stop_validated=True)
            assert vm.run()=='validated' and not(vm.erases or vm.programs)
            cls.snapshots[mode]=vm.validation_snapshot
    def test_reproduces_both_exact_packages_without_mutating_old_builder(self):
        original=accepted_builder.BASE_SHA;worker=package.isolated_builder()
        for spec in (self.diag,self.restore):
            payload,metadata=worker.build(self.base,spec['target'])
            self.assertEqual(payload,spec['payload']);self.assertEqual(metadata['target_sha256'],spec['after_sha'])
        self.assertEqual(accepted_builder.BASE_SHA,original);self.assertNotEqual(original,package.BASE_SHA)
    def test_new_diag_and_restore_program_exact_targets_footer_last(self):
        for mode,spec in (('diagnostic',self.diag),('restore',self.restore)):
            with self.subTest(mode=mode):
                vm=FlashVM(spec['payload'],flash=spec['before'])
                self.assertEqual(vm.continue_snapshot(self.snapshots[mode]),'reset')
                self.assertEqual(vm.erases,[0x40000,0x1e0000]);self.assertEqual(vm.cpu.mem_read(FLASH,0x200000),spec['target'])
                self.assertEqual(vm.flag(),0xb6b6)
    def test_changed_verifier_sector_or_payload_cannot_unlock_flash(self):
        for location in ('outside','payload'):
            vm=FlashVM(self.diag['payload'],flash=self.base)
            address=FLASH+0x1af610 if location=='outside' else accepted_builder.DATA+0x100
            old=bytes(vm.cpu.mem_read(address,1));vm.cpu.mem_write(address,bytes([old[0]^1]))
            self.assertEqual(vm.run(),'fault');self.assertFalse(vm.erases or vm.programs);self.assertEqual(vm.key_state,0)
    def test_identity_or_protection_mismatch_never_erases(self):
        for fault in ('identity','protection'):
            vm=FlashVM(self.diag['payload'],flash=self.base,fault=fault)
            self.assertEqual(vm.run(),'fault');self.assertFalse(vm.erases or vm.programs)
    def test_programming_faults_park_without_normal_app_flag(self):
        for fault in ('unlock','erase_error','program_error','silent_drop','busy_timeout'):
            with self.subTest(fault=fault):
                vm=FlashVM(self.diag['payload'],flash=self.base,fault=fault)
                self.assertEqual(vm.continue_snapshot(self.snapshots['diagnostic']),'fault')
                self.assertNotEqual(vm.flag(),0xb6b6);self.assertTrue(vm.phase&0x80000000)
    def test_completed_target_has_no_unnecessary_erase(self):
        vm=FlashVM(self.diag['payload'],flash=self.diag['target'])
        self.assertEqual(vm.continue_snapshot(self.snapshots['diagnostic']),'reset');self.assertFalse(vm.erases or vm.programs)
    def test_retained_partial_target_rolls_forward(self):
        partial=bytearray(self.base);partial[0x40000:0x60000]=b'\xff'*0x20000
        partial[0x40000:0x40100]=self.diag['target'][0x40000:0x40100]
        vm=FlashVM(self.diag['payload'],flash=bytes(partial))
        self.assertEqual(vm.continue_snapshot(self.snapshots['diagnostic']),'reset')
        self.assertEqual(vm.cpu.mem_read(FLASH,0x200000),self.diag['target'])
    def test_previous_baseline_worker_is_rejected_before_erase(self):
        old=package.old.bundle('diagnostic')['payload'];vm=FlashVM(old,flash=self.base)
        self.assertEqual(vm.run(),'fault');self.assertFalse(vm.erases or vm.programs)
    def test_active_window_watchdog_contract_is_preserved(self):
        vm=FlashVM(self.diag['payload'],flash=self.base,fault='active_wwdg')
        self.assertEqual(vm.continue_snapshot(self.snapshots['diagnostic']),'reset');self.assertGreater(vm.watchdog_refreshes,1)
    def test_native_boot_checks_both_afterimages(self):
        from test_wifi_transport_patch import boot_validator
        for spec in (self.diag,self.restore):self.assertEqual(boot_validator(spec['target']),1)

if __name__=='__main__':unittest.main(verbosity=2)
