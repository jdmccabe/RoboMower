"""PC app sees committed native uploads without a cloud or hardware read."""
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from .collector_protocol import encode_file
from .collector_store import CollectorProfile, CollectorStore
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_collector_delivery import DEVICE, KEY, native_file
from .test_map_location_service import Client


class CollectorHistoryDeliveryTests(unittest.TestCase):
    def test_run_and_saved_file_history_survive_service_reopen_without_hardware_or_cloud_reads(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces';root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as directory:
            path=Path(directory)/'observations.sqlite3'
            for iteration in range(2):
                service=CompanionService(Store(path),Client)
                try:
                    service.connect('fixture','fixture')
                    serial=int(service.snapshot['mower']['serial_number']);mid=service.snapshot['mower']['id']
                    if not iteration:
                        inbox=CollectorStore(path.parent/'onboard/received.sqlite3')
                        profile={DEVICE:CollectorProfile(mid,serial,KEY)}
                        for number,cycles in enumerate((range(12),range(12,24),range(26,38))):
                            inbox.accept(encode_file(DEVICE,serial,number,native_file(cycles),KEY),profile)
                    service.client.request=lambda *args,**kwargs:self.fail('History attempted a cloud request')
                    with TestClient(create_app(service)) as client:
                        target={'expected_mower_id':mid,'expected_source':'cloud','view':'native_logs'}
                        response=client.get('/api/telemetry-history',params=target)
                        self.assertEqual(response.status_code,200,response.text)
                        data=response.json()
                        self.assertEqual(data['delivery']['samples_in_window'],36)
                        self.assertEqual(data['boot_sampling']['unreceived_sequences'],'2')
                        roll=next(channel for channel in data['series'] if channel['key']=='roll')['points']
                        self.assertEqual(sum(point['break_before'] for point in roll),2)
                        self.assertEqual(roll[0]['value'],-1)
                        self.assertEqual(client.get('/api/telemetry-history',params={**target,'boot_session':data['boot_session']}).json(),data)
                        files=client.get('/api/native-telemetry/collector',params={'expected_mower_id':mid})
                        self.assertEqual(files.status_code,200,files.text)
                        self.assertEqual(len(files.json()['files']),3)
                        self.assertEqual(files.json()['file']['source'],'authenticated_native_wifi')
                        self.assertEqual(files.json()['delivery']['state'],'unconfigured')
                        wrong=client.get('/api/telemetry-history',params={**target,'expected_mower_id':'another'})
                        self.assertEqual(wrong.status_code,400)
                finally:service.close()


if __name__=='__main__':unittest.main()
