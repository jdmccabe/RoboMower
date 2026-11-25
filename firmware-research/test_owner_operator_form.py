"""Loopback owner PIN form is masked, authenticated and one-use."""
import http.client
from http.server import ThreadingHTTPServer
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import owner_operator_pin_form as owner


class FormTests(unittest.TestCase):
    def setUp(self):
        self.calls=[];self.submitted=threading.Event()
        def submit(pin):self.calls.append(pin);self.submitted.set()
        for name,value in (('STATE',{'phase':'awaiting_local_input'}),('save_state',lambda:None),('execute',submit)):
            changed=patch.object(owner.form,name,value);changed.start();self.addCleanup(changed.stop)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),owner.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)

    def request(self,method,fields=None,*,host=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        try:
            headers={'Content-Type':'application/x-www-form-urlencoded'}
            if host:headers['Host']=host
            connection.request(method,'/'+owner.form.TOKEN,body=urlencode(fields) if fields is not None else None,headers=headers)
            response=connection.getresponse();return response.status,response.read().decode()
        finally:connection.close()

    def test_masked_form_and_duplicate_submission(self):
        status,body=self.request('GET')
        self.assertEqual(status,200);self.assertIn('type="password"',body);self.assertIn('autocomplete="off"',body)
        fields={'pin':'1234','csrf':owner.form.FORM_TOKEN}
        self.assertEqual(self.request('POST',fields)[0],202);self.assertTrue(self.submitted.wait(2))
        self.assertEqual(self.request('POST',fields)[0],409);self.assertEqual(len(self.calls),1)
        self.assertEqual(self.request('GET')[0],200);self.assertNotIn('type="password"',self.request('GET')[1])
        self.assertNotIn('1234',str(owner.form.STATE))

    def test_invalid_host_token_pin_and_extra_fields_do_not_submit(self):
        valid={'pin':'1234','csrf':owner.form.FORM_TOKEN}
        self.assertEqual(self.request('POST',valid,host='attacker.invalid')[0],403)
        self.assertEqual(self.request('POST',{**valid,'csrf':'wrong'})[0],403)
        self.assertEqual(self.request('POST',{**valid,'pin':'123'})[0],400)
        self.assertEqual(self.request('POST',{**valid,'extra':'wrong'})[0],403)
        self.assertEqual(self.calls,[])
