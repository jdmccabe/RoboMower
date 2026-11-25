"""Local form submission, replay and drift checks without hardware."""
from hashlib import sha256
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import native_delivery_form as update


class FormTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.private = Path(self.temp.name)
        self.item = dict(release_sha256='a'*64, before_sha256='b'*64, after_sha256='c'*64)
        self.overrides = [patch.object(update, 'PRIVATE', self.private),
                          patch.object(update.install.package, 'bundle', return_value=self.item)]
        for override in self.overrides: override.start()
        self.run = self.private / 'forms/session-01'
        update.prepare(self.run, 'diagnostic')

    def tearDown(self):
        for override in reversed(self.overrides): override.stop()
        self.temp.cleanup()

    def test_target_binds_release_source_and_unused_execution_directory(self):
        document, execution = update.target(self.run)
        self.assertEqual(document['release_sha256'], self.item['release_sha256'])
        path = self.run / 'target.json'
        before = path.read_bytes()
        changed = json.loads(before); changed['helper_sha256'] = '0'*64
        path.write_text(json.dumps(changed))
        with self.assertRaises(RuntimeError): update.target(self.run)
        path.write_bytes(before)
        execution.mkdir(parents=True)
        with self.assertRaises(RuntimeError): update.target(self.run)
        with self.assertRaises(RuntimeError): update.prepare(self.run, 'diagnostic')

    def test_masked_form_submits_once_and_rejects_wrong_host_or_token(self):
        form = update.form
        old_state = dict(form.STATE)
        original_execute, original_run, original_file = form.execute, update.RUN, form.STATE_FILE
        completed, seen = threading.Event(), []
        def submit(pin):
            seen.append(pin)
            completed.set()
        form.STATE.clear(); form.STATE.update(phase='awaiting_local_input')
        form.STATE_FILE, form.execute, update.RUN = self.run/'form-state.json', submit, self.run
        server = update.ThreadingHTTPServer(('127.0.0.1', 0), update.Handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
        route = '/' + form.TOKEN
        def request(method, path, body=None, headers=None):
            conn.request(method, path, body=body, headers=headers or {})
            result = conn.getresponse()
            return result.status, result.read().decode(), result.getheader('Cache-Control')
        try:
            status, page, cache = request('GET', route)
            self.assertEqual((status, cache), (200,'no-store'))
            self.assertIn('type="password"', page)
            self.assertIn('Install onboard log delivery', page)
            self.assertNotIn('1234', page)
            self.assertEqual(request('GET',route,headers={'Host':'evil.example'})[0],404)
            self.assertEqual(request('GET','/wrong')[0],404)
            headers = {'Content-Type':'application/x-www-form-urlencoded'}
            self.assertEqual(request('POST',route,urlencode(dict(pin='1234',csrf='wrong')),headers)[0],403)
            body = urlencode(dict(pin='1234',csrf=form.FORM_TOKEN))
            self.assertEqual(request('POST',route,body,headers)[0],202)
            self.assertTrue(completed.wait(2))
            self.assertEqual(request('POST',route,body,headers)[0],409)
            self.assertEqual(seen,['1234'])
            self.assertNotIn('1234', form.STATE_FILE.read_text())
        finally:
            conn.close(); server.shutdown(); server.server_close(); thread.join()
            form.STATE.clear(); form.STATE.update(old_state)
            form.execute, update.RUN, form.STATE_FILE = original_execute, original_run, original_file


if __name__ == '__main__':
    unittest.main()
