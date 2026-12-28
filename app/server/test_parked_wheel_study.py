import unittest
from .parked_wheel_study import evaluate,once,WINDOW

def workspace(**status):
    base=dict(mode='POI',state='RESTRICTED',activity='STOPPED_IN_GARDEN',error_code=0)
    return dict(mode='live',snapshot=dict(mower=dict(id='m'),source='cloud',status={**base,**status},
        source_timestamp=50000,observed_at='1970-01-01T00:00:52+00:00',connected=True),
        commands=[dict(id='test',kind='ParkAtMaintenancePoint',status='accepted',created_at='1970-01-01T00:00:10+00:00')])

class ParkedStudy(unittest.TestCase):
    def test_eligibility(self):
        self.assertEqual(evaluate(workspace(),'m','test',53),'ready')
        for state in [workspace(error_code=62),workspace(activity='GOING_HOME'),workspace(activity='CHARGING'),
                      workspace(mode='MAIN_AREA'),workspace(state='STOPPED'),workspace(state='PAUSED')]:
            self.assertNotEqual(evaluate(state,'m','test',53),'ready')
        for args in [('m','wrong',53),('another','test',53),('m','test',WINDOW+11),('m','test',240)]:
            self.assertNotEqual(evaluate(workspace(),*args),'ready')

    def test_wait_until_clear_and_stop_after_one_read_even_on_failure(self):
        for fail in [False,True]:
            reports=iter([workspace(error_code=62),workspace(activity='LEAVING'),workspace(),workspace()])
            writes=[];log=[]
            def read(path,body=None):
                if path=='workspace':return next(reports)
                if path=='native-telemetry':return dict(mower_id='m',map_sha256='a'*64,configured=True)
                writes.append((path,body))
                if fail:raise TimeoutError()
                return dict(mower_id='m',latest_capture=dict(capture_id='new',status='ready',wheel_study=dict(samples=12)))
            def run():once('m','test',lambda state,*args:log.append(state),read,lambda:53,lambda _:None)
            if fail:self.assertRaises(TimeoutError,run)
            else:run()
            self.assertEqual(writes,[('native-telemetry/wheel-study',dict(expected_mower_id='m',expected_map_sha256='a'*64))])
            self.assertEqual(log[-1],'capture_requested_once' if fail else 'captured')
