"""Authenticated, bounded delivery of a closed native collector file.

This data protocol cannot name an arbitrary mower path or execute a command.
The device's provisioned key authenticates both the packet and its durable ACK.
Native gzip bytes remain unencrypted. HMAC authenticates bytes and binds retries
across connections; it does not encrypt either mower memory or the file.
"""
from dataclasses import dataclass, field
import hashlib
import hmac
import struct
import zlib

from .onboard_protocol import AuthenticationError, ProtocolError


HEADER = struct.Struct('<4sBBH16sIIQ32s32sIII')
ACK = struct.Struct('<4sBBH16sIIQ32s32sI')
MAX_FILE = 32768
MAX_PACKET = HEADER.size + MAX_FILE + 32
ACK_BYTES = ACK.size + 32
CHANNEL = 8
PROFILE_SHA256 = bytes.fromhex('d4abc1832711c3dfeb825bd713f7eb04b9ccc6134cdf231c7c6126c78cdb5a28')
MEDIA_TYPE = 'application/vnd.robomower.collector-v1'


@dataclass(frozen=True)
class FilePacket:
    device: bytes
    serial: int
    channel: int
    file_number: int
    profile_sha256: bytes
    file_sha256: bytes
    digest: bytes
    raw: bytes = field(repr=False)


def require(condition, message):
    if not condition:
        raise ProtocolError(message)


def encode_file(device, serial, file_number, raw, key, profile_sha256=PROFILE_SHA256):
    require(type(device) is bytes and len(device) == 16 and any(device), 'Invalid device identity.')
    require(type(key) is bytes and len(key) == 32 and any(key), 'Invalid device key.')
    require(type(serial) is int and 0 < serial < 2**32 and type(file_number) is int and 0 <= file_number < 2**64,
            'Invalid native file identity.')
    require(type(raw) is bytes and 0 < len(raw) <= MAX_FILE, 'Invalid closed file size.')
    require(type(profile_sha256) is bytes and len(profile_sha256) == 32, 'Invalid collector profile identity.')
    head = HEADER.pack(b'RMCF', 1, 0, HEADER.size, device, serial, CHANNEL, file_number,
                       profile_sha256, hashlib.sha256(raw).digest(), len(raw), 0, 0)
    head = head[:-4] + struct.pack('<I', zlib.crc32(head[:-4]))
    body = head + raw
    return body + hmac.digest(key, body, 'sha256')


def decode_file(packet, key_for_device):
    require(type(packet) is bytes and HEADER.size + 32 < len(packet) <= MAX_PACKET, 'Invalid file packet size.')
    magic, version, flags, size, device, serial, channel, number, profile, digest, length, reserved, crc = HEADER.unpack_from(packet)
    require((magic, version, flags, size, channel, reserved) == (b'RMCF', 1, 0, HEADER.size, CHANNEL, 0)
            and serial > 0 and any(device) and zlib.crc32(packet[:HEADER.size-4]) == crc
            and 0 < length <= MAX_FILE and len(packet) == HEADER.size + length + 32, 'Invalid file packet header.')
    key = key_for_device(device)
    if type(key) is not bytes or len(key) != 32 or not hmac.compare_digest(hmac.digest(key, packet[:-32], 'sha256'), packet[-32:]):
        raise AuthenticationError('File authentication failed.')
    raw = packet[HEADER.size:-32]
    require(hmac.compare_digest(hashlib.sha256(raw).digest(), digest), 'File digest differs from the authenticated header.')
    return FilePacket(device, serial, channel, number, profile, digest, hashlib.sha256(packet).digest(), raw)


def encode_ack(packet, key):
    head = ACK.pack(b'RMCA', 1, 0, ACK_BYTES, packet.device, packet.serial, packet.channel,
                    packet.file_number, packet.file_sha256, packet.digest, 0)
    head = head[:-4] + struct.pack('<I', zlib.crc32(head[:-4]))
    return head + hmac.digest(key, head, 'sha256')


def verify_ack(raw, packet, key):
    require(type(raw) is bytes and len(raw) == ACK_BYTES, 'Incomplete file acknowledgement.')
    if not hmac.compare_digest(raw, encode_ack(packet, key)):
        raise AuthenticationError('File acknowledgement does not match the pending packet.')
    return True
