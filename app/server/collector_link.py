"""Bounded native TCP link for the owner's data-only collector extension.

Framing and negotiation follow the independently executed Main112.3 native
link fixtures. No Bluetooth, login, firmware, generic settings or motion API.
The complete expected image must match before the custom data selectors run.
"""
from collections import deque
from hashlib import sha256
import secrets
import socket
import struct
import time

from .collector_protocol import MAX_PACKET

VERSION = b'40.16_Main-App-P21NA_112.3'
TOKEN = 0x4C474338
STATUS = struct.Struct('<8I')
BLOCK = 0x4000


def require(value, message):
    if not value:
        raise ValueError(message)


def crc(raw):
    value = 0
    for byte in raw:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0x8C if value & 1 else 0)
    return value


def frame(channel, payload, linked=1):
    require(type(channel) is int and 0 <= channel < 2**32 and linked in (0, 1), 'Invalid native link.')
    require(type(payload) is bytes and len(payload) <= 4084, 'Invalid native payload.')
    data = bytearray(b'\x02\xfd' + struct.pack('<HI', len(payload) + 8, channel) + bytes((linked, 0)))
    data[9] = crc(data[1:9])
    data.extend(payload)
    data.extend((crc(data[1:]), 3))
    return bytes(data)


class FrameStream:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, chunk):
        self.buffer.extend(chunk)
        require(len(self.buffer) <= 65536, 'Native receive buffer exhausted.')
        packets = []
        while self.buffer:
            require(self.buffer[0] == 2 and (len(self.buffer) < 2 or self.buffer[1] == 0xFD), 'Invalid native framing.')
            if len(self.buffer) < 4:
                break
            size = int.from_bytes(self.buffer[2:4], 'little') + 4
            require(12 <= size <= 4096, 'Invalid native frame width.')
            if len(self.buffer) < size:
                break
            packet = bytes(self.buffer[:size])
            del self.buffer[:size]
            require(packet[-1] == 3 and packet[9] == crc(packet[1:9]) and packet[-2] == crc(packet[1:-2]),
                    'Invalid native checksum.')
            packets.append(packet)
        return packets


class DataLink:
    def __init__(self, connection, *, seconds=90, stop=None, defer_backend_registration=False):
        require(0 < seconds <= 120, 'Bounded native connection required.')
        require(type(defer_backend_registration) is bool and
                (not defer_backend_registration or seconds <= 25), 'Deferred server request requires a short data-only session.')
        self.connection = connection
        self.stream, self.queue = FrameStream(), deque()
        self.deadline = time.monotonic() + seconds
        self.stop = stop
        self.channel = None
        self.transaction = 1
        self.requests = self.received = self.sent = self.frames = 0
        self.image_verified = False
        self.control_metadata = []
        self.packet_limit_replied = False
        self.remote_endpoints = set()
        self.packet_limits_replied = set()
        self.last_received_metadata = None
        self.remote_rpc_rejections = []
        self.defer_backend_registration = defer_backend_registration
        self.deferred_backend_requests = []
        self.source_status = None
        self.connection.settimeout(0.5)

    def available(self):
        if self.stop is not None and self.stop.is_set():
            raise InterruptedError('Collector listener is stopping.')
        if time.monotonic() >= self.deadline:
            raise TimeoutError('Collector connection budget exhausted.')

    def send(self, packet):
        self.available()
        require(self.sent + len(packet) <= 1024 * 1024, 'Native transmit budget exhausted.')
        self.connection.sendall(packet)
        self.sent += len(packet)

    def receive(self, deadline):
        while not self.queue:
            self.available()
            if time.monotonic() >= deadline:
                raise TimeoutError('Native reply was not received.')
            try:
                raw = self.connection.recv(4096)
            except socket.timeout:
                continue
            if not raw:
                raise EOFError('Native collector connection closed.')
            self.received += len(raw)
            require(self.received <= 1024 * 1024, 'Native receive budget exhausted.')
            self.queue.extend(self.stream.feed(raw))
        self.available()
        self.frames += 1
        require(self.frames <= 4096, 'Native frame budget exhausted.')
        packet = self.queue.popleft()
        self.last_received_metadata = dict(channel=int.from_bytes(packet[4:8],'little'),control=packet[8],
                                          kind=packet[10],bytes=len(packet))
        if packet[8] == 1 and len(packet) >= 20:
            self.last_received_metadata.update(transaction=packet[11],operation=list(struct.unpack_from('<HH',packet,12)))
            if packet[10] == 1 and len(packet) >= 21:
                self.last_received_metadata.update(result=packet[16],payload_bytes=int.from_bytes(packet[17:19],'little'))
            elif packet[10] == 0:
                self.last_received_metadata['payload_bytes'] = int.from_bytes(packet[16:18],'little')
        return packet

    def handshake(self):
        require(self.channel is None, 'Native handshake is one-use.')
        deadline = min(self.deadline, time.monotonic() + 15)
        self.channel = secrets.randbelow(0x7FFFFFFE) + 1
        def expect(predicate):
            for _ in range(12):
                packet = self.receive_payload(deadline)
                channel, control, body = int.from_bytes(packet[4:8], 'little'), packet[8], packet[10:-2]
                if predicate(packet): return packet
                raise ValueError('Unexpected native Main negotiation reply.')
            raise ValueError('Native Main negotiation budget exhausted.')

        self.send(frame(0,b'\x14'+struct.pack('<II',self.channel,40)+b'Main\0',0))
        assigned = expect(lambda p:p[4:9] == bytes(5) and len(p) == 17 and p[10] == 0x15)
        require(assigned[11:15] == struct.pack('<I',self.channel),'Native Main link assignment differs.')
        self.send(frame(self.channel,b'\x08\x01',0))
        selected = expect(lambda p:p[8] == 0 and int.from_bytes(p[4:8],'little') == self.channel and p[10] == 9)
        require(len(selected) == 15 and selected[10:-2] == b'\x09\1\1','Native Main protocol selection refused.')
        code, version = self._rpc(96, 0, b'')
        require(code == 0 and version in (VERSION, VERSION + b'\0'), 'Unexpected Main version.')

    def receive_payload(self,deadline):
        """Service known link controls even when they arrive during an RPC."""
        for _ in range(12):
            packet = self.receive(deadline)
            body = packet[10:-2]
            channel = int.from_bytes(packet[4:8],'little')
            if packet[8] == 1 and channel in self.remote_endpoints and body[:1] == b'\0':
                require(len(body) >= 8 and len(body) == 8+int.from_bytes(body[6:8],'little'),
                        'Malformed request to the unsupported PC endpoint.')
                if self.defer_backend_registration and body[2:6] == struct.pack('<HH',4098,0) and len(body) == 12:
                    require(not self.deferred_backend_requests,'Only one unanswered backend registration request is allowed.')
                    # Main's public requests are independent of this server
                    # request. Do not implement the vendor challenge service,
                    # report authentication success or elevate either link.
                    # The caller closes the socket within25 seconds instead.
                    self.deferred_backend_requests.append(dict(channel=channel,transaction=body[1],
                        operation=[4098,0],payload_bytes=4,reply_sent=False))
                    continue
                require(len(self.remote_rpc_rejections) < 8,'Unsupported PC endpoint request budget exhausted.')
                self.remote_rpc_rejections.append(dict(channel=channel,transaction=body[1],
                    operation=list(struct.unpack_from('<HH',body,2)),payload_bytes=len(body)-8,result=1))
                # The PC provides no vendor backend registration service. A
                # generic failure is honest refusal, never authentication success
                # or a fabricated challenge. Main uses its separate link ID.
                self.send(frame(channel,b'\1'+body[1:6]+b'\1\0\0'))
                continue
            if packet[8] == 0:
                self.control_metadata.append(dict(channel=int.from_bytes(packet[4:8],'little'),control=0,
                    opcode=body[0] if body else None,bytes=len(packet),body_hex=body.hex() if len(body)<=8 else None))
                require(len(self.control_metadata) <= 32,'Native control budget exhausted.')
                if channel in self.remote_endpoints and body == b'\x08\1':
                    self.send(frame(channel,b'\x09\1\1',0))
                    continue
            if packet[4:9] == bytes(5):
                announcement = len(body) == 5 and body[0] == 0 and any(body[1:])
                target = int.from_bytes(body[1:],'little') if len(body) == 5 else None
                limit = (len(body) == 5 and body[0] == 0x1c and target in self.remote_endpoints|{self.channel}
                         and target not in self.packet_limits_replied)
                if announcement or limit:
                    if announcement:
                        remote = int.from_bytes(body[1:],'little')
                        require(remote not in self.remote_endpoints and len(self.remote_endpoints) < 2,
                                'Unexpected repeated native endpoint announcement.')
                        self.remote_endpoints.add(remote)
                        # Negotiate this endpoint separately from Main. This
                        # alone does not complete vendor backend registration;
                        # unsupported server requests are refused above.
                        self.send(frame(0,b'\1\1'+body[1:],0))
                    elif limit:
                        self.send(frame(0,b'\x1d'+struct.pack('<II',target,2048),0))
                        self.packet_limits_replied.add(target)
                        self.packet_limit_replied = self.channel in self.packet_limits_replied
                    continue
            return packet
        raise ValueError('Native interleaved control budget exhausted.')

    def _rpc(self, major, minor, arguments):
        self.available()
        public = (major, minor) in ((96, 0), (4698, 10), (4664, 0)) and arguments == b''
        hashes = ((major, minor) == (5826, 1) and arguments in
                  (b'\1\1\0cxu-fw-sha256-' + f'{offset:06x}'.encode('ascii') + b'\0'
                   for offset in range(0, 0x200000, BLOCK)))
        data = (self.image_verified and (major, minor) == (4826, 4) and len(arguments) == 8
                and arguments[:4] == struct.pack('<I', TOKEN))
        ack = (self.image_verified and (major, minor) == (4826, 5) and len(arguments) == 148
               and arguments[:8] == struct.pack('<II', TOKEN, 140))
        clock = self.image_verified and (major, minor) == (6746, 5) and arguments == b''
        dimensions = self.image_verified and (major, minor) == (4796, 0) and arguments == b'\1'
        require(public or hashes or data or ack or clock or dimensions, 'Outside the fixed collector protocol.')
        self.requests += 1
        require(self.requests <= 2048 and self.channel is not None, 'Native request budget exhausted.')
        self.transaction = self.transaction % 255 + 1
        marker = bytes((1, self.transaction)) + struct.pack('<HH', major, minor)
        self.send(frame(self.channel, b'\0' + marker[1:] + struct.pack('<H', len(arguments)) + arguments))
        packet = self.receive_payload(min(self.deadline, time.monotonic() + 5))
        body = packet[10:-2]
        require(packet[8] == 1 and int.from_bytes(packet[4:8], 'little') == self.channel
                and len(body) >= 9 and body[:6] == marker and len(body) == 9 + int.from_bytes(body[7:9], 'little'),
                'Unexpected native RPC reply.')
        return body[6], body[9:]

    def verify(self, serial, image):
        self.image_verified = False
        require(type(serial) is int and 0 < serial < 2**32 and type(image) is bytes and len(image) == 0x200000,
                'Exact owned image and serial required.')
        require(self._rpc(4698, 10, b'') == (0, struct.pack('<I', serial)), 'Wrong mower serial.')
        require(self._rpc(4664, 0, b'') == (0, b'\0'), 'Collector link must remain public.')
        for offset in range(0, len(image), BLOCK):
            code, raw = self._rpc(5826, 1, b'\1\1\0cxu-fw-sha256-' + f'{offset:06x}'.encode('ascii') + b'\0')
            require(code == 0 and raw == b'\x20\0\0\0' + sha256(image[offset:offset + BLOCK]).digest(),
                    'Collector firmware differs.')
        self.image_verified = True

    def read_clock(self):
        """Read the public local clock; never set time, offset or sync policy."""
        started = time.time_ns() // 1_000_000
        monotonic = time.monotonic()
        code, raw = self._rpc(6746, 5, b'')
        finished = time.time_ns() // 1_000_000
        require(code == 0 and len(raw) == 4, 'Public local-clock read unavailable.')
        require(0 <= finished-started <= 2000 and
                abs((finished-started)/1000-(time.monotonic()-monotonic)) <= .1,
                'Uncertain PC clock during source-clock observation.')
        return dict(source='Clock.GetLocalTime', local_seconds=int.from_bytes(raw,'little'),
                    started_utc_ms=started, finished_utc_ms=finished)

    def read_cutter_offset(self):
        code,raw=self._rpc(4796,0,b'\1')
        require(code==0 and len(raw)==8,'Public cutting-disc dimension unavailable.')
        x,y=struct.unpack('<ii',raw)
        require(abs(x)<=1000 and abs(y)<=1000,'Cutting-disc offset outside mower bounds.')
        return [x,y]

    def get(self, offset=0, maximum=240):
        require(self.image_verified, 'Verify the complete owner image before accessing collector data.')
        require(type(offset) is int and 0 <= offset <= MAX_PACKET and type(maximum) is int and 1 <= maximum <= 240,
                'Invalid collector fragment.')
        arguments = struct.pack('<2I', TOKEN, offset | (maximum << 16))
        for attempt in range(3):
            code, raw = self._rpc(4826, 4, arguments)
            if (code, raw) != (1, b'') or attempt == 2:
                break
            # The native reader explicitly refuses a busy source lock with
            # result1 and no payload. Retry only this completed read refusal;
            # timeouts, malformed replies and ACKs are never replayed.
            self.available()
            time.sleep(0.03)
        require(len(raw) >= 4 and int.from_bytes(raw[:4], 'little') == len(raw)-4, 'Virtual file read length differs.')
        raw = raw[4:]
        require(code == 0 and 36 <= len(raw) <= 36 + maximum and struct.unpack_from('<I', raw, 32)[0] == offset,
                'Collector fragment was refused or malformed.')
        state = STATUS.unpack_from(raw)
        phase, error, number, size, loaded, cursor, total, ack_valid = state
        require(phase in range(1, 6) and error <= 3 and size <= 32768 and loaded <= size and ack_valid in (0, 1)
                and total <= MAX_PACKET, 'Collector status exceeds its bounds.')
        if phase == 3:
            require(error == 0 and 0 < size == loaded and total == size + 148 and offset <= total
                    and len(raw) == 36 + min(maximum, total - offset), 'Inconsistent saved collector file.')
        else:
            require(len(raw) == 36 and total == 0, 'Unready collector supplied data.')
        self.source_status = list(state)
        return state, raw[36:]

    def packet(self):
        require(self.image_verified, 'Exact image is not verified.')
        for _ in range(80):
            state, fragment = self.get()
            if state[0] == 4:
                return None
            require(state[0] != 5, 'Collector source read failed; this connection will close.')
            if state[0] == 3:
                break
        else:
            raise TimeoutError('Collector file did not become ready within its bounded reads.')
        raw = bytearray(fragment)
        while len(raw) < state[6]:
            observed, fragment = self.get(len(raw))
            require(observed == state, 'Pending collector file changed during transfer.')
            raw.extend(fragment)
        return bytes(raw)

    def acknowledge(self, ack):
        require(self.image_verified and type(ack) is bytes and len(ack) == 140, 'Exact durable file ACK required.')
        code, raw = self._rpc(4826, 5, struct.pack('<II', TOKEN, 140) + ack)
        require(code == 0 and raw == struct.pack('<I', 140), 'Collector acknowledgement unconfirmed.')
        state, _ = self.get(0, 1)
        require(state[1] == 0 and state[7] == 1,
                'Collector acknowledgement returned an unexpected state.')
        return state

    def close(self):
        require(self.channel is not None, 'No owned native link exists.')
        self.send(frame(0, b'\2' + struct.pack('<I', self.channel), 0))
        reply = self.receive_payload(min(self.deadline, time.monotonic() + 3))
        require(reply[4:9] == bytes(5) and reply[10:-2] == b'\3\1' + struct.pack('<I', self.channel),
                'Native link closure unconfirmed.')


def deliver(link, serial, image, store, profiles, *, max_files=16):
    """One connection; durable receipt precedes each ACK. No command replay.

    A dropped data ACK is resolved by duplicate-safe import on a later native
    connection. An ambiguous connection never causes an install/settings action.
    """
    require(type(max_files) is int and 1 <= max_files <= 16, 'Bounded file delivery required.')
    link.handshake()
    link.verify(serial, image)
    result = dict(files=0, new_files=0, new_samples=0, duplicate_files=0, empty=False)
    for _ in range(max_files):
        packet = link.packet()
        if packet is None:
            result['empty'] = True
            break
        ack, imported = store.accept(packet, profiles)
        # The decoded identity is enforced by the inbox profile. The ACK's file
        # number is also required in the MCU's returned cursor, not just result0.
        state = link.acknowledge(ack)
        require(state[5] == int.from_bytes(ack[32:40], 'little'), 'Collector ACK cursor differs.')
        result['files'] += 1
        for name in ('new_files', 'new_samples', 'duplicate_files'):
            result[name] += imported[name]
    link.close()
    return result
