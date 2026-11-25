"""Native optional-byte semantics plus inherited permission/endpoint fences."""
import importlib.util
from pathlib import Path
import unittest

import prepare_native_autofota_guard as patch
import test_stock_wifi_service as old_checks
from test_fota_flag_snapshot import FotaReader
import test_collector_channel_settings as settings
from unicorn import arm_const as arm

spec=importlib.util.spec_from_file_location('_native_auto_guard_fixture',Path(__file__).with_name('test_stock_wifi_service.py'))
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
fixture.patch=patch


class Guard(fixture.StockWifiServiceTests):
    @classmethod
    def setUpClass(cls):cls.candidate=patch.build(fixture.BASE)

    def test_native_refuses_but_guarded_service_can_request(self):
        self.assertEqual(fixture.GuardVM(fixture.BASE).run(),5)
        vm=fixture.GuardVM(self.candidate)
        self.assertEqual(vm.run(),0)
        self.assertEqual([a for a,_ in vm.read_calls],patch.source()[1][2:])

    def test_invalid_optional_byte_reproduces_old_denial_but_native_off_is_used(self):
        before=old_checks.GuardVM(patch.prior.build(fixture.BASE))
        before.read_returns[12]=0
        self.assertEqual(before.run(),5)
        after=fixture.GuardVM(self.candidate)
        self.assertEqual(after.run(),0)
        self.assertIn(patch.AUTO_GETTER,[a for a,_ in after.read_calls])
        raw_reads=[args[1] for a,args in after.read_calls if a==patch.PARAM_READ]
        self.assertEqual(raw_reads,[0,1,14])
        after.scalars[patch.AUTO_GETTER]=1
        self.assertEqual(after.run(),5)

    def test_only_quiescent_paused_or_stopped_with_released_driver(self):
        for state in range(256):
            vm=fixture.GuardVM(self.candidate)
            vm.scalars[patch.SCALARS[0][1]]=state
            self.assertEqual(vm.run(),0 if state in (2,5) else 5)
        vm=fixture.GuardVM(self.candidate)
        vm.scalars[patch.SCALARS[0][1]]=5
        vm.scalars[patch.SCALARS[2][1]]=1
        self.assertEqual(vm.run(),5)


class NativeAutoGetter(FotaReader):
    def __init__(self):
        self.getting=False
        super().__init__()

    def write(self,cpu,access,address,size,value,data):
        if address==0x200471CA:
            # Native GetEnabled clears its warn-once RAM byte after a valid
            # offset1 read at08104398. This is neither cache nor persistence.
            assert self.getting and size==1 and value==0
            assert cpu.reg_read(arm.UC_ARM_REG_PC)==0x08104398
            return
        return super().write(cpu,access,address,size,value,data)

    def stub(self,cpu,address,size,data):
        if address==settings.COPY and self.getting:
            dest,source,width,_=[cpu.reg_read(r) for r in settings.REGS]
            assert self.locked and self.group<=source<self.group+16 and width==1
            self.write(cpu,0,dest,width,0,None)
            cpu.mem_write(dest,bytes(cpu.mem_read(source,width)))
            cpu.reg_write(arm.UC_ARM_REG_PC,cpu.reg_read(arm.UC_ARM_REG_LR))
            return
        return super().stub(cpu,address,size,data)

    def value(self,raw,valid):
        self.cpu.mem_write(self.group+12,bytes([raw]))
        index=self.group-settings.CACHE+12
        address=settings.VALIDITY+index//8
        bits=self.cpu.mem_read(address,1)[0]
        self.cpu.mem_write(address,bytes([bits|1<<(index%8) if valid else bits&~(1<<(index%8))]))
        before=self.cache_snapshot()
        self.getting=True;self.done=False
        result=self.call(patch.AUTO_GETTER)
        self.getting=False
        assert self.cache_snapshot()==before and not self.locked and self.notifications==0
        return result


class NativeGetterSemantics(unittest.TestCase):
    def test_actual_native_getter_returns_off_for_invalid_byte_without_changing_cache(self):
        vm=NativeAutoGetter()
        for raw in (0,1,255):self.assertEqual(vm.value(raw,False),0)

    def test_actual_native_getter_preserves_valid_off_and_on_values(self):
        vm=NativeAutoGetter()
        for raw in (0,1,255):self.assertEqual(vm.value(raw,True),raw)


if __name__=='__main__':unittest.main(verbosity=2)
