from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
from .main import create_app
from .service import CompanionService
from .store import Store
from .map_locations import LocationError
from .test_map_locations import capture, snapshot, SERIAL

SVG=b'<svg><polygon fill="green" points="-10000,-10000 20000,-10000 20000,20000 -10000,20000"/><polyline stroke="yellow" points="1200,2300 4500,2300"/></svg>'


class Client:
    def __init__(self,*args): self.calls=[]
    def mowers(self): return {'data':[{'id':'location-fixture','attributes':{'system':{'name':'Fixture','model':'440 iQ'}}}]}
    def mower(self,mid):
        return {'data':{'id':mid,'attributes':{'system':{'name':'Fixture','model':'440 iQ','serialNumber':SERIAL},'mower':{'state':'STOPPED'},'positions':snapshot()['positions']}}}
    def close(self): pass


class Bridge:
    busy=False
    def __init__(self): self.calls=0;self.fail=False
    def configured(self,snapshot): return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail: raise LocationError('Fixture nearby failure; previous positions retained.')
        record=deepcopy(capture())
        stamp=datetime.now(timezone.utc).isoformat()
        record.update(captured_at=stamp,finished_at=stamp)
        for row in record['queries']:row['observed_at']=stamp
        return record


class LocationServiceTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=root);self.addCleanup(self.temp.cleanup)
        self.bridge=Bridge()
        self.service=CompanionService(Store(Path(self.temp.name)/'observations.sqlite3'),Client,
            map_fetcher=lambda *a:SVG,location_bridge=self.bridge)
        self.addCleanup(self.service.close)

    def test_cached_reads_never_touch_radio_and_disconnect_hides_private_positions(self):
        self.assertEqual(self.service.map_locations()['status'],'not_connected')
        self.service.connect('fixture-key','fixture-secret')
        self.service.site_map(download=True)
        self.assertEqual(self.service.map_locations()['status'],'needs_read')
        self.assertEqual(self.bridge.calls,0)
        result=self.service.read_map_locations('location-fixture')
        self.assertEqual(result['status'],'ready')
        self.assertEqual(self.bridge.calls,1)
        self.service.map_locations();self.service.view()
        self.assertEqual(self.bridge.calls,1)
        self.service.demo()
        self.assertEqual(self.service.map_locations(),{'status':'not_connected','markers':[]})

    def test_edited_map_http_positions_revalidate_without_a_new_radio_read(self):
        with TestClient(create_app(self.service)) as client:
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            old=client.post('/api/site-map/download').json()
            self.assertEqual(client.post('/api/map-locations/read',json={'expected_mower_id':'location-fixture'}).status_code,200)
            before=self.service.locations.path('location-fixture').read_bytes()
            self.service.map_fetcher=lambda *a:SVG.replace(b'</svg>',b'<polygon fill="green" points="0,0 1000,0 0,1000"/></svg>')
            new=client.post('/api/site-map/download').json()
            self.assertNotEqual(old['source_sha256'],new['source_sha256'])
            response=client.get('/api/map-locations')
            self.assertEqual(response.status_code,200)
            result=response.json()
            self.assertEqual(result['map_sha256'],new['source_sha256'])
            self.assertTrue(result['calibration_revalidated'])
            self.assertTrue(all(m['available'] for m in result['markers'][:3]))
            terrain=client.get('/api/terrain',params={'expected_mower_id':'location-fixture','expected_map_sha256':new['source_sha256']})
            self.assertEqual(terrain.status_code,200)
            self.assertEqual(terrain.json()['status'],'ready')
            self.assertEqual(terrain.json()['measurement_source'],'mower_reported')
            self.assertIsNone(terrain.json()['calibration'])
            target={'expected_mower_id':'location-fixture','expected_map_sha256':new['source_sha256']}
            coverage=client.get('/api/coverage',params=target).json()
            self.assertEqual(coverage['status'],'needs_calibration')
            self.assertEqual(coverage['recorded_activity']['status'],'ready')
            self.assertEqual(client.get('/api/fault-reports').json()['status'],'ready')
            self.assertEqual(client.get('/api/fault-episode-map',params=target).json()['status'],'ready')
            self.assertEqual(client.get('/api/satellite-search-map',params=target).json()['status'],'ready')
            self.assertEqual(self.bridge.calls,1)
            self.assertEqual(self.service.locations.path('location-fixture').read_bytes(),before)
            self.assertEqual(response.headers['cache-control'],'no-store')
            self.service.map_fetcher=lambda *a:SVG.replace(b'1200,2300',b'2200,2300',1)
            moved=client.post('/api/site-map/download').json()
            changed={**target,'expected_map_sha256':moved['source_sha256']}
            self.assertEqual(client.get('/api/coverage',params=changed).json()['status'],'needs_registration')
            self.assertEqual(self.bridge.calls,1)

    def test_failed_read_keeps_accepted_markers(self):
        self.service.connect('fixture-key','fixture-secret');self.service.site_map(download=True)
        good=self.service.read_map_locations('location-fixture')
        self.bridge.fail=True
        with self.assertRaises(LocationError):self.service.read_map_locations('location-fixture')
        after=self.service.map_locations()
        self.assertEqual(after['markers'][0]['point'],good['markers'][0]['point'])
        self.assertIn('failure',after['last_error'])

    def test_http_reader_is_fixed_and_selected_mower_bound(self):
        with TestClient(create_app(self.service)) as client:
            client.post('/api/connect',json={'key':'fixture-key','secret':'fixture-secret'})
            client.post('/api/site-map/download')
            self.assertEqual(client.post('/api/map-locations/read',json={'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(client.post('/api/map-locations/read',json={'expected_mower_id':'location-fixture','address':'00:00:00:00:00:00'}).status_code,422)
            self.assertEqual(client.post('/api/map-locations/read',json={'expected_mower_id':'location-fixture'},headers={'Origin':'https://example.test'}).status_code,403)
            self.assertEqual(self.bridge.calls,0)
            result=client.post('/api/map-locations/read',json={'expected_mower_id':'location-fixture'})
            self.assertEqual(result.status_code,200)
            self.assertEqual(len(result.json()['markers']),4)
            self.assertEqual(self.bridge.calls,1)
            self.assertEqual(client.get('/api/map-locations').headers['cache-control'],'no-store')


if __name__=='__main__':unittest.main()
