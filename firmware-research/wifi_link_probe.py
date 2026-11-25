"""One fixed TIF handshake and version getter over the mower's LAN connection.

No file, memory, firmware, motor, login or configuration command is sent on TCP.
The existing BLE helper performs one PIN-authorized check and endpoint rollback.
"""
import argparse
import asyncio
import json
from pathlib import Path
import re
import socket
import struct
import sys
import time

from ble_status import frame, valid_frame
import wifi_transport_capture as capture

EXPECTED_VERSION = '40.16_Main-App-P21NA_112.3'


class FrameStream:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, chunk):
        self.buffer.extend(chunk)
        if len(self.buffer) > 65536:
            raise ValueError('Receive buffer limit exceeded')
        packets = []
        while self.buffer:
            if self.buffer[0] != 2 or (len(self.buffer) >= 2 and self.buffer[1] != 0xFD):
                raise ValueError('Unexpected framing; no protocol reply sent')
            if len(self.buffer) < 4:
                break
            size = int.from_bytes(self.buffer[2:4], 'little') + 4
            if not 12 <= size <= 4096:
                raise ValueError('Unexpected frame length')
            if len(self.buffer) < size:
                break
            packet = bytes(self.buffer[:size])
            del self.buffer[:size]
            if not valid_frame(packet):
                raise ValueError('Invalid frame checksum')
            packets.append(packet)
        return packets


class VersionConversation:
    def __init__(self):
        self.state, self.channel = 'create-link', None
        self.version, self.done = None, False
        self.packet_limit_replied = False

    def accept(self, packet):
        if not valid_frame(packet):
            raise ValueError('Invalid frame')
        channel = int.from_bytes(packet[4:8], 'little')
        ctrl, payload = packet[8], packet[10:-2]
        if self.state == 'create-link':
            if channel != 0 or ctrl != 0 or len(payload) != 5 or payload[0] != 0:
                raise ValueError('Expected recorded create-link request')
            self.channel = int.from_bytes(payload[1:], 'little')
            if self.channel == 0:
                raise ValueError('Zero link ID refused')
            self.state = 'protocol'
            # Native 0x080587D6 decodes this; 0x0803AB00 accepts result1.
            return [frame(0, b'\x01\x01' + payload[1:], 0),
                    frame(self.channel, b'\x08\x01', 0)]
        if (not self.done and not self.packet_limit_replied and channel == 0 and ctrl == 0
                and payload == b'\x1c' + struct.pack('<I', self.channel)):
            # Native 0x0803A860 requests this after link acceptance. The native
            # decoder accepts opcode0x1D/linkId/uint32 and clamps to its limit.
            self.packet_limit_replied = True
            return [frame(0, b'\x1d' + struct.pack('<II', self.channel, 2048), 0)]
        if channel != self.channel:
            return []
        if self.state == 'protocol':
            if ctrl != 0 or not payload or payload[0] != 9:
                return []
            if payload != b'\x09\x01\x01':
                raise ValueError('Protocol selection was not accepted')
            self.state = 'version'
            return [frame(self.channel, b'\0\x01' + struct.pack('<HHH', 96, 0, 0))]
        if self.state == 'version':
            if (ctrl != 1 or len(payload) < 9 or payload[:2] != b'\x01\x01'
                    or payload[2:6] != struct.pack('<HH', 96, 0)):
                return []
            if payload[6] != 0 or len(payload) != 9 + int.from_bytes(payload[7:9], 'little'):
                raise ValueError('Version getter failed or length differs')
            self.version = payload[9:].rstrip(b'\0').decode('ascii')
            if self.version != EXPECTED_VERSION:
                raise ValueError('Unexpected Wi-Fi node version')
            self.state, self.done = 'done', True
        return []


class VersionServer(capture.RawServer):
    def serve(self):
        status = {'status': 'STARTING', 'limits': 'Handshake and one version getter only; no firmware transfer or installation.'}
        try:
            if self.client_ip is None:
                raise ValueError('Previously observed mower IP required')
            with socket.socket() as listener:
                listener.bind((self.bind, self.port))
                self.port = listener.getsockname()[1]
                listener.listen(1)
                listener.settimeout(0.5)
                self.record(event='listening', address=self.bind, port=self.port)
                self.ready.set()
                deadline = time.monotonic() + min(self.seconds, 120)
                conn = None
                while time.monotonic() < deadline and not self.stop.is_set():
                    try:
                        incoming, peer = listener.accept()
                    except socket.timeout:
                        continue
                    if peer[0] != self.client_ip:
                        incoming.close()
                        continue
                    conn = incoming
                    self.record(event='tcp_connected', peer=peer[0], attempt=1)
                    break
                if conn is None:
                    raise TimeoutError('No mower connection')
                with conn, (self.run / 'version-rx.bin').open('xb') as received, (self.run / 'version-tx.bin').open('xb') as sent:
                    conn.settimeout(0.5)
                    conversation, stream = VersionConversation(), FrameStream()
                    end = min(deadline, time.monotonic() + 20)
                    total, count, transmitted = 0, 0, 0
                    while time.monotonic() < end and not self.stop.is_set() and not conversation.done:
                        try:
                            chunk = conn.recv(min(4096, 65536 - total))
                        except socket.timeout:
                            continue
                        if not chunk:
                            break
                        received.write(chunk)
                        total += len(chunk)
                        for packet in stream.feed(chunk):
                            count += 1
                            if count > 16:
                                raise ValueError('Receive frame budget exceeded')
                            self.record(event='received_frame', length=len(packet), ctrl=packet[8], state=conversation.state)
                            for reply in conversation.accept(packet):
                                transmitted += 1
                                if transmitted > 4:
                                    raise ValueError('Fixed transmit budget exceeded')
                                conn.sendall(reply)
                                sent.write(reply)
                                self.record(event='sent_frame', length=len(reply), ctrl=reply[8], state=conversation.state)
                        if total >= 65536:
                            raise ValueError('Receive byte limit exceeded')
                    status.update(state=conversation.state, channel=conversation.channel, received_frames=count,
                                  sent_frames=transmitted, received_bytes=total, version=conversation.version)
                    if not conversation.done:
                        raise RuntimeError('Version exchange incomplete')
                    status['status'] = 'WIFI_VERSION_READ_VERIFIED'
                    self.record(event='version_verified', version=conversation.version)
        except Exception as error:
            self.error = str(error)
            status.update(status='VERSION_READ_NOT_VERIFIED', error=self.error)
            self.record(event='probe_error', error=self.error)
        finally:
            capture.save(self.run / 'version-result.json', status)
            self.ready.set()
            self.record(event='server_stopped')


async def main(run, pin):
    config = json.loads((run / 'test-config.json').read_text(encoding='utf-8-sig'))
    if config.get('probe') != 'version-only' or config.get('client_ip') != '192.168.50.20':
        raise ValueError('Fixed version-only experiment required')
    await capture.main(run, pin, server_class=VersionServer)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    args = parser.parse_args()
    pin_text = sys.stdin.readline().strip()
    if not re.fullmatch(r'[0-9]{4}', pin_text):
        parser.error('Four-digit PIN required through local stdin')
    pin = int(pin_text)
    del pin_text
    asyncio.run(main(args.run.resolve(strict=True), pin))
