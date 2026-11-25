"""Serve the packaged app with a simulated account and loopback HTTPS only."""
import argparse
from base64 import b64encode
from hashlib import sha256
from ipaddress import IPv4Address
import json
from pathlib import Path
import socket
import sys
import threading
import time
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import serialization
import uvicorn

APP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP.parent))

from app.server.store import Store  # noqa: E402


def local_only(method):
    def connect(sock,address):
        if sock.family in (socket.AF_INET,socket.AF_INET6) and address[0] not in ('127.0.0.1','::1'):
            raise RuntimeError('The browser fixture only allows loopback connections.')
        return method(sock,address)
    return connect


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('dist',type=Path)
    args=parser.parse_args()
    root=args.root.resolve(strict=True)
    dist=args.dist.resolve(strict=True)
    test_root=(APP/'private/test-workspaces').resolve(strict=True)
    if any(path==test_root or not path.is_relative_to(test_root) for path in (root,dist)):
        raise ValueError('Keep the browser fixture and its build in the test workspace.')
    socket.socket.connect=local_only(socket.socket.connect)
    socket.socket.connect_ex=local_only(socket.socket.connect_ex)
    owner=(APP/'private/observations.sqlite3').resolve()
    init=Store.__init__

    def fixture_init(self,path):
        init(self,root/'startup-fixture.sqlite3' if Path(path).resolve()==owner else path)

    with patch.object(Store,'__init__',fixture_init):
        from app.server.main import create_app
        from app.server.phone_access import PhoneAccess
        from app.server.phone_tls import certificate_bundle
        from app.server.service import CompanionService
        from app.server.test_commands import CommandClient
        from app.server.test_site_map import SVG

    class BrowserClient(CommandClient):
        def __init__(self,*values):
            super().__init__(*values)
            self.resource['data']['attributes']['metadata']['connected']=True
            self.resource['data']['attributes']['battery']['batteryPercent']=86

        def request(self,method,path,payload=None):
            reply=super().request(method,path,payload)
            if method=='POST':
                records=[entry for entry in self.calls if isinstance(entry,tuple) and entry[0]=='POST']
                (root/'mower-writes.json').write_text(json.dumps(records),encoding='utf-8')
            return reply

    service=CompanionService(Store(root/'observations.sqlite3'),BrowserClient,map_fetcher=lambda *_:SVG)
    service.connect('fixture-key','fixture-secret')
    service.vault.forget()
    access=PhoneAccess(root/'phone',allow_loopback=True)
    address='127.0.0.1'
    bundle=certificate_bundle(access.root,IPv4Address(address),access.protect)
    leaf=x509.load_pem_x509_certificates(bundle['chain'].encode('ascii'))[0]
    spki=leaf.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    pin=b64encode(sha256(spki).digest()).decode('ascii')
    core=create_app(service,phone=access,dist=dist)
    config=uvicorn.Config(core,http='h11',ws='none',proxy_headers=False,access_log=False,timeout_graceful_shutdown=5)
    server=uvicorn.Server(config)
    with socket.socket() as listener,socket.socket() as reserved:
        listener.bind((address,0))
        listener.listen()
        pc_port=listener.getsockname()[1]
        reserved.bind((address,0))
        phone_port=reserved.getsockname()[1]
        reserved.close()
        thread=threading.Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True)
        thread.start()
        try:
            deadline=time.monotonic()+8
            while thread.is_alive() and not server.started and time.monotonic()<deadline:
                time.sleep(0.025)
            if not server.started:
                raise RuntimeError('The PC fixture did not start.')
            pending=root/'fixture.pending.json'
            pending.write_text(json.dumps({'pc_url':f'http://{address}:{pc_port}',
                'phone_url':f'https://{address}:{phone_port}','address':address,'port':phone_port,'pin':pin}),encoding='utf-8')
            pending.replace(root/'fixture.json')
            deadline=time.monotonic()+120
            while thread.is_alive() and not (root/'stop').exists() and time.monotonic()<deadline:
                time.sleep(0.1)
        finally:
            server.should_exit=True
            thread.join(timeout=15)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
