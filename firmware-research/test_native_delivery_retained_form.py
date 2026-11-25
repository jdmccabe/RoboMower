"""One-use retained form binds the accepted files and exact helper sources."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_delivery_retained_form as form


class FormTests(unittest.TestCase):
    @unittest.skipUnless((form.PRIVATE/'pc-flow-qualification-01/result.json').is_file(),
                         'Exact private release qualification is unavailable.')
    def test_actual_windows_qualification_and_live_transfer_receipt_bind_offline(self):
        selected = form.document('diagnostic')
        self.assertEqual(selected['before_sha256'],form.install.owner.IMAGE_SHA)
        self.assertEqual(len(selected['transfer_receipt_sha256']),64)

    def test_exact_target_is_one_use_and_does_not_contain_a_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            private = Path(directory)
            selected = dict(mode='diagnostic',helper_sha256='fixed',transfer_receipt_sha256='verified')
            run = private/'retained-forms/cycle-01'
            with patch.object(form,'PRIVATE',private),patch.object(form,'document',return_value=selected):
                self.assertEqual(form.prepare(run,'diagnostic'),selected)
                self.assertNotIn('pin',(run/'target.json').read_text().lower())
                _,execution = form.target(run)
                execution.mkdir(parents=True)
                with self.assertRaises(RuntimeError): form.target(run)

    def test_changed_source_or_unapproved_directory_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            private = Path(directory); run = private/'retained-forms/cycle-01'
            selected = dict(mode='diagnostic',helper_sha256='fixed')
            with patch.object(form,'PRIVATE',private),patch.object(form,'document',return_value=selected):
                form.prepare(run,'diagnostic')
                with self.assertRaises(RuntimeError): form.prepare(private/'outside','diagnostic')
            with patch.object(form,'PRIVATE',private),patch.object(form,'document',return_value=dict(selected,helper_sha256='changed')):
                with self.assertRaises(RuntimeError): form.target(run)


if __name__ == '__main__': unittest.main()
