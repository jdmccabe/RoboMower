"""Cleanup-only admission, separate from staging/restart admission; no hardware."""
from types import SimpleNamespace
import unittest
import owner_retirement_file_gate as gate
from test_native_delivery_install import ready

def session():
    return SimpleNamespace(identity_verified=True,image_verified=True,owned_stage_verified=True,
        retire_sent=False,retirement_authorized=False,retire_until=0)

class RetirementGateTests(unittest.TestCase):
    def test_file_cleanup_accepts_canonical_transport_without_changing_observed_state(self):
        for connection in (0,1,2):
            s=session();state=dict(ready(),connection=connection);before=dict(state)
            gate.arm(s,state);self.assertTrue(s.retirement_authorized);self.assertEqual(state,before)
    def test_unknown_transport_remains_blocked(self):
        for value in (3,-1):
            s=session()
            with self.assertRaises(RuntimeError):gate.arm(s,dict(ready(),connection=value))
            self.assertFalse(s.retirement_authorized)
    def test_existing_safety_power_and_update_gates_remain(self):
        for key,value in (('battery',24),('state',6),('error',1),('driver',1),('power',4),
                          ('fota',2),('auto_fota',1),('apply',1),('ready',0),('level',1),('pin_required',1)):
            s=session();state=dict(ready(),connection=1);state[key]=value
            with self.subTest(key=key),self.assertRaises(RuntimeError):gate.arm(s,state)
            self.assertFalse(s.retirement_authorized)
    def test_identity_image_causality_and_one_shot_are_required(self):
        for key,value in (('identity_verified',False),('image_verified',False),
                          ('owned_stage_verified',False),('retire_sent',True)):
            s=session();setattr(s,key,value)
            with self.assertRaises(RuntimeError):gate.arm(s,ready())
    def test_regular_stage_restart_policy_still_rejects_connecting(self):
        with self.assertRaises(RuntimeError):gate.install.admit(dict(ready(),connection=1),0)

if __name__=='__main__':unittest.main()
