"""Observed acknowledgements keep the unchanged exact-file/cleanup algorithm."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

import fota_flag_delivery_after_cleanup as tool

spec=importlib.util.spec_from_file_location('_fota_flag_delivery_files',Path(__file__).with_name('test_owner_inert_upload.py'))
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.contents=tool.host.adapter().bundle('diagnostic',signed=True)['files']
        fixture.PAYLOAD_NAME,fixture.SIGNATURE_NAME=tuple(self.contents)

    def test_exact_bytes_readback_closure_capacity_and_ack_observed(self):
        fs,report=fixture.Files(),{}
        tool.template(self.contents).upload(fs.rpc,self.contents,report,lambda:None,verify_readback=True)
        self.assertEqual({n:bytes(v) for n,v in fs.files.items()},self.contents)
        self.assertTrue(all(x['verified'] and x['closed'] for x in report['files']))
        self.assertEqual(report['maximum_write_payload'],2018)
        self.assertEqual(report['volume_before']['free_blocks'],360)
        self.assertEqual(report['last_write_ack']['result'],0)
        self.assertFalse(report['installer_staged'] or report['reset_requested'])

    def test_short_write_evidence_is_preserved_and_never_retried(self):
        fs,report=fixture.Files('short-write'),{}
        with self.assertRaisesRegex(RuntimeError,'no retry'):
            tool.template(self.contents).upload(fs.rpc,self.contents,report,lambda:None,verify_readback=True)
        self.assertEqual(fs.writes,1)
        self.assertEqual(report['last_write_ack']['expected_written'],1800)
        self.assertEqual(report['last_write_ack']['reply_hex'],(1799).to_bytes(4,'little').hex())
        self.assertTrue(report['failure_files_removed_verified'])
        self.assertEqual(fs.files,{})

    def test_only_deadline_is_extended_and_offline_has_no_lease(self):
        runner=tool.adapter()
        self.assertEqual(runner.file_job.__code__.co_consts.count(600),1)
        self.assertNotIn(240,runner.file_job.__code__.co_consts)
        self.assertEqual(runner.SPECS,tool.host.SPECS)
        with patch.object(tool.host,'NativeOperationGate',side_effect=AssertionError('No hardware')):
            self.assertEqual(tool.main([]),0)


if __name__=='__main__':unittest.main(verbosity=2)
