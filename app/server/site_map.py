"""Bounded, read-only EPOS export download and data-only SVG conversion."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener
import xml.etree.ElementTree as ET

from .service_imports import API, NoRedirect, identifier

MAX_BYTES = 4 * 1024 * 1024
MAX_POINTS = 200_000
NUMBER = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z')


class MapError(RuntimeError):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def point_list(text):
    parts = [p for p in re.split(r'[\s,]+', text.strip()) if p]
    if len(parts) % 2 or not parts or len(parts) > MAX_POINTS * 2:
        raise MapError('The EPOS export contains an invalid or oversized point list.')
    if any(not NUMBER.fullmatch(p) for p in parts):
        raise MapError('The EPOS export contains invalid coordinates.')
    values = [float(p) for p in parts]
    if any(not math.isfinite(v) or abs(v) > 1e10 for v in values):
        raise MapError('The EPOS export contains coordinates outside the supported range.')
    return [values[i:i+2] for i in range(0, len(values), 2)]


def kind_for(tag, fill, stroke):
    paint = (fill if tag == 'polygon' else stroke).strip().lower().replace(' ', '')
    if tag == 'polygon':
        if paint in ('green', '#008000', 'rgb(0,128,0)'):
            return 'work_area'
        if paint in ('red', '#ff0000', 'rgb(255,0,0)'):
            return 'stay_out'
        return 'other_boundary'
    return 'transport_path' if paint in ('blue', '#0000ff', 'rgb(0,0,255)') else 'connection'


def parse_site_map(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise MapError('The EPOS export is empty or exceeds the 4 MiB limit.')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise MapError('The EPOS export is not supported UTF-8 SVG.') from None
    if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
        raise MapError('The EPOS export contains unsupported XML declarations.')
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise MapError('The cloud returned an unreadable EPOS SVG.') from None
    short = lambda tag: tag.split('}')[-1]
    if short(root.tag) != 'svg':
        raise MapError('The cloud response is not an EPOS SVG map.')

    features, point_count, node_count = [], 0, 0

    def visit(element, depth=0):
        nonlocal point_count, node_count
        node_count += 1
        if node_count > 20_000 or depth > 64:
            raise MapError('The EPOS export contains too many objects.')
        tag = short(element.tag)
        if tag in ('title', 'desc', 'metadata'):
            return
        if tag in ('svg', 'g'):
            if element.get('transform'):
                raise MapError('This EPOS export uses unsupported transforms; no partial map was imported.')
            for child in element:
                visit(child, depth+1)
            return
        if tag not in ('polygon', 'polyline') or element.get('transform'):
            raise MapError('This EPOS export contains unsupported geometry; no partial map was imported.')
        points = point_list(element.get('points', ''))
        if len(points) < (3 if tag == 'polygon' else 2):
            raise MapError('The EPOS export contains a boundary or route with too few points.')
        point_count += len(points)
        if point_count > MAX_POINTS:
            raise MapError('The EPOS export exceeds the supported point count.')
        label = element.get('title', '').strip()
        if not label:
            label = next((c.text.strip() for c in element if short(c.tag) == 'title' and c.text), '')
        features.append({
            'id': f'object-{len(features)}', 'source_id': element.get('id', '')[:256],
            'label': label[:512], 'shape': tag,
            'kind': kind_for(tag, element.get('fill', ''), element.get('stroke', '')),
            'points': points,
        })

    visit(root)
    if not features:
        raise MapError('The EPOS export contains no supported map objects.')
    points = [point for f in features for point in f['points']]
    bounds = [min(p[0] for p in points), min(p[1] for p in points),
              max(p[0] for p in points), max(p[1] for p in points)]
    return {'features': features, 'bounds': bounds,
            'counts': dict(Counter(f['kind'] for f in features)),
            'geometry_count': len(features), 'point_count': point_count,
            'coordinate_frame': 'vendor_svg', 'orientation': 'as_exported',
            'note': 'Original SVG coordinates are retained. This is not a GNSS or cutting trace.'}


def download_site_map(client, mower_id, opener=None):
    client.login()
    time.sleep(max(0, 1 - (time.monotonic() - client.last_request)))
    client.last_request = time.monotonic()
    request = Request(API + '/mowers/' + identifier(mower_id) + '/maps/site', headers={
        'Authorization': 'Bearer ' + client.token, 'X-Api-Key': client.key,
        'Authorization-Provider': 'husqvarna', 'Accept': 'image/svg+xml,application/octet-stream',
    }, method='GET')
    try:
        with (opener or build_opener(NoRedirect())).open(request, timeout=30) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as exc:
        raise MapError(f'EPOS map download returned HTTP {exc.code}. Check that this account has access to the site map.') from None
    except (URLError, TimeoutError, OSError):
        raise MapError('EPOS map download failed. Check the connection before trying again.') from None
    return raw


class MapCache:
    def __init__(self, root):
        self.root = Path(root)

    def directory(self, mower_id):
        return self.root / hashlib.sha256(mower_id.encode()).hexdigest()

    def read(self, mower_id):
        path = self.directory(mower_id) / 'latest.json'
        if not path.exists():
            return None
        if path.stat().st_size > MAX_BYTES * 8:
            raise MapError('The saved map cache is invalid; download it again.')
        try:
            result = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raise MapError('The saved map cache is unreadable; download it again.') from None
        if not isinstance(result, dict) or result.get('mower_id') != mower_id:
            raise MapError('The saved map does not belong to the selected mower.')
        return result

    def save(self, mower_id, raw, profile_context=None):
        # Validate the entire export before replacing any accepted map.
        result = parse_site_map(raw)
        now = datetime.now(timezone.utc)
        source_name = now.strftime('site-%Y%m%dT%H%M%S%fZ.svg')
        result.update(status='ready', source='husqvarna_epos_site_export', mower_id=mower_id,
                      downloaded_at=now.isoformat(), source_sha256=hashlib.sha256(raw).hexdigest(),
                      source_file=source_name)
        if profile_context:
            result['profile_context']=profile_context
        directory = self.directory(mower_id)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / source_name).write_bytes(raw)
        temp = directory / 'latest.json.tmp'
        temp.write_text(json.dumps(result, separators=(',', ':')), encoding='utf-8')
        temp.replace(directory / 'latest.json')
        return result
