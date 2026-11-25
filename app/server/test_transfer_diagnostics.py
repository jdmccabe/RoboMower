"""Failure details expose bounded numbers and never change job decisions."""
from copy import deepcopy
import json
import unittest
from .transfer_diagnostics import public_transfer_diagnostics as public


def report():
    return {'pin':'0427','challenge':'private challenge','transfer_diagnostics':{
        'storage':{'total':14000000,'used':10000000,'blocks':448,'free_blocks':5,
                   'allocated_pages':20000,'deleted_pages':7000,'retval':0,'private':'secret'},
        'write_limit':{'native_bytes':2018,'used_bytes':1800},
        'last_write':{'name':'private path','offset':160200,'requested_bytes':1800,'response_received':True,
                      'native_result':0,'reply_bytes':4,'returned_length':1799,'acknowledged':False,
                      'packet':'private packet'},'auth':'private key'}}


class DiagnosticsTests(unittest.TestCase):
    def test_only_numeric_allowlist_survives(self):
        result=public(report())
        self.assertEqual(result['last_write']['returned_length'],1799)
        self.assertEqual(result['storage']['free_blocks'],5)
        for secret in ('0427','private','secret','challenge','packet','name','auth'):
            self.assertNotIn(secret,json.dumps(result))

    def test_lost_reply_retains_none_instead_of_zero_or_success(self):
        row=report();row['transfer_diagnostics']['last_write'].update(response_received=False,
            native_result=None,reply_bytes=None,returned_length=None)
        result=public(row)['last_write']
        self.assertFalse(result['acknowledged']);self.assertIsNone(result['native_result'])

    def test_invalid_types_and_inconsistent_write_outcomes_are_omitted(self):
        for change in ({'offset':True},{'offset':-1},{'requested_bytes':1801},{'requested_bytes':0},
                       {'native_result':256},{'reply_bytes':4,'returned_length':None},
                       {'response_received':False},{'acknowledged':True},{'returned_length':'1799'}):
            raw=deepcopy(report());raw['transfer_diagnostics']['last_write'].update(change)
            with self.subTest(change=change):self.assertNotIn('last_write',public(raw))
        self.assertIsNone(public({'transfer_diagnostics':'untrusted'}));self.assertIsNone(public(None))

    def test_invalid_capacity_and_mismatched_write_limit_are_not_presented(self):
        for change in ({'used':14000001},{'free_blocks':449},{'retval':1},{'blocks':False}):
            raw=report();raw['transfer_diagnostics']['storage'].update(change)
            self.assertNotIn('storage',public(raw))
        raw=report();raw['transfer_diagnostics']['write_limit']['used_bytes']=2018
        self.assertNotIn('write_limit',public(raw))
