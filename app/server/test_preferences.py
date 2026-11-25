from pathlib import Path
import tempfile
import unittest

from .store import Store
from .preferences import Preferences


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'data.sqlite3');self.prefs=Preferences(self.store)

    def test_defaults_persistence_and_conflicting_saves(self):
        original=self.prefs.read();values={**original['values'],'units':'imperial','time_format':'24','quiet_start':'22:00','quiet_end':'07:00'}
        saved=self.prefs.save(values,original['revision'])
        self.assertEqual(Preferences(Store(self.store.path)).read(),saved)
        with self.assertRaisesRegex(ValueError,'changed'):self.prefs.save(original['values'],original['revision'])
        self.assertEqual(self.prefs.read(),saved)

    def test_invalid_or_extra_preferences_never_replace_saved_values(self):
        original=self.prefs.read()
        for change in ({'desktop_notifications':'yes'},{'quiet_start':'29:00'},{'timezone':'bad'},{'units':'yards'},{'unknown':1},{'text_scale':8}):
            with self.assertRaises(ValueError):self.prefs.save({**original['values'],**change},original['revision'])
            self.assertEqual(self.prefs.read(),original)


if __name__=='__main__':unittest.main()
