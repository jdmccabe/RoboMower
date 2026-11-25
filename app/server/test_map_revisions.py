from pathlib import Path
import tempfile
import unittest
from .site_map import MapCache,MapError
from .map_revisions import compare_maps,revisions,read_revision

def feature(points,*,key='object-0',source='',label='',kind='work_area',shape='polygon'):
    return {'id':key,'source_id':source,'label':label,'kind':kind,'shape':shape,'points':points}
def site(features):return {'features':features,'bounds':[0,0,10000,10000],'source_sha256':'a'*64}

class RevisionTests(unittest.TestCase):
    def test_reordering_and_polygon_start_or_direction_do_not_look_like_edits(self):
        a=feature([[0,0],[1000,0],[1000,1000],[0,1000]])
        b=feature([[0,0],[0,1000],[1000,1000],[1000,0]],key='object-7')
        line=feature([[1,2],[3,4]],key='object-1',shape='polyline',kind='transport_path')
        other=feature([[3,4],[1,2]],key='object-0',shape='polyline',kind='transport_path')
        result=compare_maps(site([a,line]),site([other,b]))
        self.assertEqual(result['counts'],{'added':0,'removed':0,'changed':0,'unchanged':2})

    def test_unique_source_or_label_matches_edits_but_unidentified_objects_stay_unmatched(self):
        a=feature([[0,0],[1000,0],[1000,1000]],source='stable',label='Before')
        b=feature([[0,0],[2000,0],[1000,1000]],source='stable',label='After')
        result=compare_maps(site([a]),site([b]))
        self.assertEqual(result['counts']['changed'],1)
        self.assertTrue(result['changes'][0]['geometry_changed'])
        self.assertTrue(result['changes'][0]['label_changed'])
        a['source_id']=b['source_id']='';a['label']=b['label']=''
        result=compare_maps(site([a]),site([b]))
        self.assertEqual(result['counts'],{'added':1,'removed':1,'changed':0,'unchanged':0})

    def test_duplicate_identifiers_never_collapse_multiple_objects(self):
        a=feature([[0,0],[1,0],[1,1]],source='duplicate')
        b=feature([[5,5],[6,5],[6,6]],source='duplicate')
        result=compare_maps(site([a,b]),site([b]))
        self.assertEqual(result['counts']['unchanged'],1);self.assertEqual(result['counts']['removed'],1)

    def test_existing_raw_downloads_are_deduplicated_and_wrong_revisions_cannot_open(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as directory:
            cache=MapCache(directory)
            raw=b'<svg><polygon fill="green" points="0,0 1000,0 1000,1000"/></svg>'
            first=cache.save('fixture',raw);cache.save('fixture',raw)
            data=revisions(cache,'fixture')
            self.assertEqual(len(data['versions']),1);self.assertEqual(data['versions'][0]['downloads'],2)
            self.assertEqual(read_revision(cache,'fixture',first['source_sha256'])['geometry_count'],1)
            for mid,sha in (('other',first['source_sha256']),('fixture','../latest'),('fixture','f'*64)):
                with self.assertRaises(MapError):read_revision(cache,mid,sha)
            self.assertEqual(cache.read('fixture')['source_sha256'],first['source_sha256'])

if __name__=='__main__':unittest.main()
