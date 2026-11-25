from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from .site_map import MapCache, MapError, download_site_map, parse_site_map, MAX_BYTES

SVG = b'''<svg xmlns="http://www.w3.org/2000/svg">
<polygon id="a" title="Main &amp; side" fill="green" points="-10,0 10,0 10,10 -10,10"/>
<polygon title="Tree" fill="red" points="0,1 1,1 1,2"/>
<polyline title="To orchard" stroke="blue" points="10,10 15,12 20,11"/>
<polyline stroke="yellow" points="-20,-5 -10,0"/>
<polygon title="Unknown boundary" fill="purple" points="22,0 24,0 23,1"/>
</svg>'''


class SiteMapTests(unittest.TestCase):
    def test_retains_all_boundaries_exclusions_and_routes_without_coordinate_changes(self):
        m = parse_site_map(SVG)
        self.assertEqual(m['geometry_count'], 5)
        self.assertEqual(m['point_count'], 15)
        self.assertEqual(m['bounds'], [-20.0, -5.0, 24.0, 12.0])
        self.assertEqual(m['features'][0]['label'], 'Main & side')
        self.assertEqual(m['features'][0]['points'][0], [-10.0, 0.0])
        self.assertEqual(m['counts'], {'work_area':1, 'stay_out':1, 'transport_path':1, 'connection':1, 'other_boundary':1})

    def test_accepts_svg_point_separators_exponents_and_grouping(self):
        m = parse_site_map(b'<svg><g><polygon fill="#008000" points="0,0,1e1,0,10,10"/></g></svg>')
        self.assertEqual(m['features'][0]['points'], [[0.0,0.0],[10.0,0.0],[10.0,10.0]])

    def test_rejects_partial_import_of_unsupported_or_active_svg(self):
        for element in (b'<path d="M0 0L1 1"/>', b'<script>alert(1)</script>', b'<image href="https://example.invalid/a"/>', b'<g transform="translate(1,2)"/>'):
            with self.assertRaises(MapError):
                parse_site_map(SVG.replace(b'</svg>', element + b'</svg>'))
        for payload in (b'<!DOCTYPE svg [<!ENTITY x "hello">]><svg/>', b'<html/>', b'<svg/>', b'x'*(MAX_BYTES+1)):
            with self.assertRaises(MapError): parse_site_map(payload)

    def test_does_not_forward_svg_event_attributes_or_markup(self):
        m = parse_site_map(b'<svg onload="steal()"><polygon onmouseover="steal()" fill="green" points="0,0 1,0 1,1" title="&lt;b&gt;Text&lt;/b&gt;"/></svg>')
        self.assertNotIn('onload', str(m))
        self.assertNotIn('onmouseover', str(m))
        self.assertEqual(m['features'][0]['label'], '<b>Text</b>')  # rendered as React text

    def test_rejects_malformed_nonfinite_and_degenerate_geometry(self):
        for points in (b'0,0 1', b'NaN,0 1,1 2,2', b'0,0 1e999,1 2,2', b'0,0 1,1', b'url(x),0 1,1 2,2'):
            with self.assertRaises(MapError):
                parse_site_map(b'<svg><polygon points="'+points+b'"/></svg>')

    def test_cache_keeps_last_good_map_on_failure_and_separates_mowers(self):
        root = Path(__file__).resolve().parents[1] / 'private' / 'test-workspaces'
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as temp:
            self.assertTrue(Path(temp).resolve().is_relative_to(root.resolve()))
            cache = MapCache(temp)
            first = cache.save('mower-one', SVG)
            with self.assertRaises(MapError): cache.save('mower-one', b'<html/>')
            self.assertEqual(cache.read('mower-one')['source_sha256'], first['source_sha256'])
            self.assertIsNone(cache.read('mower-two'))

    def test_download_uses_one_fixed_get_and_bounded_read(self):
        class Client:
            token, key, last_request = 'test-token', 'test-key', 0
            def login(self): pass
        class Opener:
            def open(self, request, timeout):
                self.request, self.timeout = request, timeout
                return BytesIO(SVG)
        opener = Opener()
        with patch('app.server.site_map.time.sleep'):
            self.assertEqual(download_site_map(Client(), 'mower-one', opener), SVG)
        self.assertEqual(opener.request.get_method(), 'GET')
        self.assertTrue(opener.request.full_url.endswith('/mowers/mower-one/maps/site'))
        self.assertEqual(opener.timeout, 30)
        with self.assertRaises(ValueError): download_site_map(Client(), '../other', opener)


if __name__ == '__main__':
    unittest.main()
