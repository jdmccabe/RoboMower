"""Opt-in HTTPS listener with one-time pairing and revocable phone sessions."""
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from hashlib import sha256
from hmac import compare_digest
from ipaddress import IPv4Address, ip_address, ip_network
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import ssl
from tempfile import TemporaryDirectory
import threading
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
import uvicorn

from .credentials import CredentialError, dpapi


COOKIE='__Host-robomower-device'
PAIR_SECONDS=300
PAIR_ATTEMPTS=5
SESSION_SECONDS=30*86400
_PHONE_TRANSPORT=object()
PRIVATE_NETWORKS=tuple(ip_network(value) for value in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
PUBLIC_FILES={'/icon.svg','/icon-192.png','/icon-512.png','/manifest.webmanifest','/offline.html','/sw.js'}
PHONE_READS={
    '/api/health','/api/workspace','/api/features','/api/schedule-events','/api/automation-control','/api/weather-rule',
    '/api/growth-profile','/api/history','/api/telemetry-history','/api/recovery-reports','/api/preferences',
    '/api/recovery-rule-drafts','/api/activity','/api/activity/export','/api/jobs','/api/recovery-reference','/api/start-requirements','/api/stop-history',
    '/api/site-map','/api/site-map/revisions','/api/ground-notes','/api/native-telemetry','/api/terrain',
    '/api/motion-replay-windows','/api/satellite-search-map','/api/fault-episode-map','/api/coverage',
    '/api/native-telemetry/collector','/api/fault-reports','/api/map-locations','/api/epos-status','/api/firmware-inventory','/api/native-health','/api/native-settings','/api/fault-catalogue','/api/maintenance',
    '/api/native-telemetry/export','/api/native-telemetry/onboard/export','/api/messages/archive/export','/api/export',
    '/api/native-security',
    '/api/native-connectivity',
    '/api/firmware-preflight',
    '/api/firmware-jobs',
}
PHONE_WRITES={
    '/api/refresh','/api/commands','/api/schedule-events','/api/automation-control','/api/weather-rule',
    '/api/weather-rule/preview','/api/growth-profile','/api/growth-preview','/api/record-once','/api/recording',
    '/api/preferences','/api/recovery-rule-drafts','/api/recovery-rule-drafts/remove','/api/activity/read',
    '/api/site-map/download','/api/site-map/compare','/api/coverage/comparison','/api/ground-notes','/api/maintenance',
}
DETAIL_PATH=r'/api/details/(?:messages|profiles|zones|calendar|work-area)'
POST_PATTERNS=(DETAIL_PATH+r'/download',r'/api/commands/[0-9a-f-]{36}/verify',
               r'/api/schedule-events/[0-9a-f-]{36}/cancel',r'/api/(?:ground-notes|maintenance)/[0-9a-f-]{36}/remove')


def is_phone_request(scope):
    return scope.get('state',{}).get('phone_transport') is _PHONE_TRANSPORT


class CompanionHosts(TrustedHostMiddleware):
    async def __call__(self,scope,receive,send):
        if is_phone_request(scope):
            await self.app(scope,receive,send)
        else:
            await super().__call__(scope,receive,send)


def _time(seconds):
    return datetime.fromtimestamp(seconds,timezone.utc).isoformat()


def _device(row):
    return {'id':row[0],'name':row[1],'paired_at':_time(row[2]),'expires_at':_time(row[3])}


class PhoneSessions:
    def __init__(self,path,clock=time.time):
        self.path=path
        self.clock=clock
        self.lock=threading.Lock()
        self.invite=None

    def initialize(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self._database(create=True):
            pass

    @contextmanager
    def _database(self,create=False):
        db=sqlite3.connect(self.path,timeout=5)
        try:
            with db:
                if create:
                    db.execute('CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY,name TEXT NOT NULL,'
                               'token_hash TEXT NOT NULL UNIQUE,paired_at INTEGER NOT NULL,expires_at INTEGER NOT NULL)')
                yield db
        finally:
            db.close()

    def issue(self,name):
        if not isinstance(name,str) or not 1<=len(name.strip())<=60 or any(ord(char)<32 for char in name):
            raise ValueError('Enter a device name from 1 to 60 characters.')
        code=f'{secrets.randbelow(100000000):08d}'
        deadline=int(self.clock())+PAIR_SECONDS
        with self.lock:
            self.invite={'code':code,'name':name.strip(),'expires':deadline,'tries':PAIR_ATTEMPTS}
        return {'code':code[:4]+' '+code[4:],'expires_at':_time(deadline)}

    def clear_invite(self):
        with self.lock:
            self.invite=None

    def redeem(self,code):
        with self.lock:
            invite=self.invite
            now=int(self.clock())
            if not invite or now>=invite['expires']:
                self.invite=None
                return None
            supplied=code.replace(' ','').replace('-','')
            if not re.fullmatch(r'[0-9]{8}',supplied) or not compare_digest(supplied,invite['code']):
                invite['tries']-=1
                if not invite['tries']:
                    self.invite=None
                return None
            token=secrets.token_urlsafe(32)
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with self._database(create=True) as db:
                db.execute('DELETE FROM devices WHERE expires_at<=?',(now,))
                db.execute('INSERT INTO devices VALUES(?,?,?,?,?)',
                           (uuid4().hex,invite['name'],sha256(token.encode('ascii')).hexdigest(),now,now+SESSION_SECONDS))
            self.invite=None
            return token

    def authorize(self,token):
        if not token or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token) or not self.path.exists():
            return None
        with self._database() as db:
            row=db.execute('SELECT id,name,paired_at,expires_at FROM devices WHERE token_hash=? AND expires_at>?',
                           (sha256(token.encode('ascii')).hexdigest(),int(self.clock()))).fetchone()
        return _device(row) if row else None

    def list(self):
        if not self.path.exists():
            return []
        with self._database() as db:
            rows=db.execute('SELECT id,name,paired_at,expires_at FROM devices WHERE expires_at>? ORDER BY paired_at DESC',
                            (int(self.clock()),)).fetchall()
        return [_device(row) for row in rows]

    def revoke(self,device_id):
        if not isinstance(device_id,str) or not re.fullmatch(r'[0-9a-f]{32}',device_id):
            raise ValueError('Choose a paired device.')
        if self.path.exists():
            with self._database() as db:
                db.execute('DELETE FROM devices WHERE id=?',(device_id,))


def _allowed(method,path):
    if method in ('GET','HEAD'):
        return (path in PHONE_READS or path in ('/','/index.html') or
                bool(re.fullmatch(DETAIL_PATH,path)) or bool(re.fullmatch(r'/assets/[A-Za-z0-9_.-]+',path)))
    return method=='POST' and (path in PHONE_WRITES or any(re.fullmatch(pattern,path) for pattern in POST_PATTERNS))


def _pair_page(error=False):
    notice='<p role="alert">This code is invalid or expired. Request a new code on the PC.</p>' if error else ''
    return HTMLResponse('''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Pair this phone · RoboMower</title>
<link rel="icon" href="/icon.svg"><style>
body{margin:0;padding:24px;min-height:80vh;display:grid;place-items:center;background:#f3f6ed;color:#273f32;font:16px/1.5 system-ui,sans-serif}
main{width:min(100%,25rem);box-sizing:border-box;padding:28px;background:white;border:1px solid #dce7d6;border-radius:14px}
h1{font-size:1.6rem;margin:10px 0}p{margin:0 0 20px}label{display:block;font-weight:600}input,button{box-sizing:border-box;width:100%;min-height:46px;border-radius:7px;font:inherit}
input{padding:8px 12px;margin:6px 0 14px;border:1px solid #aebfa9;letter-spacing:.12em}button{background:#315740;color:white;border:0;font-weight:600}
[role=alert]{color:#8d3029}</style></head><body><main><img src="/icon.svg" width="40" height="40" alt="RoboMower">
<h1>Pair this phone</h1><p>On the PC, open RoboMower settings and create a pairing code under Phone access.</p>'''+notice+'''
<form method="post" action="/pair"><label>Pairing code<input name="code" required autocomplete="one-time-code" inputmode="numeric" maxlength="12"></label>
<button>Pair phone</button></form></main></body></html>''',status_code=400 if error else 200)


class PhoneGateway:
    def __init__(self,core,sessions,origin,available=lambda:True):
        self.core=core
        self.sessions=sessions
        self.origin=origin
        self.host=urlsplit(origin).netloc
        self.available=available

    async def __call__(self,scope,receive,send):
        if scope['type']=='lifespan':
            await receive()
            await send({'type':'lifespan.startup.complete'})
            await receive()
            await send({'type':'lifespan.shutdown.complete'})
            return
        if scope['type']!='http':
            return
        request=Request(scope,receive)
        method,path=request.method,scope['path']
        response=await self._response(request,method,path)
        if response is not None:
            response.headers['Cache-Control']='no-store'
            response.headers['X-Content-Type-Options']='nosniff'
            response.headers['Referrer-Policy']='same-origin'
            response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
            await response(scope,receive,send)
            return
        state={**scope.get('state',{}),'phone_transport':_PHONE_TRANSPORT,'phone_device':request.state.phone_device}
        await self.core({**scope,'state':state},receive,send)

    async def _response(self,request,method,path):
        if request.scope['scheme']!='https' or request.headers.getlist('host')!=[self.host]:
            return JSONResponse({'detail':'Use the exact HTTPS phone address shown on the PC.'},status_code=400)
        if not self.available():
            return JSONResponse({'detail':'Phone access is stopping.'},status_code=503)
        if method not in ('GET','HEAD') and (request.headers.getlist('origin')!=[self.origin] or
            request.headers.get('sec-fetch-site')=='cross-site'):
            return JSONResponse({'detail':'Open the app from its HTTPS address before sending a change.'},status_code=403)
        if path=='/pair' and method=='GET':
            return _pair_page()
        if path=='/pair' and method=='POST':
            if request.headers.get('content-type','').split(';',1)[0]!='application/x-www-form-urlencoded':
                return _pair_page(error=True)
            body=bytearray()
            async for chunk in request.stream():
                if len(body)+len(chunk)>1024:
                    return _pair_page(error=True)
                body.extend(chunk)
            try:
                fields=parse_qs(body.decode('utf-8'),max_num_fields=4)
            except (UnicodeError,ValueError):
                return _pair_page(error=True)
            token=await run_in_threadpool(self.sessions.redeem,fields.get('code',[''])[0])
            if not token:
                return _pair_page(error=True)
            result=RedirectResponse('/',status_code=303)
            result.set_cookie(COOKIE,token,max_age=SESSION_SECONDS,secure=True,httponly=True,samesite='strict',path='/')
            return result
        request.state.phone_device=None
        if method in ('GET','HEAD') and path in PUBLIC_FILES:
            return None
        device=await run_in_threadpool(self.sessions.authorize,request.cookies.get(COOKIE))
        if not device:
            if method in ('GET','HEAD') and path in ('/','/index.html'):
                return RedirectResponse('/pair',status_code=303)
            return JSONResponse({'detail':'Pair this phone on the PC.','code':'phone_session_required'},status_code=401)
        if method=='POST' and path=='/api/phone/sign-out':
            await run_in_threadpool(self.sessions.revoke,device['id'])
            result=JSONResponse({'status':'signed_out'})
            result.delete_cookie(COOKIE,secure=True,httponly=True,samesite='strict',path='/')
            return result
        if not _allowed(method,path):
            return JSONResponse({'detail':'Use the PC app for this setting.'},status_code=403)
        request.state.phone_device=device
        return None


class PhoneAccess:
    def __init__(self,root,protect=partial(dpapi,purpose='RoboMower phone TLS'),allow_loopback=False):
        self.root=root
        self.sessions=PhoneSessions(root/'devices.sqlite3')
        self.protect=protect
        self.allow_loopback=allow_loopback
        self.lock=threading.RLock()
        self.thread=None
        self.server=None
        self.origin=None
        self.bundle=None

    def _running(self):
        return bool(self.thread and self.thread.is_alive() and self.server.started and not self.server.should_exit)

    def status(self):
        with self.lock:
            running=self._running()
            return {'enabled':running,'url':self.origin if running else None,'devices':self.sessions.list(),
                    'certificate_sha256':self.bundle['ca_sha256'] if running else None,
                    'certificate_expires_at':self.bundle['expires_at'] if running else None}

    def start(self,bind,port,core):
        try:
            from .phone_tls import certificate_bundle
        except ImportError as error:
            raise ValueError('Install the phone certificate dependency from app/server/requirements.txt.') from error

        try:
            address=ip_address(bind)
        except ValueError as error:
            raise ValueError('Enter the PC’s private IPv4 address.') from error
        loopback=self.allow_loopback and address==IPv4Address('127.0.0.1')
        if not isinstance(address,IPv4Address) or not (loopback or any(address in net for net in PRIVATE_NETWORKS)):
            raise ValueError('Enter the PC’s private IPv4 address.')
        if type(port) is not int or not (1024<=port<=65535 or loopback and port==0):
            raise ValueError('Choose a port from 1024 to 65535.')
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError('Stop the current phone listener before changing its address.')
            listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
            try:
                listener.bind((str(address),port))
                listener.listen()
            except OSError as error:
                listener.close()
                raise ValueError('Could not listen on this address and port. Check the PC’s IPv4 address and choose an available port.') from error
            try:
                origin=f'https://{address}:{listener.getsockname()[1]}'
                bundle=certificate_bundle(self.root,address,self.protect)
                self.sessions.initialize()
                gateway=PhoneGateway(core,self.sessions,origin,available=lambda:not server.should_exit)
                with TemporaryDirectory(dir=self.root) as paths:
                    certificate=Path(paths)/'certificate.pem'
                    key=Path(paths)/'key.pem'
                    certificate.write_text(bundle['chain'],encoding='ascii')
                    key.write_text(bundle['key'],encoding='ascii')
                    config=uvicorn.Config(gateway,interface='asgi3',http='h11',ws='none',lifespan='off',proxy_headers=False,
                        access_log=False,server_header=False,ssl_certfile=str(certificate),ssl_keyfile=str(key),
                        ssl_keyfile_password=bundle['password'],timeout_graceful_shutdown=5)
                    config.load()
                    config.ssl.minimum_version=ssl.TLSVersion.TLSv1_2
                server=uvicorn.Server(config)
                self.server=server
                self.origin=origin
                self.bundle=bundle
                self.thread=threading.Thread(target=self._serve,args=(server,listener),name='phone-https',daemon=True)
                self.thread.start()
            except (CredentialError,ssl.SSLError,OSError) as error:
                listener.close()
                raise ValueError('Could not prepare the private HTTPS certificate on this PC.') from error
            except BaseException:
                listener.close()
                raise
            deadline=time.monotonic()+5
            while self.thread.is_alive() and not self.server.started and time.monotonic()<deadline:
                time.sleep(0.025)
            if not self._running():
                self.stop()
                raise ValueError('The HTTPS phone listener could not start.')
            return self.status()

    @staticmethod
    def _serve(server,listener):
        try:
            server.run(sockets=[listener])
        finally:
            listener.close()

    def stop(self):
        with self.lock:
            self.sessions.clear_invite()
            worker=self.thread
            if worker and worker.is_alive():
                self.server.should_exit=True
        if worker:
            worker.join(timeout=7)
        return self.status()

    def pairing_code(self,name):
        with self.lock:
            if not self._running():
                raise ValueError('Start phone access before creating a pairing code.')
            return self.sessions.issue(name)

    def trust_certificate(self):
        with self.lock:
            if not self._running():
                raise ValueError('Start phone access to download its trust certificate.')
            return self.bundle['public_ca']
