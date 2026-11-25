"""Remember a personal cloud login using Windows current-user DPAPI."""
import base64
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path


class CredentialError(RuntimeError):
    pass


class DataBlob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(data, decrypt=False, *, purpose='RoboMower cloud login'):
    if os.name != 'nt':
        raise CredentialError('Saved login requires the Windows PC service.')
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data)
    source = DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    output = DataBlob()
    entropy_buffer = ctypes.create_string_buffer((purpose + ' v1').encode('ascii'))
    entropy = DataBlob(len(entropy_buffer.raw)-1, ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    if decrypt:
        function = crypt.CryptUnprotectData
        function.argtypes = [ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.POINTER(DataBlob),
                             ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob)]
        ok = function(ctypes.byref(source), None, ctypes.byref(entropy), None, None, 1, ctypes.byref(output))
    else:
        function = crypt.CryptProtectData
        function.argtypes = [ctypes.POINTER(DataBlob), wintypes.LPCWSTR, ctypes.POINTER(DataBlob),
                             ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob)]
        ok = function(ctypes.byref(source), purpose, ctypes.byref(entropy), None, None, 1, ctypes.byref(output))
    if not ok:
        raise CredentialError('Windows could not unlock or save this login for the current user. Enter the application credentials again.')
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        kernel.LocalFree(ctypes.cast(output.data, ctypes.c_void_p))


class CredentialVault:
    def __init__(self, path, protect=dpapi):
        self.path = Path(path)
        self.protect = protect

    @property
    def available(self):
        return self.path.is_file()

    def save(self, key, secret, mower_id=None):
        payload = json.dumps({'key': key, 'secret': secret, 'mower_id': mower_id}).encode('utf-8')
        encrypted = self.protect(payload)
        document = {'version': 1, 'scope': 'windows-current-user',
                    'protected_data': base64.b64encode(encrypted).decode('ascii')}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(document), encoding='ascii')
        temporary.replace(self.path)

    def load(self):
        if not self.available:
            return None
        try:
            if self.path.stat().st_size > 32_768:
                raise ValueError('Oversized vault')
            document = json.loads(self.path.read_text(encoding='ascii'))
            if document.get('version') != 1 or document.get('scope') != 'windows-current-user':
                raise ValueError('Unsupported vault')
            payload = self.protect(base64.b64decode(document['protected_data'], validate=True), decrypt=True)
            credentials = json.loads(payload)
            if (not isinstance(credentials, dict) or not isinstance(credentials.get('key'), str)
                or not isinstance(credentials.get('secret'), str) or not credentials['key']
                or not credentials['secret'] or len(credentials['key']) > 512 or len(credentials['secret']) > 2048):
                raise ValueError('Invalid saved login')
            return credentials
        except CredentialError:
            raise
        except (OSError, ValueError, KeyError, TypeError):
            raise CredentialError('The saved login is unreadable. Enter the application credentials again.') from None

    def forget(self):
        self.path.unlink(missing_ok=True)
