"""Explicit provisioning and launch for the PC's separate TLS data receiver."""
import argparse
from dataclasses import dataclass, field
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import secrets
import ssl
import uuid

from .credentials import CredentialError, dpapi
from .onboard_receiver import receiver_address, server
from .onboard_store import DeviceProfile, OnboardStore
from .collector_store import CollectorProfile, CollectorStore


STATE = Path(__file__).resolve().parents[1] / 'private' / 'onboard'
PROFILE_FILE = 'receiver.dpapi'
DATABASE = 'received.sqlite3'
protect_profile = partial(dpapi, purpose='RoboMower onboard upload')


@dataclass(frozen=True)
class ReceiverProfile:
    mower_id: str
    bind: str
    port: int
    certificate_sha256: str
    device: bytes
    secret: bytes = field(repr=False)
    transport: str = 'certificate'
    serial: int | None = None


def endpoint(mower_id, bind, port):
    if not isinstance(mower_id, str) or not 1 <= len(mower_id) <= 128 or mower_id.strip() != mower_id:
        raise ValueError('Enter the exact selected mower ID.')
    if not isinstance(bind, str) or str(receiver_address(bind)) != bind:
        raise ValueError('Use a canonical private IPv4 address or loopback.')
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Receiver port must be between 1024 and 65535.')


def tls_files(root):
    root = root.resolve(strict=True)
    cert = (root / 'receiver-cert.pem').resolve(strict=True)
    key = (root / 'receiver-key.pem').resolve(strict=True)
    if any(not path.is_relative_to(root) or not path.is_file() or path.stat().st_size > 32768 for path in (cert, key)):
        raise ValueError('Keep the receiver certificate and key in the private receiver directory.')
    pem = cert.read_text(encoding='ascii')
    if pem.count('-----BEGIN CERTIFICATE-----') != 1:
        raise ValueError('Use one pinned receiver certificate.')
    pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    return context, pin


def configure(root, mower_id, bind, port, protect=protect_profile):
    endpoint(mower_id, bind, port)
    _, pin = tls_files(root)
    document = dict(version=1, mower_id=mower_id, bind=bind, port=port, certificate_sha256=pin,
                    device=uuid.uuid4().hex, secret=secrets.token_hex(32))
    protected = protect(json.dumps(document).encode('utf-8'))
    # A second configuration attempt must not replace a commissioned identity.
    with (root / PROFILE_FILE).open('xb') as stream:
        stream.write(protected)
        stream.flush()
        os.fsync(stream.fileno())
    return {'device_id': document['device'], 'certificate_sha256': pin, 'url': f'https://{bind}:{port}/upload/v1'}


def configure_native(root, mower_id, serial, bind, port, protect=protect_profile):
    endpoint(mower_id, bind, port)
    if type(serial) is not int or not 0 < serial < 2**32:
        raise ValueError('Enter the account-verified mower serial number.')
    document = dict(version=2, mower_id=mower_id, serial=serial, bind=bind, port=port,
                    device=uuid.uuid4().hex, secret=secrets.token_hex(32))
    protected = protect(json.dumps(document).encode('utf-8'))
    root.mkdir(parents=True, exist_ok=True)
    with (root / PROFILE_FILE).open('xb') as stream:
        stream.write(protected)
        stream.flush()
        os.fsync(stream.fileno())
    return dict(device_id=document['device'], serial=serial, transport='native-file',
                url=f'http://{bind}:{port}/upload/native-v1')


def read_profile(root, protect=protect_profile):
    path = root / PROFILE_FILE
    try:
        with path.open('rb') as stream:
            protected = stream.read(32769)
        if not protected or len(protected) > 32768:
            raise ValueError('Invalid protected profile size.')
        document = json.loads(protect(protected, decrypt=True))
        version = document.get('version')
        common = {'version', 'mower_id', 'bind', 'port', 'device', 'secret'}
        if type(version) is not int or not (version == 1 and set(document) == common | {'certificate_sha256'}
                or version == 2 and set(document) == common | {'serial'}):
            raise ValueError('Unknown receiver profile format.')
        endpoint(document['mower_id'], document['bind'], document['port'])
        device, secret = bytes.fromhex(document['device']), bytes.fromhex(document['secret'])
        pin = document.get('certificate_sha256', '')
        if len(device) != 16 or not any(device) or len(secret) != 32 or not any(secret):
            raise ValueError('Invalid receiver identities.')
        if version == 1:
            if bytes.fromhex(pin).hex() != pin or len(pin) != 64:
                raise ValueError('Invalid receiver certificate pin.')
            return ReceiverProfile(document['mower_id'], document['bind'], document['port'], pin, device, secret)
        if type(document['serial']) is not int or not 0 < document['serial'] < 2**32:
            raise ValueError('Invalid mower serial.')
        return ReceiverProfile(document['mower_id'], document['bind'], document['port'], '', device, secret,
                               'native-file', document['serial'])
    except (CredentialError, OSError, ValueError, TypeError, KeyError):
        raise ValueError('The receiver profile could not be opened for this Windows user.') from None


def configured_server(root, protect=protect_profile):
    profile = read_profile(root, protect)
    if profile.transport == 'native-file':
        devices = {profile.device: DeviceProfile(profile.mower_id, profile.secret)}
        collectors = {profile.device: CollectorProfile(profile.mower_id, profile.serial, profile.secret)}
        return server(profile.bind, profile.port, OnboardStore(root / DATABASE), devices,
                      collector_store=CollectorStore(root / DATABASE), collector_profiles=collectors,
                      native_cleartext=True)
    context, pin = tls_files(root)
    if pin != profile.certificate_sha256:
        raise ValueError('The receiver certificate changed after provisioning.')
    store = OnboardStore(root / DATABASE)
    return server(profile.bind, profile.port, store, {profile.device: DeviceProfile(profile.mower_id, profile.secret)}, context)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    setup = actions.add_parser('configure')
    setup.add_argument('--mower-id', required=True)
    setup.add_argument('--bind', required=True)
    setup.add_argument('--port', type=int, required=True)
    setup.add_argument('--transport', choices=('certificate', 'native-file'), default='certificate')
    setup.add_argument('--serial', type=int)
    actions.add_parser('serve')
    args = parser.parse_args()
    try:
        if args.action == 'configure':
            result = (configure_native(STATE, args.mower_id, args.serial, args.bind, args.port)
                      if args.transport == 'native-file' else configure(STATE, args.mower_id, args.bind, args.port))
            print(json.dumps(result, indent=2))
            return 0
        with configured_server(STATE) as host:
            print(f'Onboard TLS receiver listening on {host.server_address[0]}:{host.server_port}', flush=True)
            try:
                host.serve_forever()
            except KeyboardInterrupt:
                pass
    except (CredentialError, OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
