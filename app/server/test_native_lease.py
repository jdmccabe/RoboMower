"""Native operation ownership spans threads, server instances and worker processes."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import Mock

from .native_lease import NativeFileMutex,NativeOperationGate

ROOT=Path(__file__).resolve().parents[2]


class Jobs:
    active=False
    def busy(self):return self.active


class NativeLeaseTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(dir=ROOT/'app/private/test-workspaces');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.path=self.root/'native.lock';self.jobs=Jobs()

    def gate(self):return NativeOperationGate(threading.Lock(),self.jobs,self.path)

    def test_distinct_gate_objects_cannot_share_the_same_native_resource(self):
        first,second=self.gate(),self.gate()
        self.assertTrue(first.acquire(blocking=False));self.assertFalse(second.acquire(blocking=False))
        first.release();self.assertTrue(second.acquire(blocking=False));second.release()
        self.assertFalse(first.locked());self.assertFalse(second.locked())

    def test_reserved_or_uncertain_firmware_job_blocks_ordinary_reads_after_restart(self):
        self.jobs.active=True;gate=self.gate()
        self.assertTrue(gate.locked());self.assertFalse(gate.acquire(blocking=False))
        self.assertFalse(self.path.exists())
        self.jobs.active=False;self.assertTrue(gate.acquire(blocking=False));gate.release()

    def test_release_without_ownership_does_not_unlock_another_gate(self):
        first,second=self.gate(),self.gate();self.assertTrue(first.acquire(blocking=False))
        try:
            with self.assertRaises(RuntimeError):second.release()
            self.assertFalse(second.acquire(blocking=False))
        finally:first.release()

    def test_reservation_race_releases_both_acquired_locks(self):
        self.jobs.busy=Mock(side_effect=[False,True,False,False])
        gate=self.gate();self.assertFalse(gate.acquire(blocking=False))
        self.assertTrue(gate.acquire(blocking=False));gate.release()

    def test_reused_bridge_is_not_wrapped_in_a_second_file_acquisition(self):
        from .map_locations import NativeLocationBridge
        from .service import CompanionService
        from .store import Store
        bridge=NativeLocationBridge(root=self.root);store=Store(self.root/'observations.sqlite3')
        first=CompanionService(store,location_bridge=bridge);self.addCleanup(first.close)
        original=first.location_bridge.lock
        second=CompanionService(Store(store.path),location_bridge=bridge);self.addCleanup(second.close)
        current=second.location_bridge.lock
        self.assertIs(current.thread_lock,original.thread_lock)
        self.assertTrue(original.acquire(blocking=False));self.assertFalse(current.acquire(blocking=False))
        original.release();self.assertTrue(current.acquire(blocking=False));current.release()

    def test_separate_worker_process_holds_the_lease_until_it_exits(self):
        ready=self.root/'ready';code=(
            'from pathlib import Path\nimport sys\nfrom app.server.native_lease import NativeFileMutex\n'
            'with NativeFileMutex(Path(sys.argv[1])):\n'
            ' Path(sys.argv[2]).write_text("locked")\n'
            ' sys.stdin.buffer.read(1)\n')
        process=subprocess.Popen([sys.executable,'-B','-c',code,str(self.path),str(ready)],cwd=ROOT,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            for _ in range(400):
                if ready.exists() or process.poll() is not None:break
                time.sleep(.05)
            self.assertTrue(ready.exists(),'Owned test worker did not acquire its file lease.')
            gate=self.gate();self.assertFalse(gate.acquire(blocking=False))
            stdout,stderr=process.communicate(input=b'x',timeout=5)
            self.assertEqual(process.returncode,0,stderr.decode(errors='replace'))
            self.assertTrue(gate.acquire(blocking=False));gate.release()
        finally:
            if process.poll() is None:process.kill();process.communicate(timeout=5)

    def test_abrupt_worker_exit_releases_the_os_lease(self):
        ready=self.root/'ready-crash';code=(
            'from pathlib import Path\nimport sys\nfrom app.server.native_lease import NativeFileMutex\n'
            'with NativeFileMutex(Path(sys.argv[1])):\n'
            ' Path(sys.argv[2]).write_text("locked")\n'
            ' sys.stdin.buffer.read(1)\n')
        process=subprocess.Popen([sys.executable,'-B','-c',code,str(self.path),str(ready)],cwd=ROOT,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            for _ in range(400):
                if ready.exists() or process.poll() is not None:break
                time.sleep(.05)
            self.assertTrue(ready.exists(),'Owned crash fixture did not acquire its lease.')
            gate=self.gate();self.assertFalse(gate.acquire(blocking=False))
            process.kill();process.communicate(timeout=5)
            self.assertNotEqual(process.returncode,0)
            self.assertTrue(gate.acquire(blocking=False));gate.release()
        finally:
            if process.poll() is None:process.kill();process.communicate(timeout=5)
