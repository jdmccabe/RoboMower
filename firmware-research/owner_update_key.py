"""Local owner signing key, protected with Windows current-user DPAPI.

No PIN, network, mower or firmware-programming access. Private key bytes are
never written unencrypted. Explicit new/sign commands create new artifacts.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import struct

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding

ROOT = Path(__file__).resolve().parent / 'private'


def private_path(path):
    path = Path(path).resolve()
    if not path.is_relative_to(ROOT.resolve()) or path == ROOT.resolve():
        raise ValueError('Path must be within the private research directory')
    return path


def dpapi(content, protect):
    if os.name != 'nt':
        raise RuntimeError('Windows current-user DPAPI required')
    class Blob(ctypes.Structure):
        _fields_ = [('size', ctypes.c_uint32), ('data', ctypes.POINTER(ctypes.c_ubyte))]
    crypt = ctypes.WinDLL('crypt32.dll', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32.dll', use_last_error=True)
    function = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(Blob)]
    function.restype = ctypes.c_int
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(content)
    source = Blob(len(content), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    description = ctypes.c_wchar_p('RoboMower owner firmware signing key') if protect else None
    if not function(ctypes.byref(source), ctypes.cast(description, ctypes.c_void_p) if description else None,
                    None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def public_der(key):
    return key.public_key().public_bytes(serialization.Encoding.DER,
                                         serialization.PublicFormat.SubjectPublicKeyInfo)


def create(directory):
    directory = private_path(directory)
    if directory.exists():
        raise ValueError('Preserve the existing key directory')
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    protected = dpapi(private, True)
    if dpapi(protected, False) != private:
        raise ValueError('DPAPI round-trip verification failed')
    public = public_der(key)
    info = {'algorithm': 'RSA2048-PKCS1v15-SHA256', 'private_storage': 'Windows DPAPI current user',
            'public_der_sha256': hashlib.sha256(public).hexdigest(),
            'public_modulus_sha256': hashlib.sha256(key.public_key().public_numbers().n.to_bytes(256, 'big')).hexdigest()}
    directory.mkdir(parents=True, exist_ok=False)
    (directory / 'owner-private-key.dpapi').write_bytes(protected)
    (directory / 'owner-public-key.der').write_bytes(public)
    (directory / 'key-info.json').write_text(json.dumps(info, indent=2))
    # Reload through exactly the path later signing operations use.
    if public_der(load(directory)) != public:
        raise ValueError('Stored key verification failed')
    return info


def load(directory):
    directory = private_path(directory)
    info = json.loads((directory / 'key-info.json').read_text())
    key = serialization.load_der_private_key(dpapi((directory / 'owner-private-key.dpapi').read_bytes(), False), None)
    public = public_der(key)
    if (not isinstance(key, rsa.RSAPrivateKey) or key.key_size != 2048
            or key.public_key().public_numbers().e != 65537
            or public != (directory / 'owner-public-key.der').read_bytes()
            or hashlib.sha256(public).hexdigest() != info['public_der_sha256']):
        raise ValueError('Stored owner key differs from its public identity')
    return key


def sign(directory, payload):
    payload = private_path(payload)
    if not re.fullmatch(r'cxu-[0-9a-f]{16}\.bin', payload.name):
        raise ValueError('Exact reserved custom-installer filename required')
    content = payload.read_bytes()
    if not 32 <= len(content) <= 0x50000 - 24 or len(content) % 4:
        raise ValueError('RAM payload exceeds native staging bounds or alignment')
    stack, entry = struct.unpack_from('<2I', content)
    if (not 0x20000000 < stack <= 0x20050000 or stack % 8
            or not entry & 1 or not 0x20000008 <= (entry & ~1) < 0x20000000 + len(content)):
        raise ValueError('Invalid RAM payload vectors')
    signature_path = payload.with_suffix('.sig')
    metadata_path = payload.with_suffix('.signing.json')
    if signature_path.exists() or metadata_path.exists():
        raise ValueError('Preserve existing signature evidence')
    key = load(directory)
    signature = key.sign(content, padding.PKCS1v15(), hashes.SHA256())
    key.public_key().verify(signature, content, padding.PKCS1v15(), hashes.SHA256())
    signature_path.write_bytes(signature)
    record = {'payload_bytes': len(content), 'payload_sha256': hashlib.sha256(content).hexdigest(),
              'signature_sha256': hashlib.sha256(signature).hexdigest(),
              'public_der_sha256': hashlib.sha256(public_der(key)).hexdigest(),
              'algorithm': 'RSA2048-PKCS1v15-SHA256', 'hardware_access': False}
    metadata_path.write_text(json.dumps(record, indent=2))
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    new = commands.add_parser('new'); new.add_argument('--directory', type=Path, required=True)
    signing = commands.add_parser('sign'); signing.add_argument('--directory', type=Path, required=True)
    signing.add_argument('--payload', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(create(args.directory) if args.command == 'new' else sign(args.directory, args.payload), indent=2))
