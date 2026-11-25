"""Automatic native log receiver; enabled only by an explicit owned-image plan.

No added encryption, Bluetooth discovery, login, control or install operation.
One inbound private-LAN connection is processed at a time with bounded work.
"""
from datetime import datetime, timezone
from hashlib import sha256
import ipaddress
import json
import os
from pathlib import Path
import socket
import struct
import threading
import zlib

from .collector_link import DataLink, deliver, require
from .collector_store import CollectorProfile, CollectorStore
from .onboard_host import DATABASE, read_profile
from .onboard_receiver import receiver_address

PLAN, IMAGE = 'native-delivery.json', 'native-delivery-image.bin'


def image_matches_profile(image, profile):
    require(type(image) is bytes and len(image) == 0x200000, 'Complete owned image required.')
    require(profile.transport == 'native-file', 'Native-file receiver profile required.')
    record = struct.pack('<III16s32s', 0x31444D52, 1, profile.serial, profile.device, profile.secret)
    record += struct.pack('<I', zlib.crc32(record))
    require(image[0x1F0400:0x1F0440] == record, 'Image belongs to a different receiver profile.')
    for offset, command in ((0x24EB4, 4), (0x24EC0, 5)):
        require(image[offset-4:offset] == struct.pack('<HH', 4826, command), 'Native dispatch operation differs.')
        handler = int.from_bytes(image[offset:offset + 4], 'little')
        require(handler & 1 and 0x081F0800 <= handler < 0x081FE000, 'Native data adapter is not installed in this image.')


def commission(root, image, expected_sha256, peer, *, protect=None):
    """Save a local plan only. Never listen, install or contact any hardware."""
    root = Path(root)
    profile = read_profile(root, **({'protect': protect} if protect else {}))
    image_matches_profile(image, profile)
    require(sha256(image).hexdigest() == expected_sha256, 'Expected owner image digest differs.')
    receiver_address(peer)
    require(str(ipaddress.ip_address(peer)) == peer, 'Canonical mower IPv4 address required.')
    require(ipaddress.ip_address(peer).is_loopback == ipaddress.ip_address(profile.bind).is_loopback,
            'The peer and listener must both be LAN addresses or both loopback.')
    document = dict(version=1, device=profile.device.hex(), serial=profile.serial,
                    image_sha256=expected_sha256, peer=peer)
    # An interrupted setup cannot enable a half-written plan. A commissioned
    # profile/plan is never silently overwritten with another mower or image.
    require(not (root / PLAN).exists(), 'Native receiver is already commissioned.')
    with (root / IMAGE).open('xb') as stream:
        stream.write(image)
        stream.flush()
        os.fsync(stream.fileno())
    with (root / PLAN).open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(document, indent=2) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    return dict(transport='native-rpc', image_sha256=expected_sha256, configured=True)


def load_plan(root, *, protect=None):
    root = Path(root)
    require((root / PLAN).stat().st_size <= 2048 and (root / IMAGE).stat().st_size == 0x200000,
            'Native plan files exceed their bounds.')
    profile = read_profile(root, **({'protect': protect} if protect else {}))
    with (root / PLAN).open('rb') as stream:
        raw = stream.read(2049)
    require(0 < len(raw) <= 2048, 'Invalid native delivery plan size.')
    document = json.loads(raw)
    require(set(document) == {'version', 'device', 'serial', 'image_sha256', 'peer'} and
            type(document['version']) is int and document['version'] == 1 and
            type(document['serial']) is int and document['serial'] == profile.serial and
            document['device'] == profile.device.hex(), 'Native plan identity differs.')
    with (root / IMAGE).open('rb') as stream:
        image = stream.read(0x200001)
    require(len(image) == 0x200000 and sha256(image).hexdigest() == document['image_sha256'], 'Native plan image differs.')
    image_matches_profile(image, profile)
    receiver_address(document['peer'])
    require(str(ipaddress.ip_address(document['peer'])) == document['peer'], 'Invalid native peer.')
    require(ipaddress.ip_address(document['peer']).is_loopback == ipaddress.ip_address(profile.bind).is_loopback,
            'Invalid native peer scope.')
    return profile, image, document['peer']


class CollectorListener:
    def __init__(self, root, *, protect=None):
        self.root, self.protect = Path(root), protect
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.thread = None
        self.listener = None
        self.mower_id = None
        self.snapshot = dict(configured=False, state='unconfigured', message='Automatic onboard upload is not configured.',
                             session_files=0, session_samples=0, last_received_at=None, last_error=None)

    def update(self, **values):
        with self.lock:
            self.snapshot.update(values)

    def status(self, mower_id=None):
        with self.lock:
            if mower_id is not None and self.mower_id is not None and mower_id != self.mower_id:
                return dict(configured=False, state='unconfigured', message='No receiver is configured for this mower.')
            return dict(self.snapshot)

    def start(self):
        require(self.thread is None and not self.stop.is_set(), 'Collector listener lifecycle is one-use.')
        if not (self.root / PLAN).is_file():
            self.ready.set()
            return
        try:
            profile, image, peer = load_plan(self.root, protect=self.protect)
            self.mower_id = profile.mower_id
            store = CollectorStore(self.root / DATABASE)
            profiles = {profile.device: CollectorProfile(profile.mower_id, profile.serial, profile.secret)}
            self.listener = socket.socket()
            self.listener.bind((profile.bind, profile.port))
            self.listener.listen(2)
            self.listener.settimeout(0.5)
            self.update(configured=True, state='waiting', message='Waiting for the mower to upload saved logs.')
            self.thread = threading.Thread(target=self.serve, args=(profile, image, peer, store, profiles), daemon=True)
            self.thread.start()
        except Exception:
            if self.listener is not None:
                self.listener.close()
            self.update(state='blocked', message='The onboard receiver could not start. Check its saved setup.',
                        last_error='receiver_setup')
            self.ready.set()

    def serve(self, profile, image, peer, store, profiles):
        self.ready.set()
        try:
            while not self.stop.is_set():
                try:
                    connection, remote = self.listener.accept()
                except socket.timeout:
                    continue
                with connection:
                    if remote[0] != peer:
                        continue
                    self.update(state='receiving', message='Receiving onboard logs over Wi-Fi.')
                    try:
                        result = deliver(DataLink(connection, stop=self.stop), profile.serial, image, store, profiles)
                        at = datetime.now(timezone.utc).isoformat()
                        current = self.status()
                        self.update(state='waiting', message='Waiting for the mower to upload saved logs.', last_error=None,
                                    session_files=current['session_files'] + result['files'],
                                    session_samples=current['session_samples'] + result['new_samples'],
                                    last_received_at=at if result['files'] else current['last_received_at'])
                    except Exception:
                        # The inbox commit can succeed before a dropped ACK.
                        # Its durable History is authoritative even if this
                        # connection did not finish. Never expose raw payloads.
                        self.update(state='waiting', last_error='transfer_incomplete',
                                    message='Transfer interrupted. Saved logs will be checked when the mower reconnects.')
        except OSError:
            if not self.stop.is_set():
                self.update(state='blocked', message='The onboard receiver stopped unexpectedly.', last_error='listener_closed')
        finally:
            self.listener.close()
            if self.stop.is_set():
                self.update(state='stopped', message='Onboard receiver stopped.')

    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=3)
            if self.thread.is_alive():
                self.update(state='blocked', message='The onboard receiver is still closing.', last_error='close_pending')
