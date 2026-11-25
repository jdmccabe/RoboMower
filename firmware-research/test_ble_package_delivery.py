"""Fixed package-copy scope, no mower or network access."""
import unittest
import ble_package_delivery as delivery


class Files(unittest.TestCase):
    def test_exact_signed_payload_and_signature_are_renamed_without_content_change(self):
        spec=delivery.package.bundle('diagnostic',signed=True)
        files=delivery.temporary_files('0123456789abcdef')
        self.assertEqual([len(x) for x in files.values()],[266240,256])
        self.assertEqual(list(files.values()),list(spec['files'].values()))
        self.assertEqual(set(files),{'cxu-0123456789abcdef.bin','cxu-0123456789abcdef.sig'})

    def test_copy_provider_cannot_change_accepted_global_package_names(self):
        original=delivery.package.bundle('diagnostic',signed=True)
        contents=delivery.temporary_files('0123456789abcdef');module=delivery.template(contents)
        self.assertEqual(module.files(),contents)
        self.assertEqual(delivery.package.bundle('diagnostic',signed=True)['name'],original['name'])

    def test_invalid_copy_filename_is_rejected(self):
        for nonce in ('../firmware','X'*16,'0'*15):
            with self.assertRaises(RuntimeError):delivery.temporary_files(nonce)


if __name__=='__main__':unittest.main(verbosity=2)
