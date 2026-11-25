"""Bounded version-only LAN observer; starts only through explicit start()."""
import asyncio
import json
from pathlib import Path
import struct
import threading

from wifi_link_probe import VersionServer, EXPECTED_VERSION
from wifi_transport_capture import private_ipv4


PRIVATE = Path(__file__).resolve().parent/'private'
SERVER_SECONDS, RESULT_SECONDS, CLOSE_SECONDS = 30, 35, 3


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class VersionObserver:
    def __init__(self, run, network):
        require(type(network) is dict and set(network) == {'bind', 'client_ip', 'port'}, 'Fixed observer network required')
        self.network = dict(network)
        private_ipv4(network['bind'])
        private_ipv4(network['client_ip'])
        require(type(network['port']) is int and 1024 <= network['port'] <= 65535, 'Fixed high TCP port required')
        self.target = network['bind'].encode().ljust(100, b'\0')+struct.pack('<H', network['port'])
        self.run = Path(run).resolve(strict=True)
        require(self.run.is_dir() and self.run.is_relative_to(PRIVATE.resolve()), 'Existing private observer directory required')
        self.server = VersionServer(self.run, network['bind'], network['port'], network['client_ip'], SERVER_SECONDS)
        self.thread = None
        self.started = self.closed = False

    async def start(self):
        require(not self.started and not self.closed, 'Observer startup cannot be replayed')
        for name in ('version-result.json', 'version-rx.bin', 'version-tx.bin', 'tcp-events.json'):
            require(not (self.run/name).exists(), 'Existing observer evidence must be preserved')
        self.started = True
        self.thread = threading.Thread(target=self.server.serve, daemon=True, name='robomower-version-observer')
        self.thread.start()
        ready = await asyncio.to_thread(self.server.ready.wait, 5)
        require(ready and self.server.error is None and self.thread.is_alive(), 'Version listener did not become ready')
        require(self.server.port == self.network['port'], 'Listener port differs from the prepared endpoint')

    async def result(self):
        require(self.started and not self.closed and self.thread is not None, 'Observer is not running')
        await asyncio.to_thread(self.thread.join, RESULT_SECONDS)
        require(not self.thread.is_alive(), 'Version observer exceeded its result deadline')
        require(self.server.error is None, 'Version exchange failed: '+str(self.server.error))
        path = self.run/'version-result.json'
        require(path.stat().st_size <= 16384, 'Unexpected observer result size')
        result = json.loads(path.read_text())
        peers = [row for row in self.server.events if row.get('event') == 'tcp_connected']
        require(len(peers) == 1 and peers[0].get('peer') == self.network['client_ip'], 'Expected single mower peer was not observed')
        require(result.get('status') == 'WIFI_VERSION_READ_VERIFIED' and result.get('version') == EXPECTED_VERSION,
                'Exact native Main version was not observed')
        result['peer_ip'] = self.network['client_ip']
        result['scope'] = 'Raw TIF handshake and one public version getter; no TCP authentication, files or installer.'
        return result

    async def close(self):
        if self.closed:
            return
        self.server.stop.set()
        if self.thread is not None:
            await asyncio.to_thread(self.thread.join, CLOSE_SECONDS)
            require(not self.thread.is_alive(), 'Owned version observer has not stopped')
        self.closed = True
