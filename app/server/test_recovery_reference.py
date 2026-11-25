import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from .recovery_reference import build_reference, read_reference, save_reference


MODEL='1'*64


def recorded(minute, started):
    values=[
        ('MowerApp','GetState',{'mowerState':6 if started else 2}),
        ('MowerApp','GetError',{'errorCode':0}),
        ('StopButton','GetStatus',{'status':False}),
        ('StopButton','IsActivated',{'isActivated':not started}),
        ('StopButton','IsDeactivationBlocked',{'isDeactivationBlocked':True}),
        ('SafetySupervisor','GetSafeGates',{'wheelsOkToStart':started,'bladeOkToStart':False,'heightOkToStart':started}),
    ]
    return {'status':'READ_ONLY_TYPED_RECOVERY_GATES_CAPTURED','identity_verified':True,'model_sha256':MODEL,
            'started_utc':f'2026-11-02T04:{minute}:00+00:00','finished_utc':f'2026-11-02T04:{minute}:10+00:00',
            'queries':[{'family':family,'command':name,'result':0,'payload_hex':'PRIVATE',
                        'values':{key:{'value':value} for key,value in fields.items()}} for family,name,fields in values]}


def witnessed(document):
    raw=json.dumps(document).encode()
    return raw,hashlib.sha256(raw).hexdigest()


class RecoveryReferenceTests(unittest.TestCase):
    def test_compares_separate_gate_values_without_returning_raw_payloads(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as path:
            reference=build_reference('fixture',[witnessed(recorded(33,False)),witnessed(recorded(49,True))],MODEL)
            saved=save_reference(Path(path),reference)
            self.assertEqual(save_reference(Path(path),reference),saved)
            view=read_reference(Path(path),'fixture')
            self.assertEqual(view['status'],'ready')
            self.assertEqual(view['captures'][0]['started_utc'],'2026-11-02T04:33:00+00:00')
            rows={row['id']:row for row in view['rows']}
            self.assertEqual((rows['physical_stop']['before'],rows['physical_stop']['after']),('Released','Released'))
            self.assertEqual((rows['software_stop']['before'],rows['software_stop']['after']),('Active','Inactive'))
            self.assertEqual(rows['release_block']['comparison'],'same')
            self.assertEqual(rows['wheel_gate']['comparison'],'changed')
            self.assertEqual(rows['blade_gate']['after'],'Closed')
            self.assertEqual(rows['wheel_latch']['comparison'],'unknown')
            self.assertNotIn('PRIVATE',json.dumps(view))
            self.assertEqual(read_reference(Path(path),'another')['status'],'needs_import')

    def test_refuses_changed_witness_unverified_capture_and_wrong_order(self):
        before,after=witnessed(recorded(33,False)),witnessed(recorded(49,True))
        with self.assertRaisesRegex(ValueError,'checksum'):
            build_reference('fixture',[(before[0]+b' ',before[1]),after],MODEL)
        changed=recorded(33,False);changed['identity_verified']=False
        with self.assertRaisesRegex(ValueError,'identity'):
            build_reference('fixture',[witnessed(changed),after],MODEL)
        with self.assertRaisesRegex(ValueError,'order'):
            build_reference('fixture',[after,before],MODEL)

    def test_detects_changed_local_reference(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as path:
            reference=build_reference('fixture',[witnessed(recorded(33,False)),witnessed(recorded(49,True))],MODEL)
            saved=save_reference(Path(path),reference)
            doc=json.loads(saved.read_text(encoding='utf-8'));doc['payload']['captures'][1]['values']['blade_gate']=True
            saved.write_text(json.dumps(doc),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'checksum'):
                read_reference(Path(path),'fixture')
            with self.assertRaisesRegex(ValueError,'already exists'):
                save_reference(Path(path),reference)
