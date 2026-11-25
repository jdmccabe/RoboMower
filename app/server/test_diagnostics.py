from copy import deepcopy
import hashlib,json
import unittest
from .diagnostics import diagnostic_document
from .service import demo_snapshot

class DiagnosticTests(unittest.TestCase):
    def test_export_is_an_allowlist_not_a_best_effort_free_text_scrubber(self):
        snapshot=demo_snapshot();snapshot['source']='cloud';snapshot['mower'].update(id='PRIVATE_SENTINEL',name='PRIVATE_SENTINEL',serial_number='PRIVATE_SENTINEL')
        snapshot.update(positions=[{'latitude':45.1234567,'longitude':-90.1234567}],settings={'secret':'PRIVATE_SENTINEL'},note='PRIVATE_SENTINEL')
        snapshot['status']['inactive_reason']='PRIVATE_SENTINEL'
        snapshot['work_areas'][0]['name']='PRIVATE_SENTINEL'
        events=[{'id':'PRIVATE_SENTINEL','observed_at':snapshot['observed_at'],'kind':'fault','title':'PRIVATE_SENTINEL',
                 'data':{'error_code':25,'note':'PRIVATE_SENTINEL','point':[45.1234567,-90.1234567]}}]
        messages={'data':{'messages':[{'code':25,'time':123456,'severity':'WARNING','latitude':45.1234567,'longitude':-90.1234567,'text':'PRIVATE_SENTINEL'}]}}
        result=diagnostic_document(snapshot,[],events,[],messages)
        self.assertNotIn('PRIVATE_SENTINEL',json.dumps(result));self.assertNotIn('45.1234567',json.dumps(result))
        payload=json.loads(result['payload_json'])
        self.assertEqual(payload['observations'][0]['status']['inactive_reason'],'UNKNOWN')
        self.assertEqual(payload['events'][0]['data']['error_code'],25)
        self.assertEqual(payload['messages'][0]['time'],123456)
        self.assertEqual(hashlib.sha256(result['payload_json'].encode()).hexdigest(),result['sha256'])

    def test_history_is_bounded_and_timestamps_keep_their_clock_meaning(self):
        s=demo_snapshot();rows=[]
        for index in range(505):
            row=deepcopy(s);row['observed_at']=f'2026-11-03T{index//60:02d}:{index%60:02d}:00+00:00';rows.append(row)
        s=deepcopy(rows[-1]);s['source_timestamp']=12345
        payload=json.loads(diagnostic_document(s,list(reversed(rows)),[],[],None)['payload_json'])
        self.assertEqual(len(payload['observations']),500)
        self.assertEqual(payload['observations'][-1]['observed_at'],s['observed_at'])
        self.assertEqual(payload['observations'][-1]['source_timestamp'],12345)
        self.assertTrue(payload['limits']['observations_truncated'])
        self.assertEqual(payload['redaction']['timestamps'],'raw status UTC ms; raw messages local s or ms; no timezone conversion')

if __name__=='__main__':unittest.main()
