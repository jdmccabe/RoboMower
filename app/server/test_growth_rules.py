"""Growth projections, saved peak schedules and the scoped calendar workflow."""
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from .growth_rules import GrowthProfiles, assess_growth
from .main import create_app
from .service import CompanionService
from .store import Store
from .test_editors import EditorClient, TASK
from .test_schedule_exceptions import BASE
from .weather_rules import WeatherError


PROFILE = {'latitude':39.78,'longitude':-89.65,'turf_type':'cool','minimum_percent':60}
TARGET = {'expected_mower_id':'real-mower','area_id':7}


def daily(now,temperatures):
    day=int(now.timestamp())//86400*86400
    return {'utc_offset_seconds':0,'daily_units':{'time':'unixtime','temperature_2m_mean':'°C'},
            'daily':{'time':[day+offset*86400 for offset in range(7)],'temperature_2m_mean':list(temperatures)}}


class GrowthAssessmentTests(unittest.TestCase):
    def test_daily_pace_index_and_minimum_scale_the_peak_windows(self):
        disabled={**TASK,'monday':False}
        tasks=[{**TASK,'sunday':True},disabled]
        forecast=daily(BASE,[20,20,20,20,0,0,0])
        result=assess_growth({**PROFILE,'tasks':tasks},forecast,BASE)
        self.assertEqual((result['growth_percent'],result['applied_percent']),(57,60))
        self.assertEqual((result['reference_minutes'],result['proposed_minutes']),(180,108))
        self.assertEqual(result['tasks'],[{**TASK,'sunday':True,'duration':54},disabled])
        self.assertEqual(result['days'][0],{'date':'2026-11-10','temperature_c':20,'growth_percent':100})
        self.assertEqual(result['days'][-1]['date'],'2026-11-16')
        self.assertEqual(tasks[0]['duration'],90)

    def test_peak_restores_original_and_zero_disables_the_selected_scope(self):
        warm={**PROFILE,'turf_type':'warm','minimum_percent':0,'tasks':[TASK]}
        peak=assess_growth(warm,daily(BASE,[35]*7),BASE)
        cold=assess_growth(warm,daily(BASE,[0]*7),BASE)
        self.assertEqual((peak['growth_percent'],peak['tasks']),(100,[TASK]))
        self.assertEqual((cold['applied_percent'],cold['proposed_minutes']),(0,0))
        self.assertEqual(cold['tasks'],[{**TASK,'monday':False}])

    def test_incomplete_or_stale_days_never_propose_a_schedule(self):
        malformed=daily(BASE,[20]*7)
        malformed['daily']['time'][3]+=60
        wrong_units=daily(BASE,[68]*7)
        wrong_units['daily_units']['temperature_2m_mean']='°F'
        for forecast in (daily(BASE,[None]*7),daily(BASE,[20]*6),daily(BASE-timedelta(days=1),[20]*7),malformed,wrong_units):
            with self.subTest(forecast=forecast),self.assertRaises(WeatherError):
                assess_growth({**PROFILE,'tasks':[TASK]},forecast,BASE)


class GrowthProfileTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temp=TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'growth.sqlite3'
        self.forecast_calls=[]
        self.enterContext(patch('app.server.service.utc_now',return_value=BASE.isoformat()))
        self.service=CompanionService(Store(self.path),EditorClient,growth_fetcher=self.forecast)
        self.addCleanup(self.service.close)
        self.service.connect('fixture-key','fixture-secret')

    def forecast(self,latitude,longitude):
        self.forecast_calls.append((latitude,longitude))
        return daily(BASE,[0]*7)

    def save(self,revision=0,tasks=None,**changes):
        return self.service.save_growth_profile('real-mower',7,revision,{**PROFILE,**changes},tasks)

    def test_profile_persists_and_a_shorter_schedule_does_not_become_the_peak(self):
        saved=self.save(tasks=[TASK])
        shortened=self.service.preview_growth('real-mower',7,saved['revision'])
        self.assertEqual(shortened['tasks'],[{**TASK,'duration':54}])
        reopened=GrowthProfiles(Store(self.path)).read('real-mower',7)
        self.assertEqual(reopened['profile']['tasks'],[TASK])
        revised=self.save(saved['revision'],minimum_percent=50)
        self.assertEqual(revised['profile']['tasks'],[TASK])
        self.assertEqual(self.service.preview_growth('real-mower',7,revised['revision'])['proposed_minutes'],45)
        self.assertEqual(self.forecast_calls,[(39.78,-89.65)]*2)

    def test_scope_invalid_settings_and_stale_revision_fail_before_fetch(self):
        with self.assertRaisesRegex(ValueError,'peak-growth'):
            self.save()
        for tasks in ([{**TASK,'workAreaId':8}],[{**TASK,'monday':False}]):
            with self.assertRaises(ValueError):
                self.save(tasks=tasks)
        with self.assertRaises(ValueError):
            self.save(tasks=[TASK],longitude=-89.651)
        saved=self.save(tasks=[TASK])
        for mid,area,revision in [('other-mower',7,saved['revision']),('real-mower',None,saved['revision']),
                                  ('real-mower',8,saved['revision']),('real-mower',7,0)]:
            with self.assertRaises(ValueError):
                self.service.preview_growth(mid,area,revision)
        with self.assertRaises(ValueError):
            self.save(tasks=[TASK])
        self.assertEqual(self.forecast_calls,[])

    def test_profile_change_during_forecast_discards_the_result(self):
        saved=self.save(tasks=[TASK])

        def change_then_fetch(latitude,longitude):
            self.save(saved['revision'],minimum_percent=75)
            return self.forecast(latitude,longitude)

        with patch.object(self.service,'growth_fetcher',side_effect=change_then_fetch):
            with self.assertRaisesRegex(ValueError,'profile changed'):
                self.service.preview_growth('real-mower',7,saved['revision'])

    def test_api_preview_never_writes_and_explicit_save_uses_calendar_fingerprint(self):
        self.service.vault.forget()
        client=self.service.client
        with TestClient(create_app(self.service)) as api:
            loaded=api.get('/api/growth-profile',params=TARGET).json()
            self.assertIsNone(loaded['profile'])
            save=api.post('/api/growth-profile',json={**TARGET,**PROFILE,'expected_revision':0,'tasks':[TASK]})
            self.assertEqual(save.status_code,200,save.text)
            revision=save.json()['revision']
            preview=api.post('/api/growth-preview',json={**TARGET,'expected_revision':revision})
            self.assertEqual(preview.status_code,200,preview.text)
            self.assertEqual(preview.json()['area_id'],7)
            self.assertEqual(preview.json()['mower_id'],'real-mower')
            self.assertFalse(any(c[0]=='POST' for c in client.calls if isinstance(c,tuple)))
            fingerprint=self.service.details('calendar',7,download=True)['fingerprint']
            write=api.post('/api/commands',json={'request_id':'73d254a3-e793-42fd-9912-185f37ca38e8',
              'expected_mower_id':'real-mower','kind':'SetCalendar','params':{'tasks':preview.json()['tasks'],
              'area_id':7,'expected_fingerprint':fingerprint}})
            self.assertEqual(write.status_code,200,write.text)
            self.assertEqual(write.json()['commands'][0]['status'],'accepted')
        writes=[call for call in client.calls if isinstance(call,tuple) and call[0]=='POST']
        self.assertEqual(writes,[('POST','/mowers/real-mower/workAreas/7/calendar',
            {'data':{'type':'calendar','attributes':{'tasks':[{**TASK,'duration':54}]}}})])
