"""Complete this owner's four signed package files over native Wi-Fi only.

Ordinary public FileSystem APIs are used only after exact identity/image checks.
No Service credential, PIN, staging, activation, setting or motion command.
An independently verified existing prefix is appended, never truncated.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import socket
import struct
import sys
import threading
import time

import native_delivery_bundle as bundle
import native_delivery_install as install
from native_delivery_inspect import stat
from owner_package_transfer import FixedPackageFiles, FS, opened
from record_json import save
from decode_collector_capture import model,method_index,scalar

sys.path.insert(0,str(bundle.ROOT.parent))
from app.server.collector_link import DataLink, frame, require


class PrefixFiles(FixedPackageFiles):
    def __init__(self,files,name,prefix):
        super().__init__(files)
        require(name in self.files and type(prefix) is int and 0 < prefix < len(self.files[name]),'Exact partial owner file required.')
        self.retained,self.prefix = name,prefix
        self.prefix_verified = self.append_opened = False

    def begin(self,op,data):
        if op == (4826,2) and data.startswith(b'\0\0\1\0\0'):
            require(self.pending is None and not self.failed and self.prefix_verified and not self.append_opened,
                    'One fresh append open after exact prefix verification only.')
            name = self.path(data,b'\0\0\1\0\0')
            require(name == self.retained and self.maximum,'Only the retained owner package can be appended.')
            self.calls += 1; self.append_opened = True
            self.created.add(name); self.written[name] = self.prefix
            self.pending = (op,data,(name,'write'))
            return
        if op == (4826,2) and data.startswith(b'\0\0\1\1\1'):
            require(self.path(data,b'\0\0\1\1\1') != self.retained,'Never truncate the retained package.')
        return super().begin(op,data)


async def complete_files(gate,rpc,verify_prefix,persist=lambda:None,*,write_maximum=None):
    for op,data in [((4826,0),b''),((4826,1),b''),((4956,0),b'\0'),((4826,26),b'')]:
        await gate.call(rpc,op,data)
    for name in gate.files:
        if name != gate.retained:
            async with opened(gate,rpc,(4826,11),b'\0'+name.encode()+b'\0',(4826,12)) as listing:
                await gate.call(rpc,(4826,13),listing)
    # This callback must compare current size, complete native SHA and a second
    # stat to the local immutable prefix; a stale inspection alone cannot arm it.
    await verify_prefix()
    gate.prefix_verified = True
    write_size = gate.maximum if write_maximum is None else min(write_maximum,gate.maximum)
    require(type(write_size) is int and 1 <= write_size <= gate.maximum,'Bounded file write size required.')
    for name,raw in gate.files.items():
        existing = name == gate.retained
        arguments = (b'\0\0\1\0\0' if existing else b'\0\0\1\1\1')+name.encode()+b'\0'
        async with opened(gate,rpc,(4826,2),arguments,(4826,3)) as handle:
            for offset in range(gate.prefix if existing else 0,len(raw),write_size):
                part = raw[offset:offset+write_size]
                await gate.call(rpc,(4826,5),handle+struct.pack('<I',len(part))+part)
                if gate.calls % 32 == 0: persist()
        async with opened(gate,rpc,(4826,2),b'\0\1\0\0\0'+name.encode()+b'\0',(4826,3)) as handle:
            for offset in range(0,len(raw),gate.maximum):
                await gate.call(rpc,(4826,4),handle+struct.pack('<I',min(gate.maximum,len(raw)-offset)))
                if gate.calls % 32 == 0: persist()
            await gate.call(rpc,(4826,4),handle+struct.pack('<I',1))
        persist()
    require(gate.verified == set(gate.files) and not gate.failed and not gate.handles and not gate.listings,
            'Both complete signed pairs must match through EOF with all handles closed.')
    return gate.report()


class FileLink(DataLink):
    def __init__(self,connection,gate,report):
        super().__init__(connection,seconds=120)
        # This exact four-file provisioning transfer is larger than routine
        # log delivery. Keep the same byte/frame/request caps and one connection.
        self.deadline = time.monotonic()+600
        self.gate,self.report = gate,report
        name = gate.retained.encode()
        self.inspect_ops = {((4826,9),b'\0'+name+b'\0'),((5826,1),b'\1\0\0'+name+b'\0')}

    def _rpc(self,major,minor,arguments):
        op = (major,minor)
        selected = ((op,arguments) in self.inspect_ops or
                    (op in set(install.owner.OPS.values())|{(4674,2)} and op != (4664,0) and arguments == b''))
        pending = self.gate.pending is not None and self.gate.pending[:2] == (op,arguments)
        if selected or pending:
            require(self.image_verified,'Verify the full owner image before any file access.')
            self.requests += 1
            require(self.requests <= 2048 and self.channel is not None,'Native file request budget exhausted.')
            self.transaction = self.transaction % 255 + 1
            marker = bytes((1,self.transaction))+struct.pack('<HH',major,minor)
            packet = frame(self.channel,b'\0'+marker[1:]+struct.pack('<H',len(arguments))+arguments)
            started = time.monotonic()
            row = dict(operation=list(op),transaction=self.transaction,frame_bytes=len(packet),acknowledged=False)
            self.report.append(row)
            self.send(packet)
            response = self.receive_payload(min(self.deadline,time.monotonic()+60))
            body = response[10:-2]
            require(response[8] == 1 and int.from_bytes(response[4:8],'little') == self.channel and
                    len(body) >= 9 and body[:6] == marker and len(body) == 9+int.from_bytes(body[7:9],'little'),
                    'Wrong native file response; no replay.')
            row.update(acknowledged=True,elapsed_ms=round((time.monotonic()-started)*1000,3),result=body[6])
            return body[6],body[9:]
        require(op not in FS and op not in ((4826,9),(4664,4),(4664,10),(4664,11),(4842,1),(4842,2),(5130,8)),
                'Only prepared public file requests; no authentication or control.')
        return super()._rpc(major,minor,arguments)


async def copy(link,gate,item,record,persist):
    async def rpc(op,raw):
        if gate.calls % 16 == 0:
            require(link._rpc(4674,2,b'') == (0,b''),'Temporary native KeepAlive failed.')
        if gate.calls % 64 == 0:
            record['latest_readiness'] = readiness(link)
            persist()
        return link._rpc(*op,raw)
    async def verify():
        name = gate.retained
        before = link._rpc(4826,9,b'\0'+name.encode()+b'\0')
        require(before[0] == 0,'Retained-file stat failed.')
        info = stat(before[1],name)
        require(gate.prefix <= info['bytes'] <= len(item['payload']),'Current retained-file size is outside the proven bounds.')
        current_prefix = info['bytes']
        checksum = link._rpc(5826,1,b'\1\0\0'+name.encode()+b'\0')
        require(checksum == (0,struct.pack('<I',32)+sha256(item['payload'][:current_prefix]).digest()),'Current prefix checksum differs.')
        require(link._rpc(4826,9,b'\0'+name.encode()+b'\0') == before,'Retained file changed during prefix verification.')
        gate.prefix = current_prefix
        record['fresh_prefix'] = dict(**info,sha256=checksum[1][4:].hex()); persist()
    try:
        record['transfer'] = await complete_files(gate,rpc,verify,persist)
    finally:
        record['transfer'] = gate.report(); persist()


def readiness(link):
    metadata = model(); methods = method_index(metadata); types = {r['name']:r for r in metadata['types']}
    state = {}
    for name,op in install.owner.OPS.items():
        row, = methods[op]
        _,(_,width),_,_ = scalar(row['outParams'][0]['type'],types)
        code,body = link._rpc(*op,b'')
        require(code == 0 and len(body) == width,'Exact public file-transfer readiness response required.')
        state[name] = int.from_bytes(body,'little')
    install.admit(state,0,files_only=True)
    return state


def run_live(run,record,item,prefix,probe_only=False):
    persist = lambda:save(run/'result.json',record)
    gate = PrefixFiles(item['files'],item['name'],prefix)
    # One peer connection only. A failed transfer is never automatically replayed.
    with socket.socket() as listener:
        listener.bind(('192.168.50.10',59747)); listener.listen(1); listener.settimeout(180)
        record['phase'] = 'waiting_for_existing_mower_callback'; persist()
        connection,remote = listener.accept()
        with connection:
            require(remote[0] == '192.168.50.20','Unexpected Wi-Fi peer; no file access.')
            record['hardware_contacted'] = True; record['peer'] = remote[0]
            record['phase'] = 'public_identity_and_full_current_image'; persist()
            link = FileLink(connection,gate,record['file_rpc'])
            try:
                link.handshake(); link.verify(install.owner.SERIAL,item['before'])
                record['full_current_image_verified'] = True
                record['before_transfer'] = readiness(link)
                if probe_only:
                    link.close(); record['link_close_verified'] = True
                    record['status'] = 'PUBLIC_WIFI_IMAGE_READINESS_VERIFIED_NO_FILE_ACCESS'
                    return
                record['phase'] = 'fixed_retained_prefix_and_signed_pairs'; persist()
                install.claim(run,'file-completion-claim.json',dict(name=item['name'],prefix_bytes=prefix,
                    release_sha256=item['release_sha256'],replay_allowed=False,at=install.now()))
                asyncio.run(copy(link,gate,item,record,persist))
                link.close(); record['link_close_verified'] = True
                record['status'] = 'SIGNED_LOGGING_AND_RESTORE_FILES_WIFI_BYTE_VERIFIED_NOT_STAGED'
            finally:
                record['transfer'] = gate.report()
                record['transport_bytes'] = dict(sent=link.sent,received=link.received)
                record['link_setup'] = link.control_metadata
                record['last_received_metadata'] = link.last_received_metadata
                record['native_rpc_requests'] = link.requests
                record['remote_rpc_rejections'] = link.remote_rpc_rejections
                persist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true'); parser.add_argument('--run',type=Path)
    parser.add_argument('--probe-only',action='store_true')
    args = parser.parse_args(); install.audit(); item = bundle.bundle('diagnostic')
    source = bundle.PRIVATE/'inspection/prefix-01/result.json'
    inspection = json.loads(source.read_bytes())
    info = inspection['file_before']; prefix = info['bytes']
    require(info == inspection['file_after'] and inspection['link_close_verified'] and len(inspection['blocks']) == 128
            and inspection['actual_sha256'] == sha256(item['payload'][:prefix]).hexdigest(),
            'Preserved independent exact prefix evidence required.')
    if not args.execute:
        print('OFFLINE_OWNER_WIFI_COMPLETION_ONLY_NO_HARDWARE'); return 0
    run = args.run.resolve() if args.run else None
    require(run is not None and run.is_relative_to((bundle.PRIVATE/'wifi-completion').resolve()) and not run.exists(),'New private Wi-Fi completion run required.')
    run.mkdir(parents=True)
    record = dict(status='WIFI_PACKAGE_COMPLETION_PENDING',phase='native_lease',started_at=install.now(),
        hardware_contacted=False,pin_requests=0,stage_requests=0,cycle_requests=0,settings_requests=0,motion_requests=0,probe_only=args.probe_only,
        encryption_added=False,source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        link_source_sha256=sha256((bundle.ROOT.parent/'app/server/collector_link.py').read_bytes()).hexdigest(),
        release_sha256=item['release_sha256'],inspection_sha256=sha256(source.read_bytes()).hexdigest(),file_rpc=[])
    save(run/'result.json',record)
    try:
        with install.owner.NativeOperationGate(threading.Lock(),install.owner.ReadOnlyJobs(install.owner.APP_PRIVATE/'observations.sqlite3'),install.owner.APP_PRIVATE/'native-activity.lock'):
            run_live(run,record,item,prefix,probe_only=args.probe_only)
    except Exception as error:
        record.update(status='WIFI_PACKAGE_COMPLETION_STOPPED_REVIEW_NO_REPLAY',error_type=type(error).__name__)
        if isinstance(error,ValueError): record['error_message'] = str(error)[:180]
    record['finished_at'] = install.now(); save(run/'result.json',record)
    print(json.dumps(dict(status=record['status'],result=str(run/'result.json'))))
    return int(record['status'] not in ('SIGNED_LOGGING_AND_RESTORE_FILES_WIFI_BYTE_VERIFIED_NOT_STAGED','PUBLIC_WIFI_IMAGE_READINESS_VERIFIED_NO_FILE_ACCESS'))


if __name__ == '__main__': raise SystemExit(main())
