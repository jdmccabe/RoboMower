"""Inspect validated native frames without retaining credentials or commands.

Pure metadata helpers: no network, Bluetooth, file, key or device access.
Only the public four-counter reply is decoded; other payloads stay excluded.
Byte9 is the header checksum, not a flags field.
"""
import struct


def metadata(packet, direction):
    if type(packet) is not bytes or len(packet) < 12 or direction not in ('send', 'receive'):
        raise ValueError('Complete validated frame and direction required')
    row = dict(direction=direction, bytes=len(packet), channel=int.from_bytes(packet[4:8], 'little'),
               linked=packet[8], header_checksum=packet[9], kind=packet[10])
    if packet[8] == 1 and len(packet) >= 20:
        row.update(transaction=packet[11], operation=list(struct.unpack_from('<HH', packet, 12)))
        if packet[10] == 1 and len(packet) >= 21:
            row.update(result=packet[16], declared_payload_bytes=int.from_bytes(packet[17:19], 'little'),
                       actual_payload_bytes=len(packet) - 21)
            if row['operation'] == [4664, 22] and row['result'] == 0 and len(packet) == 37 and row['declared_payload_bytes'] == 16:
                row['public_attempt_counters'] = list(struct.unpack('<4I', packet[19:-2]))
        elif packet[10] == 0:
            row['declared_payload_bytes'] = int.from_bytes(packet[16:18], 'little')
    elif packet[8] == 0:
        if packet[10] in (2, 0x14, 0x15) and len(packet) >= 17:
            row['controlled_channel'] = int.from_bytes(packet[11:15], 'little')
        elif packet[10] == 3 and len(packet) == 18:
            row.update(result=packet[11], controlled_channel=int.from_bytes(packet[12:16], 'little'))
    return row


def close_event(packet, channel):
    """Recognize an owned peer close; never silently retry or authenticate."""
    row = metadata(packet, 'receive')
    if row['linked'] != 0 or row.get('controlled_channel') != channel:
        return None
    if row['kind'] == 2 and len(packet) == 17:
        return 'peer_close_request'
    if row['kind'] == 3 and len(packet) == 18 and row['result'] == 0:
        return 'close_acknowledged'
    return None
