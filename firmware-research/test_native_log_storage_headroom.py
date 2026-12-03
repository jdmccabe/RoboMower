"""Existing exact-file cleanup tests rebound to the newly archived fixed set."""
import unittest
import native_log_storage_headroom as adapter
legacy=adapter.h.package.isolated('test_owner_logging_storage_cleanup')
legacy.h=adapter.core
class FixedHeadroomGuards(legacy.Guards):
 def test_existing_owner_signed_archives_and_current_sources_are_disjoint(self):
  entries=adapter.core.backups()
  self.assertEqual(set(entries),adapter.core.NAMES)
  self.assertEqual(len(entries),16)
  self.assertEqual(sum(r['bytes'] for r in entries.values()),2131968)
  self.assertFalse(adapter.core.NAMES&adapter.core.PROTECTED)
  for package in (adapter.h.package, __import__('native_log_client_package')):
   for mode in ('diagnostic','restore'):
    name=package.assets(mode)['name'];self.assertIn(name,adapter.core.PROTECTED);self.assertNotIn(name,entries)
 def test_file_cleanup_accepts_pin_protection_on_but_installer_still_rejects_it(self):
  # The current separately qualified installer observes either typed preference.
  # Cleanup must preserve it and must never accept an unknown preference.
  state=legacy.state();state['pin_required']=1;before=dict(state)
  adapter.core.admit_files(state);adapter.h.admit(state,0)
  self.assertEqual(state,before)
  state['pin_required']=2
  with self.assertRaises(RuntimeError):adapter.core.admit_files(state)
class FixedHeadroomReplies(legacy.Replies):pass
if __name__=='__main__':unittest.main()
