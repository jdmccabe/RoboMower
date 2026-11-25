"""Storage-recovery admission and isolated claim, no physical mower."""
import copy
import json
import unittest
from unittest.mock import patch
import native_log_save as original
import post_cleanup_log_save as h

class Scope(unittest.TestCase):
    def test_original_consumed_claim_untouched_and_new_scope_distinct(self):
        self.assertNotEqual(original.CLAIM,h.save.CLAIM)
        self.assertNotEqual(original.PLAN,h.save.PLAN)
        self.assertEqual(original.PRIVATE.name,'native-log-save-20261118')

    def test_claim_is_not_replaced_by_old_unverified_or_full_state(self):
        good=json.loads(h.PROOF.read_text());h.admit_cleanup(good)
        for field,value in (('freeBlocks',1),('used',10757019),('retval',-10001)):
            bad=copy.deepcopy(good);bad['storage'][field]=value
            with self.assertRaises(RuntimeError):h.admit_cleanup(bad)
        bad=copy.deepcopy(good);bad['removed_files_absent']=False
        with self.assertRaises(RuntimeError):h.admit_cleanup(bad)

    def test_offline_default_has_no_native_access(self):
        with patch.object(h.save.read,'BleakClient',side_effect=AssertionError('Hardware')):
            self.assertEqual(h.main([]),0)

if __name__=='__main__':unittest.main(verbosity=2)
