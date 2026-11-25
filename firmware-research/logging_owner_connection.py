"""Observe one autonomous native connection; read only the verified reference log.

No Bluetooth setup, endpoint setting, recording control or firmware operation.
Native Service login authenticates the PC to the mower only; no TLS/mutual
device-authentication or full field acceptance is claimed by this experiment.
"""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import struct
import threading
import time

import logging_owner_execute as installed
import logging_collector_transaction as gate
from existing_python_firewall import ExistingPythonAllowance
from record_json import save

tcp = installed.prior.isolated('wifi_saved_collector_log.py', '_autonomous_owner_reference_server')
PRIVATE = installed.host.PRIVATE / 'autonomous-connection-v2'
NETWORK = dict(bind='192.168.50.10', port=59747, client_network='192.168.1.0/24')
PEER = '192.168.50.20'
require = installed.require
original_read = tcp.read_saved


def reference():
    # Historical acceptance binds immutable results/bytes, not today's source
    # tree for every unrelated old installer and settings experiment.
    proof = json.loads((installed.host.ROOT.parent / 'docs/verification/native-collector-split-2026-11-05.json').read_bytes())
    captured, run = tcp.receipt(tcp.split.PRIVATE / 'capture-attempt.json')
    require(sha256(captured).hexdigest() == proof['live']['acquisition']['result_sha256'], 'Accepted historical recording changed')
    selected = json.loads(captured)['first']
    expected = proof['live']['acquisition']['files'][0]
    raw = (run / 'segment-1.cbor.gzip').read_bytes()
    require(selected['path'] == tcp.split.capture.paths[0] and len(raw) == expected['bytes'] == selected['bytes']
            and sha256(raw).hexdigest() == expected['sha256'] == selected['sha256']
            and selected['samples'] == expected['samples'], 'Exact originally verified reference bytes required')
    return {key: selected[key] for key in ('path', 'bytes', 'sha256', 'samples')}


def live_witness():
    installed.preparation()
    claim = json.loads((installed.host.PRIVATE / 'diagnostic-driver-attempt.json').read_bytes())
    run = Path(claim['run']).resolve(strict=True)
    require(run.parent == installed.host.PRIVATE.resolve(), 'Own physical installation required')
    result = json.loads((run / 'result.json').read_bytes())
    reviewed_result = None
    if result['status'] == 'STOPPED_MATCHED_WIRELESS_WORKER_KEEP_POWER_NO_RETRY':
        # Preserve that terminal failure. A separate accepted native-config
        # review binds its bytes, fresh exact image, stable minute and clear.
        import logging_owner_review as review
        accepted = review.accepted()
        require(accepted['original_result_sha256'] == sha256((run / 'result.json').read_bytes()).hexdigest(),
                'Reviewed original driver differs')
        result = json.loads(review.h.REVIEW.read_bytes())
        require(result['status'] == 'CAUSAL_C1_TARGET_VERIFIED_OWN_STAGE_RETIRED', 'Accepted separate owner review required')
        reviewed_result = sha256(review.h.REVIEW.read_bytes()).hexdigest()
    require((reviewed_result is not None or (result['status'] == 'SIGNED_WORKER_TARGET_WIRELESSLY_VERIFIED_OWN_STAGE_RETIRED'
                and result['full_image_verified_by_block_fingerprints']))
            and result['stage_retirement_acknowledged']
            and result['final_login_level'] == '00', 'Accepted owner helper and own-stage retirement required')
    spec = installed.install.host.adapter().bundle('diagnostic', signed=True)
    installed.host.qualified.verifier.check_blocks(result['after_blocks'], spec['target'])
    return dict(installation_result_sha256=sha256((run / 'result.json').read_bytes()).hexdigest(),
                accepted_review_result_sha256=reviewed_result,
                image_sha256=spec['after_sha'])


def held_read(wire, expected, record, *, sleep=time.sleep, clock=time.monotonic):
    raw = original_read(wire, expected, record)
    start = clock()
    for number in range(10):
        sleep(1)
        require(wire.identity(4698, 10) == (0, struct.pack('<I', 123456789)), 'Public identity heartbeat differs')
        record.setdefault('post_read_heartbeats', []).append(number + 1)
    record['post_read_hold_seconds'] = clock() - start
    return raw


async def execute():
    witness = live_witness()
    expected = reference()
    PRIVATE.mkdir(exist_ok=False)
    save(PRIVATE / 'scope.json', dict(**witness, bluetooth_commands=0, pin_requests=0, motion_commands=0,
        source_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        limits=__doc__))
    firewall = ExistingPythonAllowance(PRIVATE / 'existing-firewall', NETWORK)
    await firewall.start()
    tcp.read_saved = held_read
    server = tcp.Server(PRIVATE, NETWORK['bind'], NETWORK['port'], PEER, expected, tcp.service_key(tcp.KEY_SOURCE))
    server.seconds = 150
    try:
        await asyncio.to_thread(server.serve)
        require(not server.error, 'Autonomous native connection did not complete: ' + str(server.error))
        result = json.loads((PRIVATE / 'wifi-log-result.json').read_bytes())
        require(result['status'] == tcp.SUCCESS and result['durable_copy_verified']
                and len(result['post_read_heartbeats']) == 10 and result['lan_login_after_logout'] == 0,
                'Complete saved copy, held connection and public logout required')
        print('AUTONOMOUS_NATIVE_REFERENCE_COPY_AND_TEN_HEARTBEATS_VERIFIED', flush=True)
        return 0
    finally:
        await firewall.close()


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--execute', action='store_true')
    args = cli.parse_args(argv)
    if not args.execute:
        print('OFFLINE_AUTONOMOUS_CONNECTION_PROBE_NO_HARDWARE')
        return 0
    with gate.login.read.NativeOperationGate(threading.Lock(), gate.login.read.ReadOnlyJobs(gate.login.read.APP_PRIVATE / 'observations.sqlite3'),
                                            gate.login.read.APP_PRIVATE / 'native-activity.lock'):
        return asyncio.run(execute())


if __name__ == '__main__':
    raise SystemExit(main())
