"""Phone pairing, access boundaries and the actual HTTPS listener."""
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from .main import create_app
from .phone_access import COOKIE, PhoneAccess, PhoneGateway, PhoneSessions, is_phone_request
from .service import CompanionService
from .store import Store
from .test_commands import CommandClient


ORIGIN='https://192.168.1.42:8443'


def fixture_core(calls):
    app=FastAPI()

    @app.get('/api/workspace')
    def workspace(request:Request):
        calls.append('workspace')
        return {'battery_percent':80,'phone':is_phone_request(request.scope)}

    @app.post('/api/commands')
    def command(values:dict):
        calls.append(values)
        return {'status':'accepted'}

    @app.post('/api/connect')
    def connect():
        raise AssertionError('The phone listener reached a PC-only route')

    @app.get('/api/epos-status')
    def epos_status():
        return {'status':'needs_read'}

    @app.post('/api/epos-status/read')
    def read_epos_status():
        raise AssertionError('The phone listener reached the nearby reader')

    @app.get('/api/start-requirements')
    def start_requirements():
        return {'status':'needs_read'}

    @app.post('/api/start-requirements/read')
    def read_start_requirements():
        raise AssertionError('The phone listener reached the nearby start-state reader')

    @app.get('/api/firmware-inventory')
    def firmware_inventory():
        return {'status':'needs_read'}

    @app.post('/api/firmware-inventory/read')
    def read_firmware_inventory():
        raise AssertionError('The phone listener reached the nearby inventory reader')

    @app.get('/api/native-health')
    def native_health():
        return {'status':'needs_read'}

    @app.post('/api/native-health/read')
    def read_native_health():
        raise AssertionError('The phone listener reached the nearby health reader')

    @app.get('/api/native-settings')
    def native_settings():
        return {'status':'needs_read'}

    @app.post('/api/native-settings/read')
    def read_native_settings():
        raise AssertionError('The phone listener reached the nearby settings reader')

    @app.get('/api/native-security')
    def native_security():
        return {'status':'needs_read'}

    @app.post('/api/native-security/read')
    def read_native_security():
        raise AssertionError('The phone listener reached the nearby security reader')

    @app.get('/api/firmware-preflight')
    def firmware_preflight():
        return {'status':'needs_read'}

    @app.get('/api/firmware-jobs')
    def firmware_jobs():
        return {'status':'ready','jobs':[]}

    @app.get('/api/native-connectivity')
    def native_connectivity():return {'status':'needs_read'}

    @app.post('/api/native-connectivity/read')
    def read_native_connectivity():raise AssertionError('Phone invoked the nearby connectivity reader')

    @app.post('/api/firmware-preflight/read')
    def read_firmware_preflight():
        raise AssertionError('The phone listener reached firmware preflight')

    @app.post('/api/native-settings/spot-sensitivity')
    def change_native_sensitivity():
        raise AssertionError('The phone listener reached the native setting writer')

    @app.post('/api/native-settings/spot-sensitivity/{command_id}/verify')
    def check_native_sensitivity(command_id:str):
        raise AssertionError('The phone listener reached the native setting check')

    @app.post('/api/native-settings/operator-setting')
    def change_operator_setting():
        raise AssertionError('The phone listener reached the owner setting writer')

    @app.post('/api/native-settings/operator-setting/{command_id}/verify')
    def check_operator_setting(command_id:str):
        raise AssertionError('The phone listener reached the owner setting check')

    @app.post('/api/native-settings/operator-pin/forget')
    def forget_operator_pin():
        raise AssertionError('The phone listener reached the saved owner PIN')

    @app.get('/')
    def index():
        return {'app':'fixture'}

    return app


class PhoneAccessTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'private/test-workspaces'
        root.mkdir(parents=True,exist_ok=True)
        tmp=TemporaryDirectory(dir=root)
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.now=1800000000
        self.sessions=PhoneSessions(self.root/'devices.sqlite3',clock=lambda:self.now)
        self.calls=[]
        self.core=fixture_core(self.calls)

    def test_one_time_code_expires_and_limits_guesses(self):
        old=self.sessions.issue('Android')['code']
        self.now+=301
        self.assertIsNone(self.sessions.redeem(old))
        code=self.sessions.issue('Android')['code']
        wrong='00000000' if code.replace(' ','')!='00000000' else '11111111'
        for _ in range(5):
            self.assertIsNone(self.sessions.redeem(wrong))
        self.assertIsNone(self.sessions.redeem(code))
        code=self.sessions.issue('Android')['code']
        token=self.sessions.redeem(code)
        self.assertTrue(token)
        self.assertIsNone(self.sessions.redeem(code))
        self.assertEqual(self.sessions.authorize(token)['name'],'Android')

    def test_device_tokens_are_hashed_expire_and_revoke_across_reopen(self):
        first=self.sessions.redeem(self.sessions.issue('First phone')['code'])
        second=self.sessions.redeem(self.sessions.issue('Second phone')['code'])
        self.assertNotIn(first.encode(),(self.root/'devices.sqlite3').read_bytes())
        reopened=PhoneSessions(self.root/'devices.sqlite3',clock=lambda:self.now)
        device=reopened.authorize(first)
        self.assertNotIn('token_hash',device)
        reopened.revoke(device['id'])
        self.assertIsNone(self.sessions.authorize(first))
        self.assertIsNotNone(self.sessions.authorize(second))
        self.now+=31*86400
        self.assertIsNone(reopened.authorize(second))

    def test_gateway_requires_tls_host_session_and_same_origin_for_commands(self):
        gateway=PhoneGateway(self.core,self.sessions,ORIGIN)
        with TestClient(gateway,base_url=ORIGIN,follow_redirects=False) as browser:
            self.assertEqual(browser.get('/').headers['location'],'/pair')
            denied=browser.get('/api/workspace')
            self.assertEqual((denied.status_code,denied.json()['code']),(401,'phone_session_required'))
            self.assertEqual(self.calls,[])
            code=self.sessions.issue('Android')['code']
            self.assertEqual(browser.post('/pair',data={'code':code}).status_code,403)
            response=browser.post('/pair',data={'code':code},headers={'Origin':ORIGIN})
            self.assertEqual(response.status_code,303)
            cookie=response.headers['set-cookie']
            self.assertTrue(cookie.startswith(COOKIE+'='))
            for flag in ('Secure','HttpOnly','SameSite=strict','Path=/'):
                self.assertIn(flag,cookie)
            self.assertEqual(browser.get('/api/workspace').json(),{'battery_percent':80,'phone':True})
            self.assertEqual(browser.get('/api/workspace',headers={'Host':'127.0.0.1'}).status_code,400)
            self.assertEqual(browser.get('http://192.168.1.42:8443/api/workspace',headers={'X-Forwarded-Proto':'https'}).status_code,400)
            self.assertEqual(browser.post('/api/commands',json={}).status_code,403)
            self.assertEqual(browser.post('/api/commands',json={},headers={'Origin':'https://other.invalid'}).status_code,403)
            headers={'Origin':ORIGIN}
            self.assertEqual(browser.post('/api/connect',json={},headers=headers).status_code,403)
            self.assertEqual(browser.get('/api/phone').status_code,403)
            self.assertEqual(browser.get('/api/epos-status').json(),{'status':'needs_read'})
            self.assertEqual(browser.post('/api/epos-status/read',json={},headers=headers).status_code,403)
            self.assertEqual(browser.get('/api/start-requirements').json(),{'status':'needs_read'})
            self.assertEqual(browser.post('/api/start-requirements/read',json={},headers=headers).status_code,403)
            self.assertEqual(browser.get('/api/firmware-inventory').json(),{'status':'needs_read'})
            self.assertEqual(browser.post('/api/firmware-inventory/read',json={},headers=headers).status_code,403)
            self.assertEqual(browser.get('/api/native-health').json(),{'status':'needs_read'})
            self.assertEqual(browser.post('/api/native-health/read',json={},headers=headers).status_code,403)
            self.assertEqual(browser.get('/api/native-security').json(),{'status':'needs_read'})
            self.assertEqual(browser.post('/api/native-security/read',json={},headers=headers).status_code,403)
            self.assertEqual(browser.get('/api/firmware-preflight').json(),{'status':'needs_read'})
            self.assertEqual(browser.post('/api/firmware-preflight/read',json={},headers=headers).status_code,403)
            self.assertEqual(browser.get('/api/firmware-jobs').json(),{'status':'ready','jobs':[]})
            self.assertEqual(browser.get('/api/native-connectivity').json(),{'status':'needs_read'})
            self.assertEqual(browser.post('/api/native-connectivity/read',json={},headers=headers).status_code,403)
            self.assertEqual(browser.post('/api/firmware-jobs',json={},headers=headers).status_code,403)
            for route in ('review-wifi','start-wifi'):
                self.assertEqual(browser.post('/api/firmware-jobs/'+route,json={},headers=headers).status_code,403)
            for route in ('review','start','cancel-unstarted','inspect','close-before-activation'):
                self.assertEqual(browser.post('/api/firmware-jobs/'+route,json={},headers=headers).status_code,403)
            self.assertEqual(browser.get('/api/native-settings').json(),{'status':'needs_read'})
            self.assertEqual(browser.post('/api/native-settings/read',json={},headers=headers).status_code,403)
            self.assertEqual(browser.post('/api/native-settings/spot-sensitivity',json={},headers=headers).status_code,403)
            self.assertEqual(browser.post('/api/native-settings/spot-sensitivity/fixture/verify',json={},headers=headers).status_code,403)
            self.assertEqual(browser.post('/api/native-settings/operator-setting',json={},headers=headers).status_code,403)
            self.assertEqual(browser.post('/api/native-settings/operator-setting/fixture/verify',json={},headers=headers).status_code,403)
            self.assertEqual(browser.post('/api/native-settings/operator-pin/forget',json={},headers=headers).status_code,403)
            self.assertEqual(browser.post('/api/commands',json={'kind':'Pause'},headers=headers).json(),{'status':'accepted'})
            self.assertEqual(self.calls,['workspace',{'kind':'Pause'}])
            self.assertEqual(browser.post('/api/phone/sign-out',json={},headers=headers).status_code,200)
            self.assertEqual(browser.get('/api/workspace').status_code,401)

    def test_remote_peer_cannot_use_pc_admin_routes_with_loopback_host(self):
        service=CompanionService(Store(self.root/'observations.sqlite3'),CommandClient)
        self.addCleanup(service.close)
        core=create_app(service)
        with TestClient(core,base_url='http://127.0.0.1',client=('192.168.1.44',11200)) as browser:
            self.assertEqual(browser.get('/api/phone').status_code,403)
        self.assertFalse((self.root/'phone').exists())

    def test_actual_listener_uses_its_own_certificate_and_stops(self):
        access=PhoneAccess(self.root/'phone',protect=lambda data,**_:data,allow_loopback=True)
        self.addCleanup(access.stop)
        self.assertFalse(access.status()['enabled'])
        status=access.start('127.0.0.1',0,self.core)
        self.assertTrue(status['enabled'])
        origin=status['url'].rstrip('/')
        with self.assertRaises(URLError):
            urlopen(origin+'/pair',context=ssl.create_default_context(),timeout=3)
        ca=self.root/'phone-ca.cer'
        ca.write_bytes(access.trust_certificate())
        context=ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(ca.read_bytes()))
        with urlopen(origin+'/pair',context=context,timeout=3) as response:
            self.assertEqual(response.status,200)
            self.assertIn(b'Pair this phone',response.read())
        with self.assertRaises(HTTPError) as denied:
            urlopen(UrlRequest(origin+'/api/workspace'),context=context,timeout=3)
        self.assertEqual(denied.exception.code,401)
        self.assertFalse(access.stop()['enabled'])
        with self.assertRaises(URLError):
            urlopen(origin+'/pair',context=context,timeout=3)
