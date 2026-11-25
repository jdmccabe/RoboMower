from copy import deepcopy
import unittest

import logging_tls_execute as h


class Admission(unittest.TestCase):
    def receipt(self):
        image = h.install.workers.before.read_bytes()
        return dict(status='EXACT_SIGNED_PAIR_NATIVE_HASH_VERIFIED_NOT_STAGED', all_four_native_hashes_verified=True,
            public_logout_verified=True, close_verified=True,
            files=[dict(name=name, bytes=len(raw), sha256=h.sha256(raw).hexdigest(), verification='fresh_native_file_sha256')
                   for name, raw in h.delivery.FILES.items()],
            blocks=[dict(offset=offset, sha256=h.sha256(image[offset:offset + 0x4000]).hexdigest())
                    for offset in range(0, len(image), 0x4000)])

    def test_exact_new_receipt_admitted_without_relabeling_the_failed_upload(self):
        h.admit_delivery(self.receipt())
        failed = self.receipt()
        failed['status'] = 'DELIVERY_STOPPED_NOT_STAGED_NO_RETRY'
        with self.assertRaises(RuntimeError): h.admit_delivery(failed)

    def test_cleanup_file_digest_name_and_current_image_are_all_required(self):
        good = self.receipt()
        for mode in ('close', 'logout', 'digest', 'name', 'bytes', 'image', 'missing'):
            broken = deepcopy(good)
            if mode == 'close': broken['close_verified'] = False
            if mode == 'logout': broken['public_logout_verified'] = False
            if mode == 'digest': broken['files'][0]['sha256'] = '0' * 64
            if mode == 'name': broken['files'][0]['name'] = broken['files'][1]['name']
            if mode == 'bytes': broken['files'][0]['bytes'] -= 1
            if mode == 'image': broken['blocks'][0]['sha256'] = '0' * 64
            if mode == 'missing': broken['files'].pop()
            with self.assertRaises(RuntimeError): h.admit_delivery(broken)


if __name__ == '__main__':
    unittest.main()
