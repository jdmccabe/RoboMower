import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs
from automower import Client, ApiError, action_plan, height_plan, execute, parser, identifier, AUTH, API


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.attrs = {"capabilities": {"workAreas": True}, "settings": {}}
        def send(method, url, headers, body):
            self.calls.append((method, url, headers, body))
            if url.endswith('/token'):
                return 200, {"access_token": "test-token", "expires_in": 3600}
            if url.endswith('/revoke'):
                return 200, None
            if method == 'GET':
                return 200, {"data": {"id": "mower-1", "attributes": self.attrs}}
            return 202, None
        self.client = Client("test-key", "test-secret", send)
        self.sleep = patch('automower.time.sleep').start()
        self.addCleanup(patch.stopall)

    def test_token_reused_and_headers(self):
        self.client.mower('mower-1')
        self.client.mower('mower-1')
        self.assertEqual(sum(c[1] == AUTH + '/token' for c in self.calls), 1)
        form = parse_qs(self.calls[0][3].decode())
        self.assertEqual(form['grant_type'], ['client_credentials'])
        self.assertEqual(self.calls[-1][2]['Authorization-Provider'], 'husqvarna')
        self.assertEqual(self.calls[-1][2]['X-Api-Key'], 'test-key')

    def test_expired_token_renewed(self):
        self.client.login()
        self.client.expires = 0
        self.client.login()
        self.assertEqual(len(self.calls), 2)

    def test_revoke_clears_token(self):
        self.client.login()
        self.client.close()
        self.assertIsNone(self.client.token)
        self.assertEqual(self.calls[-1][1], AUTH + '/revoke')

    def test_preview_makes_no_network_requests(self):
        result = execute(parser().parse_args(['action', 'mower-1', 'Start', '--minutes', '60']), self.client)
        self.assertTrue(result['preview_only'])
        self.assertEqual(self.calls, [])

    def test_area_height_format_and_verification(self):
        result = self.client.apply(height_plan('mower-1', 55, 123))
        self.assertEqual(result['http_status'], 202)
        method, url, _, body = self.calls[-1]
        self.assertEqual(method, 'PATCH')
        self.assertEqual(url, API + '/mowers/mower-1/workAreas/123')
        self.assertEqual(json.loads(body)['data'], {'type': 'workArea', 'id': 123, 'attributes': {'cuttingHeight': 55}})
        self.assertEqual(self.calls[-2][0], 'GET')

    def test_unsupported_capability_prevents_write(self):
        self.attrs['capabilities'] = {}
        with self.assertRaises(ApiError):
            self.client.apply(height_plan('mower-1', 50, 123))
        self.assertFalse(any(c[0] == 'PATCH' for c in self.calls))

    def test_global_height_rejected_for_work_area_mower(self):
        with self.assertRaises(ApiError):
            self.client.apply(height_plan('mower-1', 6))
        self.assertFalse(any(c[1].endswith('/settings') for c in self.calls))

    def test_bad_values_and_paths(self):
        for value in (0, 65001, None, True):
            with self.assertRaises(ValueError):
                action_plan('mower-1', 'Start', value)
        for value in (-1, 101):
            with self.assertRaises(ValueError):
                height_plan('mower-1', value, 123)
        for value in ('../mowers', 'id?x=y', 'https://elsewhere'):
            with self.assertRaises(ValueError):
                identifier(value)

    def test_failed_write_is_not_retried(self):
        original = self.client.send
        def fail(method, url, headers, body):
            if url.endswith('/actions'):
                self.calls.append((method, url, headers, body))
                raise ApiError('Network failure')
            return original(method, url, headers, body)
        self.client.send = fail
        with self.assertRaises(ApiError):
            self.client.apply(action_plan('mower-1', 'Pause'))
        self.assertEqual(sum(c[1].endswith('/actions') for c in self.calls), 1)


if __name__ == '__main__':
    unittest.main()
