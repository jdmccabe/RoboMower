"""Native local-PIN policy tests; no hardware or network access.

The original HMI prompt-selection branch, local login, link-slot updates and
policy getter execute as ARM instructions. Mutexes, parameter storage, logging
and map/platform services are fixtures. The safety-PIN setter is observed as a
boundary call, not a field safety test. Original cryptography is unchanged and
not requalified by these tests.
"""
import hashlib
import struct
import unittest
from pathlib import Path
import prepare_pin_policy as policy
from test_native_staged_loader import NativeBoot, STACK, RETURN
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R6, UC_ARM_REG_SP, UC_ARM_REG_LR,
)

ROOT = Path(__file__).resolve().parent
IMAGE = (ROOT / 'private/wireless-image-verification-20261030/artifacts/candidate-full.bin').read_bytes()
ENTRY, HMI_VARS = 0x2003A000, 0x2003B000


class PinVM(NativeBoot):
    def __init__(self, image, *, required=1, local=False, blocked=False, force_prompt=False,
                 setting_read_failed=False):
        super().__init__(b'')
        assert hashlib.sha256(IMAGE).hexdigest() == policy.BASE_SHA
        self.cpu.mem_write(policy.FLASH, image)
        self.cpu.mem_write(0x20046921, b'\xff\xff')  # Authentication initialized.
        self.cpu.mem_write(0x20045784 + 0x1C, bytes([required]))
        for n in range(20):
            self.cpu.mem_write(0x2003945C + 0x1C + 16*n,
                               struct.pack('<I', policy.HMI if n == 0 else 0xFFFFFFFF))
        self.cpu.mem_write(ENTRY+4, struct.pack('<I', policy.HMI))
        self.cpu.mem_write(ENTRY+12, bytes([int(local), int(local)]))
        self.cpu.mem_write(HMI_VARS, b'\x07')
        self.cpu.mem_write(HMI_VARS+0x11, bytes([int(force_prompt)]))
        self.blocked, self.login_calls, self.safety_updates = blocked, [], []
        self.setting_read_failed = setting_read_failed
        self.param_writes, self.crypto_handoffs, self.outcome = [], [], None
        self.kind, self.return_address = None, RETURN

    def hook(self, cpu, address, size, user):
        r0, r1, r2, r3 = [cpu.reg_read(x) for x in
                          (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
        if address == RETURN or (self.kind in ('verify','local') and address == (self.return_address & ~1)):
            self.outcome = 'return'; cpu.emu_stop()
        elif self.kind == 'hmi' and address in (0x0815F9C6, 0x0815F9E0):
            self.outcome = 'pin' if address == 0x0815F9C6 else 'menu'; cpu.emu_stop()
        elif address == policy.VERIFY+4:
            self.crypto_handoffs.append((r0,r1,r2,r3))
            self.outcome = 'original_crypto'; cpu.emu_stop()
        elif address in (0x0803722E, 0x080371F8, 0x0803FA7C):
            self.finish(1)
        elif address == 0x08037FB0:
            assert r0 == 284 and r1 in (0x264, 0x265) and r2 == 1
            cpu.mem_write(r3, bytes([int(self.blocked) if r1 == 0x264 else 0])); self.finish(1)
        elif address == 0x08038296:
            # No optional PIN/security-code migration blob in this fixture.
            self.finish(0)
        elif address == 0x0803600A:
            self.finish(0)  # No expired entries to remove.
        elif address in (0x08035EE8, 0x08035FDC):
            assert r1 == policy.HMI
            self.finish(ENTRY)
        elif address == 0x0803F82A:
            assert r0 == policy.HMI
            self.finish(0)  # Native HMI constant is handled locally afterward.
        elif address == 0x08032A7A:
            self.param_writes.append((r0, bytes(cpu.mem_read(r2,r1)))); self.finish(1)
        elif address == 0x08032A54:
            self.safety_updates.append(r0); self.finish(1)
        elif address == 0x080DCDAA and self.setting_read_failed:
            self.finish(0)
        else:
            if address == 0x08031788:
                self.login_calls.append((r0,r1))
            allowed = (
                (policy.CAVE, policy.CAVE+0x3FC),
                (0x080314A4,0x0803154E), (0x0803154E,0x08031674),
                (0x08031788,0x08031946), (0x080326F4,0x0803276A),
                (policy.VERIFY,policy.VERIFY+4),
                (0x080DCDAA,0x080DCDB2), (0x080DCDDA,0x080DCDE0),
                (0x0815F9B2,0x0815F9E0),
            )
            assert any(lo <= address < hi for lo,hi in allowed), hex(address)

    def run(self, kind='hmi', *, pin=1234, port=policy.HMI, caller=RETURN):
        self.kind, self.return_address = kind, caller
        cpu=self.cpu
        cpu.reg_write(UC_ARM_REG_SP,STACK)
        cpu.reg_write(UC_ARM_REG_LR,caller|1)
        cpu.reg_write(UC_ARM_REG_R0,port); cpu.reg_write(UC_ARM_REG_R1,pin)
        cpu.reg_write(UC_ARM_REG_R2,0x12345678); cpu.reg_write(UC_ARM_REG_R3,0x87654321)
        cpu.reg_write(UC_ARM_REG_R4,0x10203040); cpu.reg_write(UC_ARM_REG_R6,HMI_VARS)
        entry = 0x0815F9B2 if kind == 'hmi' else policy.VERIFY if kind == 'verify' else policy.LOCAL
        cpu.emu_start(entry|1,RETURN+2,count=20000)
        assert self.outcome, 'Native PIN check exceeded instruction bound'
        return self.outcome


class PolicyTests(unittest.TestCase):
    def test_default_build_is_exact_accepted_baseline(self):
        self.assertEqual(policy.build(IMAGE),IMAGE)

    def test_original_native_branch_still_requests_pin_after_cold_local_logout(self):
        vm=PinVM(IMAGE,required=0)
        self.assertEqual(vm.run(),'pin')
        self.assertEqual(vm.login_calls,[])

    def test_toggle_removes_pin_prompt_through_native_local_login(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=0)
        self.assertEqual(vm.run(),'menu')
        self.assertEqual(vm.login_calls,[(policy.HMI,policy.SENTINEL)])
        self.assertEqual(bytes(vm.cpu.mem_read(ENTRY+12,2)),b'\1\1')
        self.assertEqual(vm.safety_updates,[1])

    def test_require_pin_on_retains_original_prompt(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=1)
        self.assertEqual(vm.run(),'pin'); self.assertEqual(vm.login_calls,[])

    def test_noncanonical_setting_does_not_opt_out(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=2)
        self.assertEqual(vm.run(),'pin'); self.assertEqual(vm.login_calls,[])

    def test_remote_status_query_does_not_create_local_login(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=0)
        self.assertEqual(vm.run('local'),'return')
        self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_R0),0); self.assertEqual(vm.login_calls,[])

    def test_existing_local_login_does_not_login_again(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=0,local=True)
        self.assertEqual(vm.run(),'menu'); self.assertEqual(vm.login_calls,[])

    def test_force_pin_reason_is_retained(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=0,force_prompt=True)
        self.assertEqual(vm.run(),'pin')

    def test_regular_pin_and_nonlocal_sentinel_delegate_to_original_crypto(self):
        candidate=policy.build(IMAGE,enable_local_toggle=True)
        for port,pin,caller in ((policy.HMI,1234,0x080317F9),(123,policy.SENTINEL,0x080317F9),
                                (policy.HMI,policy.SENTINEL,RETURN)):
            vm=PinVM(candidate,required=0)
            self.assertEqual(vm.run('verify',pin=pin,port=port,caller=caller),'original_crypto')
            self.assertEqual(vm.crypto_handoffs,[(port,pin,0x12345678,0x87654321)])

    def test_three_inspected_hmi_call_sites_can_use_local_mode(self):
        candidate=policy.build(IMAGE,enable_local_toggle=True)
        for caller in policy.HMI_CALLERS:
            vm=PinVM(candidate,required=0)
            self.assertEqual(vm.run('local',caller=caller),'return')
            self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_R0),1)
            self.assertEqual(vm.login_calls,[(policy.HMI,policy.SENTINEL)])
            self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_SP),STACK)
            self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_R4),0x10203040)

    def test_unknown_call_sites_do_not_trigger_local_login(self):
        for caller in (0x0817F06D,0x080DD4C9,0x08031BC1):
            vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=0)
            self.assertEqual(vm.run('local',caller=caller),'return')
            self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_R0),0);self.assertEqual(vm.login_calls,[])

    def test_blocked_state_is_retained_without_fake_crypto_attempt(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=0,blocked=True)
        self.assertEqual(vm.run(),'pin');self.assertEqual(vm.crypto_handoffs,[])
        self.assertEqual(vm.safety_updates,[])

    def test_failed_setting_read_keeps_pin_required(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=0,setting_read_failed=True)
        self.assertEqual(vm.run(),'pin');self.assertEqual(vm.login_calls,[])

    def test_unrecognized_capability_value_keeps_pin_required(self):
        for value in (0,0xFFFFFFFF,policy.MAGIC^1):
            image=bytearray(policy.build(IMAGE,enable_local_toggle=True))
            struct.pack_into('<I',image,policy.FLAG-policy.FLASH,value)
            vm=PinVM(bytes(image),required=0)
            self.assertEqual(vm.run(),'pin');self.assertEqual(vm.login_calls,[])

    def test_sentinel_rejected_without_guess_if_policy_changed_back_to_required(self):
        vm=PinVM(policy.build(IMAGE,enable_local_toggle=True),required=1)
        self.assertEqual(vm.run('verify',pin=policy.SENTINEL,caller=0x080317F9),'return')
        self.assertEqual(vm.cpu.reg_read(UC_ARM_REG_R0),0)
        self.assertEqual(vm.crypto_handoffs,[]);self.assertEqual(vm.param_writes,[])

    def test_two_sector_bound_and_existing_transport_hooks_are_preserved(self):
        candidate=policy.build(IMAGE,enable_local_toggle=True);policy.footer_ok(candidate)
        allowed={*range(policy.LOCAL-policy.FLASH,policy.LOCAL-policy.FLASH+8),
                 *range(policy.VERIFY-policy.FLASH,policy.VERIFY-policy.FLASH+4),
                 *range(policy.CAVE-policy.FLASH,policy.CAVE-policy.FLASH+0x400),
                 *range(0x1FFF08,0x1FFF10)}
        self.assertTrue(set(policy.changes(IMAGE,candidate)) <= allowed)
        self.assertEqual(candidate[:0x20000],IMAGE[:0x20000])
        self.assertEqual(candidate[0x40000:0x1E0000],IMAGE[0x40000:0x1E0000])

    def test_wrong_baseline_is_rejected_before_candidate_generation(self):
        image=bytearray(IMAGE);image[0x40157]^=1
        with self.assertRaisesRegex(ValueError,'baseline'):
            policy.build(bytes(image),enable_local_toggle=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
