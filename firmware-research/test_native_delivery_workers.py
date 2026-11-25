"""Exact unsigned native-delivery pair: ARM worker/loader plus app dispatch.

Requires explicit private artifacts. All flash, SPI, OS, filesystem and radio
boundaries are modeled. No signature, commissioning or hardware is attempted.
"""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import prepare_native_delivery as prepare
from app.server.collector_link import DataLink, deliver
from app.server.collector_listener import image_matches_profile
from app.server.collector_store import CollectorProfile, CollectorStore
from app.server.test_collector_delivery import MID, native_file
from app.server.test_collector_link import NativePeer
from onboard_logger.native_delivery_bridge_vm import BridgeVM
import test_native_staged_loader as native_loader

BUILD, PACKAGES = os.environ.get('NATIVE_DELIVERY_BUILD'), os.environ.get('NATIVE_DELIVERY_PACKAGES')


def sealed(mode):
    if mode not in ('diagnostic', 'restore'):
        raise ValueError('Only the fixed install/restore pair is supported')
    root = Path(PACKAGES).resolve()
    assert root.is_relative_to((ROOT / 'private').resolve())
    manifest = json.loads((root / 'manifest.json').read_bytes())
    for name, digest in manifest['source_sha256'].items():
        assert sha256((ROOT.parent / name).read_bytes()).hexdigest() == digest, name
    directory = root / mode
    metadata = manifest['packages'][mode]
    raw = (directory / metadata['payload_filename']).read_bytes()
    before, target = ((directory / name).read_bytes() for name in ('expected-before.bin', 'target-full.bin'))
    assert len(raw) == 266240 and sha256(raw).hexdigest() == metadata['sha256']
    assert sha256(before).hexdigest() == metadata['expected_before_sha256']
    assert sha256(target).hexdigest() == metadata['target_sha256']
    assert raw[0x1000:] == b''.join(target[offset:offset+0x20000] for _, offset in prepare.SECTORS)
    return raw, metadata, before, target


def isolated(name):
    spec = importlib.util.spec_from_file_location('_delivery_' + name, ROOT / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


flash = isolated('test_collector_read_workers')
flash.package = SimpleNamespace(build=sealed, SECTORS=prepare.SECTORS)
flash.BASE = prepare.BASELINE.read_bytes()
parent = flash.CollectorFlashVM


class DeliveryFlashVM(parent):
    def __init__(self, payload, image=None, **options):
        super().__init__(payload, flash.BASE if image is None else image, **options)


flash.CollectorFlashVM = DeliveryFlashVM


@unittest.skipUnless(BUILD and PACKAGES, 'Set exact NATIVE_DELIVERY_BUILD and NATIVE_DELIVERY_PACKAGES paths')
class NativeDeliveryWorkerTests(flash.CollectorWorkerTests):
    def test_restore_returns_the_exact_installed_baseline(self):
        vm = DeliveryFlashVM(self.restore, self.target)
        self.assertEqual(vm.run(), 'reset')
        self.assertEqual(vm.erases, [0x20000, 0x1E0000])
        self.assertEqual(sha256(bytes(vm.cpu.mem_read(flash.FLASH, 0x200000))).hexdigest(), prepare.BASE_SHA)


loader = isolated('test_stock_wifi_service_loader')
loader.package = flash.package


@unittest.skipUnless(BUILD and PACKAGES, 'Set exact NATIVE_DELIVERY_BUILD and NATIVE_DELIVERY_PACKAGES paths')
class NativeDeliveryLoaderTests(loader.StockWifiLoaderTests):
    def test_archived_native_boot_code_is_identical_to_current_and_target(self):
        _, _, before, target = sealed('diagnostic')
        self.assertTrue(native_loader.IMAGE[:0x20000] == before[:0x20000] == target[:0x20000])


@unittest.skipUnless(BUILD and PACKAGES, 'Set exact NATIVE_DELIVERY_BUILD and NATIVE_DELIVERY_PACKAGES paths')
class NativeDeliveryImageTests(unittest.TestCase):
    def test_real_dispatch_records_footer_and_complete_candidate_rebuild_match(self):
        _, _, before, target = sealed('diagnostic')
        magic, version, serial, device, key, crc = struct.unpack_from('<III16s32sI', target, 0x1F0400)
        self.assertEqual((magic, version), (0x31444D52, 1))
        profile = SimpleNamespace(transport='native-file', serial=serial, device=device, secret=key)
        self.assertEqual(sha256(prepare.candidate(before, profile, BUILD)).hexdigest(), sha256(target).hexdigest())
        image_matches_profile(target, profile)
        self.assertEqual(target[0x24EB0:0x24EB4], struct.pack('<HH', 4826, 4))
        self.assertEqual(target[0x24EBC:0x24EC0], struct.pack('<HH', 4826, 5))
        self.assertEqual(before[0x24EB8:0x24EBC], target[0x24EB8:0x24EBC])
        self.assertEqual(before[0x24EC4:0x24EC8], target[0x24EC4:0x24EC8])
        self.assertEqual(before[0x2AD84:0x2AD9C], target[0x2AD84:0x2AD9C])

    def test_full_candidate_dispatches_plain_log_files_into_the_pc_inbox(self):
        _, _, _, image = sealed('diagnostic')
        _, _, serial, device, key, _ = struct.unpack_from('<III16s32sI', image, 0x1F0400)
        files = {12: native_file(), 13: native_file(range(12,24)), 14: native_file(range(24,36))}
        vm = BridgeVM(BUILD, files, device, key, serial, candidate_image=image)
        def rpc(operation, arguments):
            return vm.request('rmld_rpc_get' if operation == (4826, 4) else 'rmld_rpc_ack', arguments)
        peer = NativePeer(image, rpc)
        peer.serial = serial
        with tempfile.TemporaryDirectory(dir=ROOT / 'private/native-delivery-20261121') as folder:
            inbox = CollectorStore(Path(folder) / 'received.sqlite3')
            profiles = {device: CollectorProfile(MID, serial, key)}
            result = deliver(DataLink(peer), serial, image, inbox, profiles)
            self.assertEqual(result, dict(files=2, new_files=2, new_samples=24, duplicate_files=0, empty=True))
            self.assertEqual(inbox.boot_window(MID, serial)[0][0]['samples'], 24)
        self.assertEqual((vm.allocations, vm.timers), (1, 1))
        self.assertFalse(vm.handles)
        self.assertEqual(vm.files, files)


if __name__ == '__main__':
    unittest.main()
