"""One isolated 192 KiB file round trip over the verified native Wi-Fi link.

Only a prepared random test filename can be created, read or removed. No
installer, flash, configuration, reset or motor command is provided on TCP.
The existing BLE helper restores the vendor FOTA endpoint afterward.
"""
import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import re
import socket
import struct
import sys
import time

from ble_status import frame
import wifi_transport_capture as capture
from wifi_link_probe import FrameStream, VersionConversation

SIZE = 192 * 1024
PREFIX = b'ROBO MOWER WIFI TRANSFER TEST - NOT FIRMWARE\n'
CONTENT = (PREFIX + b''.join(hashlib.sha256(struct.pack('<I', i)).digest()
                           for i in range((SIZE + 31) // 32)))[:SIZE]
CONTENT_SHA = hashlib.sha256(CONTENT).hexdigest()
NAME = re.compile(r'cxw-[0-9a-f]{16}\.tmp\Z')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def absent(rpc, path):
    """Successful filtered listing, no entries, and successful close required."""
    result, handle = rpc(4826, 11, b'\0' + path + b'\0')
    require(result == 0 and len(handle) == 4, 'Cannot open filtered listing')
    try:
        result, data = rpc(4826, 13, handle)
        require(result == 1 and not data, 'Test path exists or listing is not empty')
    finally:
        result, data = rpc(4826, 12, handle)
        require(result == 0 and not data, 'Listing close failed')


def round_trip(rpc, filename, report, before_cleanup=None):
    require(NAME.fullmatch(filename) is not None, 'Prepared isolated filename required')
    path = filename.encode('ascii')
    report.update(filename=filename, expected_size=SIZE, expected_sha256=CONTENT_SHA,
                  cleanup_verified=False, file_open_attempted=False)
    result, data = rpc(4826, 0, b'')
    require(result == 0 and data == b'\x01', 'Filesystem unavailable')
    result, data = rpc(4826, 1, b'')
    require(result == 0 and data == b'\x01\0\0\0\0', 'Unexpected filesystem volumes')
    result, data = rpc(4956, 0, b'\0')
    require(result == 0 and len(data) == 28, 'Filesystem capacity query failed')
    total, used, blocks, free_blocks, allocated, deleted, retval = struct.unpack('<6Ii', data)
    report['capacity'] = dict(total=total, used=used, blocks=blocks, free_blocks=free_blocks,
                              allocated_pages=allocated, deleted_pages=deleted, retval=retval)
    require(retval == 0 and 0 < used <= total and total - used >= SIZE + 512 * 1024
            and free_blocks >= 4, 'Insufficient verified free filesystem space')
    result, data = rpc(4826, 26, b'')
    require(result == 0 and len(data) == 4, 'Write-payload limit unavailable')
    maximum = int.from_bytes(data, 'little')
    require(256 <= maximum <= 4096, 'Unexpected native write-payload limit')
    report['max_write_payload'] = maximum
    chunk_size = min(1800, maximum)
    report['chunk_size'] = chunk_size
    absent(rpc, path)
    report['path_absent_before_write'] = True
    handle, pending, written, readback = None, False, 0, bytearray()
    primary_error = None
    try:
        # Record ambiguity before sending: an interrupted open may create a file.
        pending = report['file_open_attempted'] = True
        result, data = rpc(4826, 2, b'\0\0\x01\x01\x01' + path + b'\0')
        require(result == 0 and len(data) == 4, 'Test-file create failed')
        handle = data
        for offset in range(0, SIZE, chunk_size):
            chunk = CONTENT[offset:offset + chunk_size]
            result, data = rpc(4826, 5, handle + struct.pack('<I', len(chunk)) + chunk)
            require(result == 0 and data == struct.pack('<I', len(chunk)), 'Write acknowledgement differs')
            written += len(chunk)
            report['written_bytes'] = written
        result, data = rpc(4826, 3, handle)
        require(result == 0 and not data, 'Write close failed')
        handle = None
        report['written_bytes'] = written
        result, data = rpc(4826, 2, b'\0\x01\0\0\0' + path + b'\0')
        require(result == 0 and len(data) == 4, 'Test-file read open failed')
        handle = data
        while len(readback) < SIZE:
            count = min(chunk_size, SIZE - len(readback))
            result, data = rpc(4826, 4, handle + struct.pack('<I', count))
            require(result == 0 and len(data) == count + 4
                    and data[:4] == struct.pack('<I', count), 'Read length differs')
            offset = len(readback)
            require(data[4:] == CONTENT[offset:offset + count], 'Readback content differs')
            readback.extend(data[4:])
            report['readback_bytes'] = len(readback)
        result, data = rpc(4826, 4, handle + struct.pack('<I', 1))
        require(result == 0 and data == bytes(4), 'Unexpected data after expected end of file')
        result, data = rpc(4826, 3, handle)
        require(result == 0 and not data, 'Read close failed')
        handle = None
        report.update(readback_bytes=len(readback), readback_sha256=hashlib.sha256(readback).hexdigest(),
                      content_verified=True)
    except Exception as error:
        primary_error = error
        raise
    finally:
        if before_cleanup is not None:
            before_cleanup()
        cleanup_errors = []
        if handle is not None:
            try:
                result, data = rpc(4826, 3, handle)
                require(result == 0 and not data, 'Cleanup close failed')
                handle = None
            except Exception as error:
                cleanup_errors.append(type(error).__name__ + ': ' + str(error))
        if pending and handle is None:
            try:
                result, data = rpc(4826, 7, b'\0' + path + b'\0')
                require(result == 0 and not data, 'Test-file removal failed')
                absent(rpc, path)
                report['cleanup_verified'] = True
            except Exception as error:
                cleanup_errors.append(type(error).__name__ + ': ' + str(error))
        if cleanup_errors:
            report['cleanup_errors'] = cleanup_errors
            if primary_error is None:
                raise RuntimeError('Test-file cleanup not verified')


class Wire:
    def __init__(self, conn, server, deadline):
        self.conn, self.server, self.deadline = conn, server, deadline
        self.stream, self.packets = FrameStream(), deque()
        self.rx, self.tx, self.frames, self.requests, self.transaction = 0, 0, 0, 0, 1
        self.channel = None
        self.started, self.last_rpc, self.max_round_trip = time.monotonic(), None, 0

    def send(self, packet):
        require(self.tx + len(packet) <= 768 * 1024, 'Transmit budget exceeded')
        self.conn.sendall(packet)
        self.tx += len(packet)

    def receive(self, deadline):
        while not self.packets:
            if time.monotonic() >= self.deadline:
                raise TimeoutError('Wi-Fi session time budget exceeded')
            if time.monotonic() >= deadline:
                raise TimeoutError('Wi-Fi request response deadline exceeded')
            try:
                data = self.conn.recv(4096)
            except socket.timeout:
                continue
            if not data:
                raise EOFError('Mower closed the test connection')
            self.rx += len(data)
            require(self.rx <= 768 * 1024, 'Receive budget exceeded')
            self.packets.extend(self.stream.feed(data))
        self.frames += 1
        require(self.frames <= 2048, 'Receive-frame budget exceeded')
        return self.packets.popleft()

    def handshake(self):
        conversation = VersionConversation()
        deadline = time.monotonic() + 15
        while not conversation.done:
            for reply in conversation.accept(self.receive(deadline)):
                self.send(reply)
        self.channel = conversation.channel
        self.server.record(event='version_verified', version=conversation.version)

    def rpc(self, major, minor, data):
        require((major == 4826 and minor in (0, 1, 2, 3, 4, 5, 7, 11, 12, 13, 26))
                or (major, minor) == (4956, 0), 'Operation outside file-probe allowlist')
        self.requests += 1
        require(self.requests <= 1800, 'Fixed file-request budget exceeded')
        self.transaction = self.transaction % 255 + 1
        transaction = self.transaction
        self.last_rpc = dict(major=major, minor=minor, transaction=transaction, input_size=len(data))
        started = time.monotonic()
        self.send(frame(self.channel, bytes((0, transaction)) + struct.pack('<HHH', major, minor, len(data)) + data))
        deadline = time.monotonic() + 5
        while True:
            packet = self.receive(deadline)
            p = packet[10:-2]
            if (int.from_bytes(packet[4:8], 'little') != self.channel or packet[8] != 1
                    or len(p) < 9 or p[:2] != bytes((1, transaction))
                    or p[2:6] != struct.pack('<HH', major, minor)):
                continue
            require(len(p) == 9 + int.from_bytes(p[7:9], 'little'), 'Response length mismatch')
            self.max_round_trip = max(self.max_round_trip, time.monotonic() - started)
            return p[6], p[9:]

    def begin_cleanup(self):
        # Independent bounded window; never replay a timed-out write. This ends
        # before the BLE helper's six ten-second observations and restoration.
        self.deadline = time.monotonic() + 8


class FileServer(capture.RawServer):
    def serve(self):
        report = {'status': 'STARTING', 'firmware_or_installer_sent': False}
        wire = None
        try:
            config = json.loads((self.run / 'test-config.json').read_text(encoding='utf-8-sig'))
            filename = config['filename']
            require(NAME.fullmatch(filename) is not None, 'Prepared isolated filename required')
            require(self.client_ip == '192.168.50.20', 'Previously observed mower IP required')
            with socket.socket() as listener:
                listener.bind((self.bind, self.port))
                listener.listen(1)
                listener.settimeout(0.5)
                self.record(event='listening', address=self.bind, port=self.port)
                self.ready.set()
                deadline = time.monotonic() + 120
                while True:
                    require(not self.stop.is_set() and time.monotonic() < deadline, 'No mower connection')
                    try:
                        conn, peer = listener.accept()
                    except socket.timeout:
                        continue
                    if peer[0] != self.client_ip:
                        conn.close()
                        continue
                    break
                with conn:
                    conn.settimeout(0.5)
                    self.record(event='tcp_connected', peer=peer[0])
                    wire = Wire(conn, self, min(deadline, time.monotonic() + 50))
                    wire.handshake()
                    self.record(event='file_round_trip_started', filename=filename, size=SIZE)
                    start = time.monotonic()
                    round_trip(wire.rpc, filename, report, before_cleanup=wire.begin_cleanup)
                    report['round_trip_seconds'] = round(time.monotonic() - start, 3)
                    report['status'] = 'WIFI_FILE_ROUND_TRIP_VERIFIED_FILE_REMOVED'
                    self.record(event='file_round_trip_verified', filename=filename, sha256=CONTENT_SHA)
        except Exception as error:
            self.error = type(error).__name__ + ': ' + str(error)
            report.update(status='FILE_ROUND_TRIP_NOT_VERIFIED', error=self.error)
            self.record(event='probe_error', error=self.error)
        finally:
            if wire:
                report.update(received_bytes=wire.rx, transmitted_bytes=wire.tx,
                              received_frames=wire.frames, file_requests=wire.requests,
                              connection_seconds=round(time.monotonic() - wire.started, 3),
                              longest_rpc_seconds=round(wire.max_round_trip, 3), last_rpc=wire.last_rpc)
            capture.save(self.run / 'file-result.json', report)
            self.ready.set()
            self.record(event='server_stopped')


async def main(run, pin):
    config = json.loads((run / 'test-config.json').read_text(encoding='utf-8-sig'))
    require(config.get('probe') == 'file-roundtrip', 'Fixed file-roundtrip experiment required')
    plan = json.loads((capture.ROOT / 'private/wireless-update-20261024/preparation-plan.json').read_text())
    require('wifi_file_probe.py' in plan['connection_sources'], 'Sealed file-probe sources required')
    for name, expected in plan['connection_sources'].items():
        require(hashlib.sha256((capture.ROOT / name).read_bytes()).hexdigest() == expected,
                'Prepared connection source changed: ' + name)
    prior = json.loads((capture.ROOT / 'private/wireless-update-20261024/version-test-native-20261024T2136Z/result.json').read_text())
    require(prior.get('status') == 'WIFI_VERSION_READ_VERIFIED_VENDOR_ENDPOINT_RESTORED',
            'Accepted live version probe required')
    await capture.main(run, pin, server_class=FileServer)


if __name__ == '__main__':
    import asyncio
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    args = parser.parse_args()
    pin_text = sys.stdin.readline().strip()
    if not re.fullmatch(r'[0-9]{4}', pin_text):
        parser.error('Four-digit PIN required through local stdin')
    pin = int(pin_text)
    del pin_text
    asyncio.run(main(args.run.resolve(strict=True), pin))
