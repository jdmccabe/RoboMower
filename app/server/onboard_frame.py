"""Match onboard origins to a verified installation independently of area edits."""
import hashlib
import struct

from .map_locations import VERSION, serial_number


DOMAIN = b'RMLF1\0east-north-mm\0'
SCALE = 10_000_000


def frame_id(latitude_e7, longitude_e7):
    if (type(latitude_e7) is not int or type(longitude_e7) is not int
        or not -90 * SCALE <= latitude_e7 <= 90 * SCALE
        or not -180 * SCALE <= longitude_e7 <= 180 * SCALE):
        raise ValueError('A native latitude/longitude origin is required.')
    return hashlib.sha256(DOMAIN + struct.pack('<ii', latitude_e7, longitude_e7)).digest()[:16]


def verified_frame(snapshot, site, registration):
    if not site or not registration:
        return None
    mower = snapshot['mower']
    serial = serial_number(mower.get('serial_number'))
    site_hash = site.get('source_sha256')
    native = registration.get('native')
    calibration = registration.get('calibration')
    if (snapshot.get('source') != 'cloud' or serial is None or not site_hash
        or site.get('mower_id') != mower['id'] or registration.get('mower_id') != mower['id']
        or registration.get('map_sha256') != site_hash or registration.get('serial_number') != serial
        or not isinstance(native, dict) or not isinstance(calibration, dict)
        or native.get('serial_number') != serial or native.get('version') != VERSION
        or calibration.get('frame') != 'native_east_north_mm_matches_export'
        or calibration.get('geographic_verified') is not True):
        return None

    origin = native.get('origin')
    if not isinstance(origin, dict):
        return None
    scaled = []
    for axis, limit in (('latitude', 90), ('longitude', 180)):
        coordinate = origin.get(axis)
        if type(coordinate) not in (float, int) or not -limit <= coordinate <= limit:
            return None
        value = round(coordinate * SCALE)
        if value / SCALE != coordinate:
            return None
        scaled.append(value)
    return frame_id(*scaled)
