from datetime import datetime,timezone
from pathlib import Path
import tempfile
import unittest
from .store import Store
from .ground_notes import GroundNotes

MID='fixture';SHA='a'*64;OTHER='b'*64;ID='11111111-1111-4111-8111-111111111111'
def entry(**changes):return {'id':ID,'point':[1000,2000],'radius_mm':1000,'kind':'wet','text':'Wet ground near a root','expires_at':None,**changes}
def site(sha=SHA):return {'source_sha256':sha,'bounds':[0,0,10000,10000]}

class GroundNoteTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'data.sqlite3');self.notes=GroundNotes(self.store)

    def test_persistence_idempotency_source_isolation_and_revision_conflict(self):
        first=self.notes.save('cloud',MID,site(),entry(),None)
        self.assertEqual(self.notes.save('cloud',MID,site(),entry(),None)['revision'],first['revision'])
        self.assertEqual(GroundNotes(Store(self.store.path)).list('cloud',MID,site())['entries'][0]['text'],entry()['text'])
        self.assertEqual(self.notes.list('demo',MID,site())['entries'],[])
        changed=self.notes.save('cloud',MID,site(),entry(text='Root exposed'),first['revision'])
        with self.assertRaisesRegex(ValueError,'changed'):self.notes.save('cloud',MID,site(),entry(text='Stale edit'),first['revision'])
        with self.assertRaises(ValueError):self.notes.save('cloud','other',site(),entry(),None)
        self.assertEqual(self.notes.list('cloud',MID,site())['entries'][0]['revision'],changed['revision'])

    def test_invalid_coordinates_radius_kind_and_text_do_not_create_notes(self):
        for changes in ({'point':[float('nan'),1]},{'point':[-1,2]},{'point':[True,0]},{'radius_mm':0},{'radius_mm':50001},{'kind':'command'},{'text':''},{'expires_at':'yesterday'}):
            with self.assertRaises(ValueError):self.notes.save('cloud',MID,site(),entry(**changes),None)
        self.assertEqual(self.notes.list('cloud',MID,site())['entries'],[])

    def test_expiry_and_map_change_hide_markers_without_deleting_notes(self):
        saved=self.notes.save('cloud',MID,site(),entry(expires_at='2026-11-04T00:00:00Z'),None)
        result=self.notes.list('cloud',MID,site(OTHER),now=datetime(2026,11,5,tzinfo=timezone.utc))
        self.assertTrue(result['entries'][0]['expired']);self.assertFalse(result['entries'][0]['current_map'])
        moved=self.notes.save('cloud',MID,site(OTHER),entry(point=[3000,4000],expires_at=None),saved['revision'])
        self.assertEqual(moved['map_sha256'],OTHER)
        self.assertEqual(len(self.notes.list('cloud',MID,site(OTHER))['entries']),1)

    def test_remove_requires_original_workspace_and_revision(self):
        saved=self.notes.save('cloud',MID,site(),entry(),None)
        with self.assertRaises(ValueError):self.notes.remove('cloud','other',ID,saved['revision'])
        with self.assertRaises(ValueError):self.notes.remove('cloud',MID,ID,'f'*64)
        self.assertEqual(len(self.notes.list('cloud',MID,site())['entries']),1)
        self.notes.remove('cloud',MID,ID,saved['revision'])
        self.assertEqual(self.notes.list('cloud',MID,site())['entries'],[])

if __name__=='__main__':unittest.main()
