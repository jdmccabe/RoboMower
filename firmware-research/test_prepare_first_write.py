"""Independent golden-image and corruption gates for the fixed experiment."""
import json
from pathlib import Path
import struct
import tempfile
import unittest

import prepare_first_write as subject

SOURCE = Path(__file__).parent / "private/reset-recovery-20261023/post-reset-flash-attempt-01.bin"
TEMP_ROOT = (Path(__file__).parent / "private/first-write-test-20261023/unit-temp").resolve()


class PatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        cls.original = SOURCE.read_bytes()
        cls.candidate = subject.build_candidate(cls.original)

    def test_exact_three_golden_changes(self):
        changes = [(i + 0x08000000, a, b) for i, (a, b) in enumerate(zip(self.original, self.candidate)) if a != b]
        self.assertEqual(changes, [(0x08040157, 0x63, 0x43), (0x081FFF08, 0xEC, 0xCC), (0x081FFF0C, 0xD8, 0xB8)])
        self.assertEqual(self.candidate[0x40150:0x40159], b"Random.C\0")

    def test_independent_checksum_values(self):
        self.assertEqual(struct.unpack_from("<4I", self.candidate, 0x1FFF00), (1, 1634686, 171842764, 696))
        self.assertEqual(sum(self.candidate[131072:1765758]), 171842764)
        self.assertEqual(sum(self.candidate[2096896:2096908]), 696)

    def test_boot_and_all_non_test_regions_preserved(self):
        self.assertEqual(self.original[:0x40000], self.candidate[:0x40000])
        self.assertEqual(self.original[0x60000:0x1E0000], self.candidate[0x60000:0x1E0000])

    def test_wrong_original_rejected(self):
        altered = bytearray(self.original); altered[0x20000] ^= 1
        with self.assertRaises(ValueError): subject.build_candidate(altered)

    def test_truncated_original_rejected(self):
        with self.assertRaises(ValueError): subject.build_candidate(self.original[:-1])

    def test_corruption_of_candidate_rejected(self):
        for offset in [0, 0x400F8, 0x40157, 0x1FFF08, 0x1FFF0C, 0x1FFFFF]:
            with self.subTest(offset=offset):
                altered = bytearray(self.candidate); altered[offset] ^= 1
                with self.assertRaises(ValueError): subject.validate_pair(self.original, altered)

    def test_bundle_and_pinned_sectors(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as temp:
            self.assertEqual(Path(temp).resolve().parent, TEMP_ROOT)
            dest = Path(temp) / "bundle"
            subject.prepare(SOURCE, dest)
            self.assertEqual((dest / "original-sector-06.bin").read_bytes(), self.original[0x40000:0x60000])
            self.assertEqual((dest / "candidate-sector-23.bin").read_bytes(), self.candidate[0x1E0000:])
            subject.verify_bundle(dest)
            with self.assertRaises(FileExistsError): subject.prepare(SOURCE, dest)

    def test_tampered_sector_rejected_even_with_edited_manifest(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as temp:
            self.assertEqual(Path(temp).resolve().parent, TEMP_ROOT)
            dest = Path(temp) / "bundle"; subject.prepare(SOURCE, dest)
            data = bytearray((dest / "candidate-sector-06.bin").read_bytes()); data[0] ^= 1
            (dest / "candidate-sector-06.bin").write_bytes(data)
            manifest = json.loads((dest / "artifact-manifest.json").read_text())
            manifest["files"]["candidate-sector-06.bin"]["sha256"] = subject.digest(data)
            (dest / "artifact-manifest.json").write_text(json.dumps(manifest))
            with self.assertRaises(ValueError): subject.verify_bundle(dest)


if __name__ == "__main__": unittest.main()
