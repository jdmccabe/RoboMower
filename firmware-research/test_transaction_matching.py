"""Offline regressions for delayed duplicate replies; no real device is opened."""
import asyncio
import struct
import unittest

from ble_status import Session, frame, valid_frame
from usb_read_probe import UsbProbeSession


def reply_to(request, data):
    return frame(int.from_bytes(request[4:8], "little"),
                 b"\x01" + request[11:16] + b"\0" + struct.pack("<H", len(data)) + data)


class DuplicateSerial:
    def __init__(self):
        self.buffer = bytearray()
        self.requests = []

    def write(self, packet):
        self.requests.append(packet)
        response = reply_to(packet, f"entry-{len(self.requests)}".encode())
        self.buffer.extend(response)
        if len(self.requests) == 1:
            self.buffer.extend(response)  # A delayed duplicate of the first reply.
        return len(packet)

    @property
    def in_waiting(self):
        return len(self.buffer)

    def read(self, count):
        data = bytes(self.buffer[:count])
        del self.buffer[:count]
        return data


class DuplicateBle:
    def __init__(self):
        self.buffer = bytearray()
        self.requests = []
        self.session = None

    async def write_gatt_char(self, _characteristic, data, response=False):
        self.buffer.extend(data)
        if len(self.buffer) < 4 or len(self.buffer) < int.from_bytes(self.buffer[2:4], "little") + 4:
            return
        packet = bytes(self.buffer)
        self.buffer.clear()
        self.requests.append(packet)
        response_packet = reply_to(packet, f"entry-{len(self.requests)}".encode())
        self.session.receive(None, response_packet)
        if len(self.requests) == 1:
            self.session.receive(None, response_packet)


class TransactionMatchingTests(unittest.IsolatedAsyncioTestCase):
    def test_index_copy_cannot_open_maps_or_write_the_index(self):
        session = UsbProbeSession(None, owner_verified=True)
        session.version_verified = True
        forbidden = (
            (4826, 2, b"\0\x01\0\0\0Maps/site.cbor\0"),
            (4826, 2, b"\0\0\x01\x01\x01System/SwPkg/index.jbor\0"),
            (4826, 5, struct.pack("<II", 1, 0)),
            (4842, 0, b""),  # Installer extraction is outside the read-only scope.
        )
        for major, minor, data in forbidden:
            packet = frame(session.channel, b"\0\xaf" + struct.pack("<HHH", major, minor, len(data)) + data)
            with self.subTest(operation=(major, minor)), self.assertRaises(ValueError):
                session.check_request(packet)

    async def test_usb_duplicate_cannot_become_next_listing_entry(self):
        handle = DuplicateSerial()
        session = UsbProbeSession(handle, owner_verified=True)
        session.version_verified = True
        session.listing_handle = b"\x01\0\0\0"
        first = await session.command(4826, 13, session.listing_handle)
        second = await session.command(4826, 13, session.listing_handle)
        self.assertEqual(first, (0, b"entry-1"))
        self.assertEqual(second, (0, b"entry-2"))
        self.assertNotEqual(handle.requests[0][11], handle.requests[1][11])
        self.assertTrue(all(valid_frame(p) for p in handle.requests))

    async def test_ble_duplicate_cannot_become_next_file_chunk(self):
        client = DuplicateBle()
        session = Session(client)
        client.session = session
        request = frame(session.channel, b"\0\xaf" + struct.pack("<HHH", 4826, 4, 8)
                        + struct.pack("<II", 1, 128))
        predicate = lambda p: p[10:16] == b"\x01\xaf" + struct.pack("<HH", 4826, 4)
        first = await session.exchange(request, predicate)
        second = await session.exchange(request, predicate)
        self.assertEqual(first[19:-2], b"entry-1")
        self.assertEqual(second[19:-2], b"entry-2")
        self.assertNotEqual(client.requests[0][11], client.requests[1][11])
        self.assertTrue(all(valid_frame(p) for p in client.requests))


if __name__ == "__main__":
    unittest.main()
