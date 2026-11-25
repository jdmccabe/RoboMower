"""Check the standalone ARM radio probe against synthetic ESP32-S3 ROM replies."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct

from check_arm import ArmCore, ROOT, RAM


STATE = RAM + 0x100
INPUT = RAM + 0x500
OUTPUT = RAM + 0x1000
WIDTH = 52
STATE_RANGE = ((STATE, STATE + WIDTH),)
SYNC, GET_INFO = 8, 20
SEND_SYNC, WAIT_SYNC, SEND_INFO, WAIT_INFO, VERIFIED, REFUSED, INVALID, EXHAUSTED, TIMEOUT = range(9)


def slip(raw):
    return b'\xc0' + raw.replace(b'\xdb', b'\xdb\xdd').replace(b'\xc0', b'\xdb\xdc') + b'\xc0'


def frame(direction, command, value=0, payload=b''):
    return slip(struct.pack('<BBHI', direction, command, len(payload), value) + payload)


class Probe(ArmCore):
    def init(self):
        self.mem_write(STATE, bytes([0xaa]) * WIDTH)
        self.call('rml_wifi_rom_init', STATE, writes=STATE_RANGE)
        assert self.state() == bytes(WIDTH)

    def state(self):
        return bytes(self.mem_read(STATE, WIDTH))

    def phase(self):
        return self.state()[10]

    def take(self, expected=b'', capacity=46):
        before = self.state()
        self.mem_write(OUTPUT, bytes([0xee]) * 46)
        allowed = STATE_RANGE + ((OUTPUT, OUTPUT + len(expected)),) if expected else ()
        size = self.call('rml_wifi_rom_request', STATE, OUTPUT, capacity, writes=allowed)
        assert size == len(expected)
        assert bytes(self.mem_read(OUTPUT, 46)) == expected + bytes([0xee]) * (46 - size)
        if not expected:
            assert self.state() == before

    def feed(self, data, *, accepted=True):
        self.mem_write(INPUT, data)
        self.call('rml_wifi_rom_receive', STATE, INPUT, len(data), writes=STATE_RANGE if accepted else ())

    def timeout(self, phase):
        self.call('rml_wifi_rom_timeout', STATE, writes=STATE_RANGE if self.phase() < VERIFIED else ())
        assert self.phase() == phase


SYNC_REQUEST = frame(0, SYNC, payload=b'\x07\x07\x12\x20' + b'\x55' * 32)
INFO_REQUEST = frame(0, GET_INFO)
SYNC_REPLY = frame(1, SYNC, value=0xc0db0001, payload=bytes(4))
FLAGS, ECO = 0x1c0db02, 17
INFO_DATA = struct.pack('<IB7sII', FLAGS, 5, bytes(range(7)), 9, ECO)
INFO_REPLY = frame(1, GET_INFO, payload=INFO_DATA + b'\0\0\x41\x42')


def check(build):
    manifest = json.loads((build / 'manifest.json').read_bytes())
    for name, digest in manifest['source_sha256'].items():
        path = ROOT.parents[1] / 'app/server/onboard_protocol.py' if name == 'onboard_protocol.py' else ROOT / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, 'Stale build ' + name
    probe = Probe(build)

    def waiting_info():
        probe.init()
        probe.take(SYNC_REQUEST)
        assert probe.phase() == WAIT_SYNC
        probe.feed(SYNC_REPLY * 8)
        assert probe.phase() == SEND_INFO
        probe.take(INFO_REQUEST)
        assert probe.phase() == WAIT_INFO

    probe.init()
    assert probe.phase() == SEND_SYNC
    probe.take(capacity=45)
    probe.take(SYNC_REQUEST)
    probe.take()
    boot_noise = b'ESP-ROM: boot message\n' + frame(1, 10, payload=bytes(4)) + b'\xc0\xdb\x06\xc0'
    probe.feed(boot_noise + SYNC_REPLY * 7 + SYNC_REPLY[:7])
    assert probe.phase() == WAIT_SYNC
    probe.feed(SYNC_REPLY[7:])
    assert probe.phase() == SEND_INFO
    probe.feed(INFO_REPLY, accepted=False)
    probe.take(capacity=9)
    probe.take(INFO_REQUEST)
    probe.take()
    for byte in INFO_REPLY:
        probe.feed(bytes([byte]))
    assert probe.phase() == VERIFIED
    assert struct.unpack_from('<II', probe.state()) == (FLAGS, ECO) and probe.state()[11] == 5
    probe.feed(INFO_REPLY, accepted=False)
    probe.timeout(VERIFIED)
    probe.take()

    malformed = bytearray(struct.pack('<BBHI', 1, GET_INFO, 25, 0) + INFO_DATA + bytes(4))
    wrong_chip = INFO_DATA[:12] + struct.pack('<I', 2) + INFO_DATA[16:]
    for data, expected in ((slip(malformed), INVALID),
                           (frame(1, GET_INFO, payload=wrong_chip + bytes(4)), INVALID),
                           (frame(1, GET_INFO, payload=b'\1\5\0\0'), REFUSED),
                           (INFO_REPLY[:-1], WAIT_INFO)):
        waiting_info()
        probe.feed(data)
        assert probe.phase() == expected and probe.state()[:8] == bytes(8)
        if expected == REFUSED:
            assert probe.state()[12:14] == b'\1\5'
        probe.timeout(TIMEOUT if expected == WAIT_INFO else expected)
        probe.take()

    for data, expected in ((frame(1, SYNC, payload=bytes(4)) * 8, INVALID),
                           (frame(1, SYNC, payload=bytes(2)), INVALID),
                           (b'x' * 1025, EXHAUSTED),
                           (b'x' * (1024 - len(SYNC_REPLY) * 8) + SYNC_REPLY * 8, EXHAUSTED)):
        probe.init()
        probe.take(SYNC_REQUEST)
        probe.feed(data)
        assert probe.phase() == expected
        probe.take()

    return {'status': 'STANDALONE_ARM_ROM_SECURITY_PROBE_CHECKED',
            'arm_blob_sha256': hashlib.sha256(probe.text).hexdigest(),
            'arm_calls': probe.calls, 'probe_bytes': WIDTH, 'rx_limit': 1024,
            'commands': ['SYNC', 'GET_SECURITY_INFO'],
            'scope': 'Byte framing and bounded parsing with synthetic input. UART ownership, physical ROM response and native restart remain separate.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    if not build.is_relative_to((ROOT.parent / 'private/onboard-logging-20261103').resolve()):
        raise ValueError('Expected a private offline build')
    report = check(build)
    output = build / datetime.now(timezone.utc).strftime('wifi-rom-check-%Y%m%dT%H%M%S%fZ.json')
    with output.open('x', encoding='utf-8') as evidence:
        evidence.write(json.dumps(report, indent=2) + '\n')
    print(json.dumps({**report, 'output': str(output)}))


if __name__ == '__main__':
    main()
