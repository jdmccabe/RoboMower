"""One fixed signed Wi-Fi-delivered flash trial, guarded by a Pico observer.

Offline by default. No retries, process termination, automatic restore or boot
flag override after failure. Diagnostic and restore are separate invocations.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import struct
import subprocess
from bleak import BleakClient, BleakScanner
from ble_service_read import service_key
from ble_status import READ, WRITE, frame
from ble_tls_trust_test import TrustSession, ADDRESS
from inert_handoff_host import send_restart_once
from owner_inert_stage import verify_files
import first_write_host as probe
import ram_worker_package as package

ROOT, PRIVATE = package.ROOT, package.PRIVATE
require = package.require

def save(path, value): path.write_text(json.dumps(value, indent=2))

def uploaded(run):
    run = run.resolve(strict=True)
    require(run.is_relative_to(PRIVATE.resolve()), 'Private upload run required')
    result = json.loads((run/'upload-result.json').read_text())
    require(result['status'] == 'BOTH_SIGNED_WORKERS_WIFI_UPLOAD_AND_BLE_READBACK_VERIFIED_NOT_STAGED'
            and result.get('readback_transport') == 'Bluetooth' and result.get('readback_final_login_level') == '00', 'Verified upload required')
    expected = {n: d for mode in package.SPECS for n, d in package.bundle(mode)['files'].items()}
    items = result['files']
    require(len(items) == 4 and {x['name'] for x in items} == set(expected), 'Four exact readbacks required')
    for item in items:
        content = expected[item['name']]
        require(item.get('closed') is True and item['sha256'] == package.sha(content)
                and item['written'] == item['bytes'] == len(content), 'Upload differs')
    readbacks = result['file_readbacks']
    require(len(readbacks) == 4 and {x['name'] for x in readbacks} == set(expected), 'Four complete independent readbacks required')
    for item in readbacks:
        require(item['bytes'] == len(expected[item['name']]) and item['sha256'] == package.sha(expected[item['name']]), 'Independent readback differs')
    rollback = json.loads((run/'rollback-status.json').read_text())
    require(rollback == {'restored': True, 'login_level': '00'}, 'Vendor endpoint/logout not restored')
    firewall = json.loads((run/'firewall-state.json').read_text(encoding='utf-8-sig'))
    require(firewall.get('phase') == 'removed' and not firewall.get('cleanupError'), 'Temporary firewall removal required')

class WorkerSession(TrustSession):
    def __init__(self, client, spec):
        super().__init__(client); self.spec = spec; self.stage_sent = False

    async def rpc(self, major, minor, data=b''):
        op = (major, minor)
        if op == (4826, 2):
            require(data in [b'\0\1\0\0\0'+n.encode()+b'\0' for n in self.spec['files']], 'Only selected package read-open allowed')
        elif op == (4826, 4):
            require(len(data) == 8 and 1 <= int.from_bytes(data[4:], 'little') <= 1800, 'Bounded read required')
        elif op == (4826, 3): require(len(data) == 4, 'File handle differs')
        elif op == (4842, 1):
            require(data == self.spec['name'].encode().ljust(196, b'\0') and not self.stage_sent, 'One exact signed stage only')
            self.stage_sent = True
        else:
            require(op in {(96,0),(4106,20),(5296,6),(5296,7),(5296,31),(5296,38),(4826,0),(4826,1)} and not data,
                    'Outside flash-trial read/stage allowlist')
        request = self.prepare_request(frame(self.channel, b'\0\xaf'+struct.pack('<HHH', major, minor, len(data))+data))
        for offset in range(0, len(request), 17):
            await self.client.write_gatt_char(WRITE, request[offset:offset+17], response=False)
        async with asyncio.timeout(90 if op == (4842, 1) else 10):
            while True:
                reply = await self.queue.get()
                if self.response_matches(request, reply, lambda p: len(p) >= 21 and p[10:16] == b'\1\xaf'+struct.pack('<HH', major, minor)):
                    require(len(reply) == int.from_bytes(reply[17:19], 'little')+21, 'Reply length differs')
                    return reply[16], reply[19:-2]

async def checked(session, major, minor):
    result, data = await session.rpc(major, minor)
    require(result == 0, f'Preflight{major}/{minor} failed:{result}')
    return data

async def keep_awake(session):
    # Native schema: SystemPower.KeepAlive requests three minutes of power.
    # It changes no persistent timeout, PIN policy or motor condition.
    request = frame(session.channel,b'\0\xaf'+struct.pack('<HHH',4674,2,0))
    reply = await session.exchange(request,lambda p:len(p)>=21 and p[10:16]==b'\1\xaf'+struct.pack('<HH',4674,2))
    require(len(reply)==21 and reply[16]==0 and reply[17:19]==b'\0\0', 'Temporary keep-awake request failed')

async def preflight(session, record):
    if 'connect_response' not in session.report:
        await session.read_status(queries=(('node_version',96,0),))
    version = await checked(session, 96, 0)
    require(version.rstrip(b'\0') == b'40.16_Main-App-P21NA_112.3', 'Firmware differs')
    for minor, value in ((6,b'\1'),(7,b'\0'),(31,b'\0'),(38,b'\0')):
        require(await checked(session, 5296, minor) == value, 'FOTA idle/auto-apply gate failed')
    battery = await checked(session, 4106, 20)
    require(1 <= len(battery) <= 4 and 20 <= int.from_bytes(battery, 'little') <= 100, 'Battery below20%; no stage permitted')
    record['battery_percent'] = int.from_bytes(battery, 'little')
    await keep_awake(session)

def command(run):
    return [str(probe.EXE), '-s', str(probe.TOOL/'openocd/scripts'), '-s', str(ROOT),
            '-f', str(probe.CFG), '-f', str(ROOT/'ram_flash_observer.tcl'), '-c',
            f'init; mower_ram_flash_observer {probe.tcl_path(run)}; shutdown']

def verify(run, log, spec):
    markers = ('RAM_FLASH_PREIMAGE_EXACT_BEFORE_STAGING', 'RAM_FLASH_OBSERVER_ARMED_BEFORE_STAGING',
               'RAM_FLASH_COMPLETE_WORKER_EXACT_BEFORE_EXECUTION', 'RAM_FLASH_WORKER_EXECUTION_STARTED',
               'RAM_FLASH_COMPLETE_TARGET_EXACT_BEFORE_BOOT', 'RAM_FLASH_NORMAL_APP_AND_COMPLETE_POST_BOOT_IMAGE_VERIFIED',
               'RAM_FLASH_OBSERVER_DEBUG_RESTORED_OPERATION_COMPLETE')
    require(all(log.splitlines().count(m) == 1 for m in markers)
            and 'RAM_FLASH_STOPPED_KEEP_POWER_AND_PICO_CONNECTED' not in log, 'Observer completion incomplete')
    for name, expected in (('flash-before.bin', spec['before']), ('native-header.bin', spec['header']),
                           ('worker-before-entry.bin', spec['payload']), ('flash-before-boot.bin', spec['target']),
                           ('flash-after-boot.bin', spec['target'])):
        require((run/name).read_bytes() == expected, 'Physical readback differs: '+name)

async def stage_restart(session, run, record, persist):
    # Called only once the observer has completed the full preimage comparison.
    require((run/'observer-ready').read_text().strip() == 'READY_FOR_ONE_SIGNED_STAGE_AND_RESTART', 'Observer not armed')
    claim = PRIVATE / ('ram-flash-'+session.spec['mode']+'-attempt.json')
    with claim.open('x') as out: json.dump({'run':str(run), 'scope':'One fixed signed stage and one wireless restart; never replay'}, out)
    record.update(stage_may_have_been_sent=True, status='ONE_SIGNED_STAGE_PENDING'); persist()
    result, body = await session.rpc(4842, 1, session.spec['name'].encode().ljust(196,b'\0'))
    record.update(stage_rpc_result=result, stage_reply_bytes=len(body)); persist()
    require(result == 0 and not body, 'Native staging not acknowledged; never retry')
    record['stage_acknowledged'] = True; persist()
    try:
        await send_restart_once(session, record, persist)
    finally:
        # An interrupted send is never replayed. Only the already armed native
        # loader/RAM byte checks can permit the fixed worker to execute.
        if record.get('stage_acknowledged') and record.get('restart_transmission_begun'):
            (run/'permit-worker-execution').write_text('ACKNOWLEDGED_FIXED_STAGE_AND_ONE_RESTART_BEGUN')

async def execute(run, spec, record):
    persist = lambda: save(run/'result.json', record)
    process, output = None, None
    try:
        device = await BleakScanner.find_device_by_address(ADDRESS, timeout=10)
        require(device is not None, 'Mower not found')
        async with BleakClient(device, timeout=15, pair=False) as client:
            session = WorkerSession(client, spec); await client.start_notify(READ, session.receive)
            try:
                await asyncio.sleep(5); await preflight(session, record); persist()
                await session.authenticate_service(service_key(ROOT/'private/tif-decompiled/TifBase.Robotics.MowerInterface.G4/Security.cs'))
                await verify_files(session, spec['files'], record)
                output = (run/'openocd.log').open('wb')
                process = subprocess.Popen(command(run), cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
                                           creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
                record.update(status='OBSERVER_STARTING_BEFORE_STAGE', openocd_pid=process.pid); persist()
                for _ in range(480):
                    if (run/'observer-ready').exists() or process.poll() is not None: break
                    await asyncio.sleep(.25)
                require(process.poll() is None and (run/'observer-ready').exists(), 'Observer did not arm; no stage sent')
                try: await stage_restart(session, run, record, persist)
                except Exception as error:
                    record['activation_error'] = type(error).__name__+': '+str(error); persist()
                # No host-side timeout or termination after a possible write.
                record['native_exit_code'] = await asyncio.to_thread(process.wait)
            finally:
                if process is not None and process.poll() is None:
                    record['native_exit_code'] = await asyncio.to_thread(process.wait)
                if output is not None: output.close(); output = None
                if not record.get('restart_transmission_begun'):
                    try: await session.service(4664,15)
                    except Exception as error: record['logout_error'] = str(error)
                await session.close_link(); await client.stop_notify(READ)
        require(record.get('native_exit_code') == 0, 'Observer stopped; inspect held state before recovery')
        verify(run, (run/'openocd.log').read_text(errors='replace'), spec)
        record.update(status='WIRELESS_'+spec['mode'].upper()+'_FULL_IMAGE_BEFORE_AND_AFTER_BOOT_VERIFIED',
                      full_image_sha256=spec['after_sha'], log_sha256=package.sha((run/'openocd.log').read_bytes()),
                      stage_retirement_pending=True)
        persist(); return 0
    except Exception as error:
        record.update(status='STOPPED_REVIEW_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED', error=type(error).__name__+': '+str(error))
        persist(); return 1
    finally:
        if output is not None: output.close()
        persist()

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=tuple(package.SPECS), default='diagnostic')
    parser.add_argument('--execute', action='store_true'); parser.add_argument('--owner-ready', action='store_true')
    parser.add_argument('--upload-run', type=Path)
    args = parser.parse_args(argv); plan = package.validate_preparation(); spec = package.bundle(args.mode)
    if not args.execute: print('OFFLINE_RAM_FLASH_TRIAL_VERIFIED_NO_MOWER_ACCESS'); return 0
    require(args.owner_ready and args.upload_run is not None, 'Owner readiness and accepted upload required')
    uploaded(args.upload_run)
    require(not (PRIVATE/('ram-flash-'+args.mode+'-attempt.json')).exists(), 'Previous stage/restart attempt requires review; never replay')
    inventory = probe.probe_inventory(); package.validate_preparation()
    run = PRIVATE/('ram-flash-'+args.mode+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); run.mkdir()
    for name, data in (('expected-before.bin',spec['before']), ('expected-after.bin',spec['target']),
                       ('expected-worker.bin',spec['payload']), ('expected-header.bin',spec['header'])): (run/name).write_bytes(data)
    snapshot = run/'source-snapshot'; snapshot.mkdir()
    for name in plan['sources']:
        destination = snapshot/name; destination.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(ROOT/name,destination)
    record = dict(status='PREPARED_FIXED_RAM_FLASH_TRIAL', mode=args.mode, preparation=plan, usb_inventory=inventory,
                  upload_run=str(args.upload_run.resolve()), restart_transmission_begun=False)
    save(run/'result.json',record); print('RUN_DIRECTORY='+str(run),flush=True)
    code = asyncio.run(execute(run,spec,record)); print(record['status'],flush=True); return code

if __name__ == '__main__': raise SystemExit(main())
