import struct
import tempfile
from pathlib import Path
import unittest
from ble_status import frame
from read_collector_files import CollectorFiles,CONFIG,CONFIG_SETS,LOG_DIRECTORY,LOG_LIMIT,audit


class CollectorReadContractTests(unittest.TestCase):
    def setUp(self):self.session=CollectorFiles(None)
    def packet(self,major,minor,args=b''):return frame(self.session.channel,b'\0\xaf'+struct.pack('<HHH',major,minor,len(args))+args)

    def test_files_require_identity_and_fixed_noncreating_path(self):
        args=b'\0\1\0\0\0'+CONFIG.encode()+b'\0'
        with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet(4826,2,args))
        self.session.identity_verified=True;self.session.prepare_request(self.packet(4826,2,args))
        for bad in (b'\0\0\1\1\1'+CONFIG.encode()+b'\0',b'\0\1\0\0\0Other/file\0'):
            with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet(4826,2,bad))

    def test_authentication_configuration_firmware_and_motor_commands_are_denied(self):
        self.session.identity_verified=True
        for operation in ((4664,4),(5412,8),(5412,14),(5412,16),(5612,1),(4826,5),(4826,7),(5296,4),(5296,8),(4842,1),(4562,0),(4586,0)):
            with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet(*operation))

    def test_reads_and_listing_are_bound_to_exact_handle_and_limits(self):
        self.session.identity_verified=True;self.session.file_handle=b'ABCD'
        self.session.prepare_request(self.packet(4826,4,b'ABCD'+struct.pack('<I',128)))
        for args in (b'WXYZ'+struct.pack('<I',1),b'ABCD'+struct.pack('<I',129),b'ABCD'+bytes(4)):
            with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet(4826,4,args))
        with self.assertRaises(RuntimeError):self.session.prepare_request(self.packet(4826,11,b'\0\0'))
        self.session.prepare_request(self.packet(4826,11,b'\0'+LOG_DIRECTORY.encode()+b'\0'))

    def test_exact_metadata_public_access_audit(self):audit()

    def test_each_config_set_exposes_only_its_fixed_noncreating_paths(self):
        for selected,configs in CONFIG_SETS.items():
            self.session=CollectorFiles(None,selected);self.session.identity_verified=True
            for config_set,others in CONFIG_SETS.items():
                for path,_,limit in others:
                    self.assertLessEqual(limit,LOG_LIMIT)
                    packet=self.packet(4826,2,b'\0\1\0\0\0'+path.encode()+b'\0')
                    if config_set==selected:self.session.prepare_request(packet)
                    else:
                        with self.assertRaises(RuntimeError):self.session.prepare_request(packet)
        with self.assertRaises(RuntimeError):CollectorFiles(None,'arbitrary-path')


class FakeFiles(CollectorFiles):
    def __init__(self,content,malformed=False):
        super().__init__(None);self.identity_verified=True;self.content=content;self.position=0;self.closes=0;self.malformed=malformed
    async def filesystem(self,minor,data=b''):
        if minor==2:return 0,b'ABCD'
        if minor==3:self.closes+=1;return 0,b''
        assert minor==4
        count=int.from_bytes(data[4:],'little');piece=self.content[self.position:self.position+count];self.position+=len(piece)
        return 0,struct.pack('<I',len(piece)+int(self.malformed))+piece


class CollectorReadFileTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root=Path(__file__).parent/'private/onboard-logging-20261103';self.root.mkdir(parents=True,exist_ok=True)
    async def test_inherited_broad_file_reader_is_not_exposed(self):
        with self.assertRaises(RuntimeError):await CollectorFiles(None).read_file(CONFIG,16000000,Path('unused'))
    async def test_complete_eof_read_is_required_and_closes_once(self):
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            target=Path(directory)/'config.jbor';session=FakeFiles(bytes(range(256))*2)
            result=await session.read_complete(CONFIG,target,LOG_LIMIT)
            self.assertEqual(target.read_bytes(),bytes(range(256))*2);self.assertEqual(result['bytes'],512)
            self.assertEqual(session.closes,1);self.assertIsNone(session.file_handle)

    async def test_oversize_or_bad_read_does_not_publish_a_partial_file(self):
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            for session in (FakeFiles(b'x'*129),FakeFiles(b'x',malformed=True)):
                target=Path(directory)/'config.jbor'
                with self.assertRaises(RuntimeError):await session.read_complete(CONFIG,target,128)
                self.assertFalse(target.exists());self.assertEqual(session.closes,1)

    async def test_filtered_listing_selects_only_older_in_scope_log_and_closes_once(self):
        class Listing(CollectorFiles):
            def __init__(self):
                super().__init__(None);self.identity_verified=True;self.closes=0
                self.paths=iter(['Other/private','GenericDataCollector/Channel4/multiChannel_10.cbor.gzip',
                    'GenericDataCollector/Channel4/multiChannel_30.cbor.gzip','GenericDataCollector/Channel4/multiChannel_20.cbor.gzip'])
            async def filesystem(self,minor,data=b''):
                if minor==11:
                    assert data==b'\0'+LOG_DIRECTORY.encode()+b'\0';return 0,b'LIST'
                if minor==12:self.closes+=1;return 0,b''
                assert minor==13 and data==b'LIST'
                path=next(self.paths,None)
                return (1,b'') if path is None else (0,struct.pack('<IIBII',200,0,0,0,0)+path.encode()+b'\0')
        session=Listing();selected=await session.select_saved_log()
        self.assertEqual(selected[0],20);self.assertEqual(session.closes,1);self.assertIsNone(session.listing_handle)
        self.assertEqual(session.allowed_paths,{CONFIG,'GenericDataCollector/Channel4/multiChannel_20.cbor.gzip'})


if __name__=='__main__':unittest.main()
