"""Bounded public version/serial callback; learn the peer inside a fixed LAN.

No TCP authentication, files, installer, firmware, configuration or motion.
Uses the existing native handshake and serial reader, with tighter budgets.
"""
import ipaddress
import json
from pathlib import Path
import socket
import struct
import time

from wifi_saved_collector_log import SavedWire
from wifi_transport_capture import RawServer, private_ipv4, save
from wifi_link_probe import EXPECTED_VERSION
from stock_wifi_service_connection import SERIAL
from stock_wifi_version_observer import VersionObserver, PRIVATE, require

SERVER_SECONDS = 30


def network(bind, client_network, port):
    private_ipv4(bind)
    subnet = ipaddress.IPv4Network(client_network,strict=True)
    require(str(subnet) == client_network and 8 <= subnet.prefixlen <= 30, 'Canonical private client subnet required')
    private_ipv4(str(subnet.network_address)); private_ipv4(str(subnet.broadcast_address))
    require(ipaddress.IPv4Address(bind) in subnet and bind not in (str(subnet.network_address),str(subnet.broadcast_address)),
            'Listener must be a host in its fixed client subnet')
    require(type(port) is int and 1024 <= port <= 65535, 'Fixed high TCP port required')
    return {'bind':bind,'client_network':client_network,'port':port}


class IdentityWire(SavedWire):
    def __init__(self,conn,server,deadline,received,sent):
        super().__init__(conn,server,deadline)
        self.received,self.sent,self.sent_frames = received,sent,0

    def rpc(self,*args,**kwargs):
        raise RuntimeError('No file or arbitrary RPC is permitted by the identity observer')

    def identity(self,major,minor,data=b''):
        require((major,minor) == (4698,10) and not data and self.requests == 0,
                'Only one public serial read is permitted')
        return super().identity(major,minor,data)

    def send(self,packet):
        require(self.tx+len(packet) <= 512 and self.sent_frames < 5, 'Identity transmit budget exceeded')
        super().send(packet)
        self.sent.write(packet); self.sent_frames += 1

    def receive(self,deadline):
        while not self.packets:
            require(not self.server.stop.is_set(), 'Identity observer stopped')
            if time.monotonic() >= min(self.deadline,deadline): raise TimeoutError('Identity response deadline reached')
            try: chunk = self.conn.recv(4096)
            except socket.timeout: continue
            if not chunk: raise EOFError('Mower closed the identity connection')
            self.rx += len(chunk)
            require(self.rx <= 65536, 'Identity receive byte budget exceeded')
            self.packets.extend(self.stream.feed(chunk))
        self.frames += 1
        require(self.frames <= 20, 'Identity receive frame budget exceeded')
        packet = self.packets.popleft(); self.received.write(packet)
        return packet


class IdentityServer(RawServer):
    def __init__(self,run,config):
        super().__init__(run,config['bind'],config['port'],seconds=SERVER_SECONDS)
        self.subnet = ipaddress.IPv4Network(config['client_network'])

    def serve(self):
        result = {'status':'STARTING','scope':'Public native version and serial only; no TCP login, files or firmware.'}
        try:
            with socket.socket() as listener:
                listener.bind((self.bind,self.port)); self.port = listener.getsockname()[1]
                listener.listen(1); listener.settimeout(.5)
                self.record(event='listening',address=self.bind,port=self.port); self.ready.set()
                deadline,conn = time.monotonic()+self.seconds,None
                while time.monotonic() < deadline and not self.stop.is_set():
                    try: incoming,peer = listener.accept()
                    except socket.timeout: continue
                    if ipaddress.IPv4Address(peer[0]) not in self.subnet:
                        incoming.close(); self.record(event='rejected_peer',peer=peer[0]); continue
                    conn = incoming
                    self.record(event='tcp_connected',peer=peer[0],attempt=1)
                    break
                if conn is None: raise TimeoutError('No mower identity connection')
                with conn, (self.run/'version-rx.bin').open('xb') as received, (self.run/'version-tx.bin').open('xb') as sent:
                    conn.settimeout(.5)
                    wire = IdentityWire(conn,self,min(deadline,time.monotonic()+20),received,sent)
                    wire.handshake()
                    require(wire.identity(4698,10) == (0,struct.pack('<I',SERIAL)), 'LAN mower serial differs')
                    result.update(status='WIFI_VERSION_READ_VERIFIED',version=EXPECTED_VERSION,serial_number=SERIAL,
                                  peer_ip=peer[0],received_frames=wire.frames,sent_frames=wire.sent_frames,
                                  received_bytes=wire.rx,sent_bytes=wire.tx)
                    self.record(event='identity_verified',serial_number=SERIAL,peer=peer[0])
        except Exception as error:
            self.error = str(error)
            result.update(status='IDENTITY_READ_NOT_VERIFIED',error=self.error)
            self.record(event='probe_error',error=self.error)
        finally:
            save(self.run/'version-result.json',result); self.ready.set(); self.record(event='server_stopped')


class IdentityObserver(VersionObserver):
    def __init__(self,run,config):
        require(type(config) is dict and set(config) == {'bind','client_network','port'}, 'Fixed identity network required')
        self.network = network(**config)
        self.target = config['bind'].encode().ljust(100,b'\0')+struct.pack('<H',config['port'])
        self.run = Path(run).resolve(strict=True)
        require(self.run.is_dir() and self.run.is_relative_to(PRIVATE.resolve()), 'Existing private observer directory required')
        self.server = IdentityServer(self.run,self.network)
        self.thread = None; self.started = self.closed = False

    async def result(self):
        import asyncio
        require(self.started and not self.closed and self.thread is not None, 'Observer is not running')
        await asyncio.to_thread(self.thread.join,35)
        require(not self.thread.is_alive() and self.server.error is None, 'Native identity exchange failed: '+str(self.server.error))
        path = self.run/'version-result.json'
        require(path.stat().st_size <= 16384, 'Identity result exceeds limit')
        result = json.loads(path.read_text())
        peers = [row for row in self.server.events if row.get('event') == 'tcp_connected']
        require(len(peers) == 1 and peers[0]['peer'] == result.get('peer_ip')
                and ipaddress.IPv4Address(peers[0]['peer']) in self.server.subnet, 'Unverified LAN peer')
        require(result.get('status') == 'WIFI_VERSION_READ_VERIFIED' and result.get('version') == EXPECTED_VERSION
                and type(result.get('serial_number')) is int and result['serial_number'] == SERIAL, 'Expected native identity not verified')
        return result
