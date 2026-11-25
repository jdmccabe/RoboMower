"""Forecast-triggered parking with a fake forecast and an isolated account."""
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from .main import create_app
from .service import CompanionService
from .store import Store
from .test_schedule_events import EventClient, FIRST, window
from .test_schedule_exceptions import BASE, planner
from .weather_rules import WeatherError, assess_forecast


RULE = {'latitude':39.78,'longitude':-89.65,'enabled':True,'rain_enabled':True,
        'frost_enabled':True,'rain_mm':0.2,'frost_c':5.0,'dry_minutes':15}


def forecast(now, *, rain=(9,0.3,0), showers=(0,0.2,0), temperature=(7,4,9)):
    hour=int(now.timestamp())//3600*3600
    return {'utc_offset_seconds':0,'hourly_units':{'temperature_2m':'°C','rain':'mm','showers':'mm','time':'unixtime'},
            'hourly':{'time':[hour,hour+3600,hour+7200],'rain':list(rain),
                      'showers':list(showers),'temperature_2m':list(temperature)}}


class ForecastAssessmentTests(unittest.TestCase):
    def test_uses_rain_at_the_interval_end_and_frost_at_both_endpoints(self):
        now=BASE+timedelta(minutes=15)
        result=assess_forecast(RULE,forecast(now),now)
        self.assertEqual(result['triggers'],['rain','frost'])
        self.assertEqual(result['forecast']['rain_mm'],0.5)
        self.assertEqual(result['forecast']['low_c'],4)
        self.assertEqual(result['hold_until'],'2026-11-10T21:15:00.000Z')
        clear=assess_forecast(RULE,forecast(now,rain=(9,0,0),showers=(0,0,0),temperature=(7,8,9)),now)
        self.assertEqual(clear['triggers'],[])
        frost=assess_forecast({**RULE,'rain_enabled':False},forecast(now),now)
        self.assertEqual(frost['hold_until'],'2026-11-10T21:00:00.000Z')

    def test_missing_current_hour_or_wrong_units_fail_closed(self):
        now=BASE+timedelta(minutes=15)
        wrong=forecast(now)
        wrong['hourly_units']['rain']='inch'
        incomplete=forecast(now)
        incomplete['hourly']['showers'][1]=None
        for value in (forecast(now-timedelta(hours=5)),wrong,incomplete):
            with self.subTest(value=value),self.assertRaises(WeatherError):
                assess_forecast(RULE,value,now)


class WeatherRuleTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        temp=TemporaryDirectory(dir=root)
        self.addCleanup(temp.cleanup)
        self.fetches=[]
        self.clock=self.enterContext(patch('app.server.service.utc_now'))
        self.clock.return_value=BASE.isoformat()
        self.service=CompanionService(Store(Path(temp.name)/'weather.sqlite3'),EventClient,
                                      forecast_fetcher=self.fetch)
        self.addCleanup(self.service.close)
        self.service.connect('fixture-key','fixture-secret')
        self.at(30)

    def at(self, seconds):
        self.now=BASE+timedelta(seconds=seconds)
        self.clock.return_value=self.now.isoformat()
        for resource in self.service.client.resources.values():
            attrs=resource['data']['attributes']
            attrs['metadata'].update(connected=True,statusTimestamp=int(self.now.timestamp()*1000))
            attrs['mower'].update(mode='MAIN_AREA',state='IN_OPERATION',activity='MOWING')
            attrs['planner']=planner()

    def fetch(self,latitude,longitude):
        self.fetches.append((latitude,longitude))
        return forecast(self.now)

    def writes(self):
        return [call for call in self.service.client.calls if call[0]=='POST']

    def save(self,values=RULE,revision=0):
        return self.service.save_weather_rule('real-mower',revision,values)

    def test_enabled_rule_queues_one_timed_hold_for_the_reviewed_mower(self):
        self.save()
        self.service.refresh('other-mower')
        self.service.run_due_weather_check()
        self.assertEqual(self.fetches,[(39.78,-89.65)])
        self.assertEqual(self.writes(),[])
        self.at(60)
        self.service.run_due_schedule_event()
        self.assertEqual(self.writes(),[
            ('POST','/mowers/real-mower/actions',{'data':{'type':'Park','attributes':{'duration':74}}}),
        ])
        self.assertEqual(self.service.view()['snapshot']['mower']['id'],'other-mower')
        self.at(1000)
        self.service.run_due_weather_check()
        self.assertEqual(len(self.service.schedule_events.list('real-mower')['events']),1)
        self.assertEqual(len(self.writes()),1)

    def test_pause_and_rule_change_prevent_automatic_requests(self):
        saved=self.save()
        control=self.service.store.set_automation_paused(True,None,self.clock.return_value)
        self.service.run_due_weather_check()
        self.assertEqual(self.fetches,[])
        self.service.store.set_automation_paused(False,control['revision'],self.clock.return_value)
        self.service.run_due_weather_check()
        self.save({**RULE,'enabled':False},saved['revision'])
        self.at(60)
        self.service.run_due_schedule_event()
        events=self.service.schedule_event_list()['events']
        self.assertEqual(events[0]['state'],'skipped')
        self.assertIn('weather rule changed',events[0]['message'].lower())
        self.assertEqual(self.writes(),[])

    def test_disabling_during_status_preflight_prevents_submission(self):
        saved=self.save()
        self.service.run_due_weather_check()
        self.at(60)
        read=self.service.client.mower

        def disable_then_read(mid):
            self.save({**RULE,'enabled':False},saved['revision'])
            return read(mid)

        with patch.object(self.service.client,'mower',side_effect=disable_then_read):
            self.service.run_due_schedule_event()
        command=self.service.schedule_event_list()['events'][0]['command']
        self.assertEqual(command['status'],'not_sent')
        self.assertIn('weather rule changed',command['message'].lower())
        self.assertEqual(self.writes(),[])

    def test_cancelling_an_event_suppresses_that_forecast_hour(self):
        self.save()
        self.service.run_due_weather_check()
        queued=self.service.schedule_event_list()['events'][0]
        self.service.cancel_schedule_event(queued['id'],'real-mower')
        self.at(1000)
        self.service.run_due_weather_check()
        self.assertEqual(len(self.fetches),2)
        events=self.service.schedule_event_list()['events']
        self.assertEqual([(event['id'],event['state']) for event in events],[(queued['id'],'cancelled')])
        last=self.service.weather_rule('real-mower')['last_check']
        self.assertEqual(last['status'],'blocked')
        self.assertIn('forecast hour already has',last['message'])
        self.assertEqual(self.writes(),[])

    def test_unavailable_forecast_records_a_reason_without_queueing(self):
        self.save()
        with patch.object(self.service,'forecast_fetcher',side_effect=WeatherError('Forecast service unavailable.')):
            self.service.run_due_weather_check()
        last=self.service.weather_rule('real-mower')['last_check']
        self.assertEqual(last['status'],'unavailable')
        self.assertEqual(last['message'],'Forecast service unavailable.')
        self.assertEqual(self.service.schedule_event_list()['events'],[])
        self.assertEqual(self.writes(),[])

    def test_owner_scheduled_window_has_priority(self):
        self.service.create_schedule_event(FIRST,'real-mower',window(2,90))
        self.save()
        self.service.run_due_weather_check()
        document=self.service.weather_rule('real-mower')
        self.assertEqual(document['last_check']['status'],'blocked')
        self.assertIn('overlaps',document['last_check']['message'])
        self.assertEqual([event['id'] for event in self.service.schedule_event_list()['events']],[FIRST])

    def test_unknown_weather_submission_blocks_later_checks(self):
        self.save()
        self.service.run_due_weather_check()
        self.at(60)
        self.service.client.fail_write=True
        self.service.run_due_schedule_event()
        self.at(4800)
        self.service.client.fail_write=False
        self.service.run_due_weather_check()
        self.assertEqual(self.service.weather_rule('real-mower')['last_check']['status'],'blocked')
        self.assertEqual(len(self.service.schedule_event_list()['events']),1)
        self.assertEqual(len(self.writes()),1)

    def test_forecast_preview_is_scoped_and_saving_disabled_rule_does_not_fetch(self):
        self.service.vault.forget()
        body={**RULE,'enabled':False,'expected_mower_id':'real-mower','expected_revision':0}
        with TestClient(create_app(self.service)) as api:
            saved=api.post('/api/weather-rule',json=body)
            self.assertEqual(saved.status_code,200,saved.text)
            self.assertEqual(self.fetches,[])
            preview=api.post('/api/weather-rule/preview',json={**body,'expected_revision':saved.json()['revision']})
            self.assertEqual(preview.status_code,200,preview.text)
            self.assertEqual(preview.json()['triggers'],['rain','frost'])
            wrong=api.post('/api/weather-rule/preview',json={**body,'expected_mower_id':'other-mower'})
            self.assertEqual(wrong.status_code,400)
            precise=api.post('/api/weather-rule/preview',json={**body,'latitude':39.781})
            self.assertEqual(precise.status_code,400)
            self.assertEqual(self.fetches,[(39.78,-89.65)])
            self.assertEqual(self.writes(),[])
