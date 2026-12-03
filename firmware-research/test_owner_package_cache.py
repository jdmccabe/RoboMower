"""Exact cache reuse, mismatch preservation and interrupted uploads; offline."""
import asyncio,struct,unittest
from owner_package_cache import CachedPackageFiles,transfer
from test_owner_package_transfer import MemoryFiles,files

class Peer(MemoryFiles):
    async def rpc(self,op,raw):
        if op==(4826,13):
            name=self.listings[raw]
            if name in self.data:
                self.calls[op]+=1
                return 0,struct.pack('<IIBII',len(self.data[name]),0,0,1,2)+name.encode()+b'\0'
        return await super().rpc(op,raw)

class CacheTests(unittest.IsolatedAsyncioTestCase):
    loop_factory=asyncio.SelectorEventLoop
    async def test_absent_files_still_upload_and_verify_all_four(self):
        expected=files();peer=Peer();gate=CachedPackageFiles(expected)
        result=await transfer(gate,peer.rpc)
        self.assertEqual(peer.data,expected);self.assertEqual(gate.created,set(expected));self.assertEqual(set(gate.verified),set(expected));self.assertEqual(result['cached'],[])
    async def test_existing_restore_is_verified_first_and_never_recreated(self):
        expected=files();cached=dict(list(expected.items())[2:]);peer=Peer();peer.data.update(cached);gate=CachedPackageFiles(expected)
        original=peer.rpc;events=[]
        async def observed(op,data):
            if op==(4826,2):events.append(('create' if data.startswith(b'\0\0\1\1\1') else 'read',data[5:-1].decode()))
            return await original(op,data)
        result=await transfer(gate,observed)
        self.assertEqual(peer.data,expected);self.assertEqual(gate.created,set(expected)-set(cached));self.assertEqual(set(result['cached_verified']),set(cached))
        self.assertTrue(all(e[0]=='read' and e[1] in cached for e in events[:2]))
        self.assertFalse(any(e[0]=='create' and e[1] in cached for e in events))
    async def test_all_cached_needs_no_create_or_write(self):
        expected=files();peer=Peer();peer.data.update(expected);gate=CachedPackageFiles(expected)
        await transfer(gate,peer.rpc);self.assertFalse(gate.created);self.assertEqual(peer.calls[(4826,5)],0)
        self.assertEqual(gate.verified,set(expected));self.assertEqual(peer.data,expected)
    async def test_same_size_wrong_cached_bytes_stop_before_any_creation(self):
        expected=files();peer=Peer();name=list(expected)[-2];peer.data[name]=b'X'*len(expected[name]);before=dict(peer.data);gate=CachedPackageFiles(expected)
        with self.assertRaises(ValueError):await transfer(gate,peer.rpc)
        self.assertEqual(peer.data,before);self.assertFalse(gate.created);self.assertTrue(gate.failed);self.assertFalse(gate.handles or gate.listings)
    async def test_wrong_cached_size_is_preserved_and_stops_before_creation(self):
        expected=files();peer=Peer();name=list(expected)[-1];peer.data[name]=b'X';gate=CachedPackageFiles(expected)
        with self.assertRaises(ValueError):await transfer(gate,peer.rpc)
        self.assertFalse(gate.created);self.assertEqual(peer.data[name],b'X');self.assertIn('size differs',gate.failure_reason)
    async def test_capacity_rejection_retains_numeric_reason_and_no_mutation(self):
        gate=CachedPackageFiles(files());peer=Peer(capacity=False)
        with self.assertRaises(ValueError):await transfer(gate,peer.rpc)
        self.assertEqual(gate.last_capacity['free_blocks'],3);self.assertEqual(gate.last_result['operation'],[4956,0]);self.assertFalse(gate.created)
        self.assertIn('free space',gate.failure_reason)
    async def test_retained_verification_only_path_remains_write_free(self):
        expected=files();peer=Peer();peer.data.update(expected);gate=CachedPackageFiles(expected,verify_only=True)
        await transfer(gate,peer.rpc);self.assertFalse(gate.created);self.assertEqual(peer.calls[(4826,5)],0);self.assertEqual(gate.verified,set(expected))
    def test_cached_marker_does_not_authorize_create_or_overwrite(self):
        gate=CachedPackageFiles(files());name=next(iter(gate.files));gate.cached.add(name);gate.maximum=1000
        with self.assertRaises(ValueError):gate.begin((4826,2),b'\0\0\1\1\1'+name.encode()+b'\0')

if __name__=='__main__':unittest.main()
