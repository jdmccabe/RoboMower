"""Reported versions and board inventory retain their own device and capture scope."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from .firmware_inventory import FirmwareInventory
from .main import create_app
from .map_locations import VERSION
from .service import CompanionService
from .store import Store
from .test_map_location_service import Client
from .test_map_locations import MID,SERIAL,snapshot

ROOT=Path(__file__).resolve().parents[2]
STAMP=datetime(2026,11,10,20,0,tzinfo=timezone.utc)
SCHEMA=json.loads((ROOT/'firmware-research/firmware_inventory_schema.json').read_text(encoding='utf-8'))
METHODS={method['key']:method for method in SCHEMA['methods']}


def row(key,value,at,index=None):
    return {'operation':METHODS[key]['operation'],'index':index,'result':0,'value':value,'observed_at':at.isoformat()}


def capture(at=STAMP):
    nodes=[]
    for index,values in enumerate((
        {'name':'Main','node_type':40,'board_type':'18.1','serial_number':'BOARD-1',
         'application_version':VERSION,'boot_version':'Main-Boot-4.0'},
        {'name':'WifiBle','node_type':58,'board_type':'0.0','serial_number':'',
         'application_version':'WifiBle-3.2','boot_version':''},
    )):
        fields={key:row(key,value,at,index) for key,value in values.items()}
        nodes.append({'index':index,'fields':fields,
                      'identity_after':{key:row(key,values[key],at,index) for key in ('name','node_type','serial_number')}})
    raw=(ROOT/'firmware-research/firmware_inventory_schema.json').read_bytes()
    return {'status':'PUBLIC_FIRMWARE_INVENTORY_CAPTURED','schema_sha256':sha256(raw).hexdigest(),
            'identity_verified':True,'identity':{'serial_number':SERIAL,'version':VERSION},
            'identity_observed_at':at.isoformat(),'captured_at':at.isoformat(),
            'finished_at':(at+timedelta(seconds=5)).isoformat(),'package':row('package','112.3',at),
            'inventory':{'count_before':row('count',2,at),'refresh':None,'count_after':None,
                         'count_final':row('count',2,at),'nodes':nodes}}


class Bridge:
    busy=False
    def __init__(self):
        self.calls=0
        self.fail=False
    def configured(self,snapshot):
        return True
    def capture(self,snapshot):
        self.calls+=1
        if self.fail:
            raise ValueError('The nearby inventory read failed.')
        return capture(datetime.now(timezone.utc))


class FirmwareInventoryTests(unittest.TestCase):
    def setUp(self):
        root=ROOT/'app/private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temporary=TemporaryDirectory(dir=root)
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.cache=FirmwareInventory(self.root/'firmware-inventory')

    def test_actual_versions_and_zero_board_revision_are_distinct_from_research_reference(self):
        self.cache.accept(snapshot(),capture())
        report=self.cache.view(snapshot(),now=STAMP+timedelta(seconds=8))
        self.assertEqual(report['main']['version'],VERSION)
        self.assertEqual(report['main']['package'],'112.3')
        self.assertEqual(report['inventory']['source'],'current_capture')
        self.assertEqual(report['inventory']['nodes'][1]['board_type'],'0.0')
        self.assertEqual(report['inventory']['nodes'][1]['serial_number'],'')
        self.assertEqual(report['inventory']['nodes'][0]['boot_version'],'Main-Boot-4.0')
        self.assertTrue(report['inventory']['nodes'][0]['stable'])
        self.assertEqual(report['baseline']['image_sha256'],'0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45')
        self.assertFalse(report['baseline']['current_image_verified'])
        self.assertEqual(report['freshness'],'recent')
        self.assertEqual(self.cache.view(snapshot(),now=STAMP+timedelta(minutes=3))['freshness'],'stale')

    def test_partial_or_changed_inventory_and_new_version_retain_dated_previous_board_list(self):
        self.cache.accept(snapshot(),capture())
        original=self.cache.view(snapshot(),now=STAMP)['inventory']
        later=STAMP+timedelta(minutes=1)
        changed=capture(later)
        changed['inventory']['count_final']=row('count',3,later)
        self.cache.accept(snapshot(),changed)
        report=self.cache.view(snapshot(),now=later)
        self.assertEqual(report['inventory_status'],'changed_during_read')
        self.assertEqual(report['inventory']['source'],'previous_capture')
        self.assertEqual(report['inventory']['read_at'],original['read_at'])
        empty=capture(later+timedelta(minutes=1))
        at=later+timedelta(minutes=1)
        empty['inventory']={'count_before':row('count',0,at),'refresh':row('refresh',None,at),
                            'count_after':row('count',0,at),'count_final':None,'nodes':[]}
        self.cache.accept(snapshot(),empty)
        self.assertEqual(self.cache.view(snapshot(),now=at)['inventory_status'],'empty')
        unsupported=capture(at+timedelta(minutes=1))
        unsupported['identity']['version']='40.16_Main-App-P21NA_113.0'
        unsupported.update(package=None,inventory=None)
        self.cache.accept(snapshot(),unsupported)
        report=self.cache.view(snapshot(),now=at+timedelta(minutes=1))
        self.assertEqual(report['main']['version'],'40.16_Main-App-P21NA_113.0')
        self.assertEqual(report['inventory_status'],'unsupported_version')
        self.assertEqual(report['inventory']['main_version'],VERSION)
        self.assertEqual(report['inventory']['read_at'],original['read_at'])

    def test_failed_optional_field_and_unstable_node_identity_do_not_invent_versions(self):
        record=capture()
        field=record['inventory']['nodes'][0]['fields']['boot_version']
        field.update(result=1,value=None)
        record['inventory']['nodes'][1]['identity_after']['serial_number']['value']='REPLACED'
        self.cache.accept(snapshot(),record)
        nodes=self.cache.view(snapshot(),now=STAMP)['inventory']['nodes']
        self.assertIsNone(nodes[0]['boot_version'])
        self.assertFalse(nodes[1]['stable'])
        self.assertIsNone(nodes[1]['application_version'])
        before=self.cache.path(MID).read_bytes()
        for change in ('identity','schema','index','operation','type','time'):
            invalid=deepcopy(capture())
            target=invalid['inventory']['nodes'][0]['fields']['node_type']
            if change=='identity':invalid['identity']['serial_number']+=1
            elif change=='schema':invalid['schema_sha256']='0'*64
            elif change=='index':target['index']=31
            elif change=='operation':target['operation']=[4586,4]
            elif change=='type':target['value']=True
            else:target['observed_at']=(STAMP+timedelta(minutes=5)).isoformat()
            with self.assertRaises(ValueError,msg=change):
                self.cache.accept(snapshot(),invalid)
            self.assertEqual(self.cache.path(MID).read_bytes(),before)

    def test_asynchronous_discovery_is_settled_or_retained_as_in_progress(self):
        record=capture()
        inventory=record['inventory']
        inventory.update(count_before=row('count',0,STAMP),refresh=row('refresh',None,STAMP),
            count_after=row('count',1,STAMP),settle_counts=[row('count',value,STAMP) for value in (1,2,2,2)],
            discovery_stable=True)
        self.cache.accept(snapshot(),record)
        self.assertEqual(self.cache.view(snapshot(),now=STAMP)['inventory']['node_count'],2)
        later=capture(STAMP+timedelta(minutes=1))
        later['inventory'].update(settle_counts=[row('count',value,STAMP+timedelta(minutes=1)) for value in (1,2,1,2,1,2,1)],
            discovery_stable=False,nodes=[],count_final=None)
        self.cache.accept(snapshot(),later)
        report=self.cache.view(snapshot(),now=STAMP+timedelta(minutes=1))
        self.assertEqual(report['inventory_status'],'discovering')
        self.assertEqual(report['inventory']['source'],'previous_capture')
        self.assertEqual(report['inventory']['node_count'],2)

    def test_http_cache_reads_are_passive_and_nearby_request_is_mower_bound(self):
        bridge=Bridge()
        service=CompanionService(Store(self.root/'observations.sqlite3'),Client,inventory_bridge=bridge)
        self.addCleanup(service.close)
        target={'expected_mower_id':MID}
        with TestClient(create_app(service)) as browser:
            self.assertEqual(browser.get('/api/firmware-inventory',params=target).json()['status'],'not_connected')
            browser.post('/api/connect',json={'key':'fixture','secret':'fixture'})
            service.vault.forget()
            self.assertEqual(browser.get('/api/firmware-inventory',params=target).json()['status'],'needs_read')
            self.assertEqual(bridge.calls,0)
            path='/api/firmware-inventory/read'
            self.assertEqual(browser.post(path,json={'expected_mower_id':'other'}).status_code,400)
            self.assertEqual(browser.post(path,json={**target,'pin':'1234'}).status_code,422)
            self.assertEqual(bridge.calls,0)
            result=browser.post(path,json=target)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(bridge.calls,1)
            self.assertEqual(browser.get('/api/firmware-inventory',params=target).json()['capture'],result.json()['capture'])
            self.assertEqual(bridge.calls,1)
            bridge.fail=True
            self.assertEqual(browser.post(path,json=target).status_code,400)
            self.assertEqual(browser.get('/api/firmware-inventory',params=target).json()['capture'],result.json()['capture'])
