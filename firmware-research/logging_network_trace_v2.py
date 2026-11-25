"""Correct the independently confirmed one-byte Log level and recover first.

The old trace stopped after replacing the owned profile but before enabling
logs or connecting. This scope must restore that exact file before its test.
"""
import asyncio
import json

import logging_network_trace as previous
from record_json import save

h = previous.h
FAILED = h.PRIVATE
h.PRIVATE = previous.active.workers.PRIVATE / 'native-network-lifetime-v2'
h.PLAN, h.AUTH = h.PRIVATE / 'plan.json', h.PRIVATE / 'authentication-attempt.json'
old_ready, base_plan = h.ready, previous.plan_data
require = h.require


def level(raw):
    require(type(raw) is bytes and len(raw) == 1, 'Native Log level must be its declared uint8 enum')
    require(raw[0] == 0, 'Existing Debug level required; never change the level')
    return raw[0]


async def recovery_ready(session):
    await old_ready(session)
    if session.record.get('known_profile_recovery_verified'):
        return
    code, raw = await session.rpc((4550, 2))
    require(code == 0, 'Native log level read failed')
    session.record['native_log_level'] = level(raw)
    require((await session.debug())['state'] == 0, 'Known failed trace must still have Idle own collector')
    original = h.provision.profile.build_config()
    require((FAILED / 'original-profile.jbor').read_bytes() == original, 'Preserved exact original profile required')
    h.provision.login.trace.durable_claim(h.PRIVATE / 'owned-profile-recovery-attempt.json', dict(
        failed_result_sha256=previous.active.saved.sha((FAILED / 'result.json').read_bytes()),
        scope='Restore the exact own profile left by the enum-width preflight stop; no connect or log-control retry'))
    await h.replace_profile(session, h.profile.build_config(), original, session.record,
                            'known_failed_probe_recovery', session.persist)
    session.record['known_profile_recovery_verified'] = True
    session.persist()


async def traced_program(session, content, label, record, persist):
    if label != 'connect':
        return await previous.base_program(session, content, label, record, persist)
    code, raw = await session.rpc((4550, 2))
    require(code == 0, 'Native log level getter failed')
    record['native_log_level'] = level(raw)
    record['native_log_enable_sent'] = True
    persist()
    try:
        require(await session.rpc(previous.logs.CONTROL, b'\1') == (0, b''), 'Native log enable unconfirmed')
        await previous.base_program(session, content, label, record, persist)
        for _ in range(5):
            await h.provision.login.read.keep_awake(session)
            await asyncio.sleep(2)
    finally:
        record['native_log_disable_sent'] = True
        persist()
        require(await session.rpc(previous.logs.CONTROL, b'\0') == (0, b''), 'Native log disable unconfirmed')
        record['native_log_disable_acknowledged'] = True
        save(h.PRIVATE / 'native-network-logs.json', session.log_rows)
        persist()


h.ready, h.run_program = recovery_ready, traced_program


def plan_data():
    data = base_plan()
    failure = json.loads((FAILED / 'result.json').read_bytes())
    require(failure['status'] == 'NATIVE_NETWORK_LIFETIME_STOPPED_NO_RETRY'
            and failure['error'] == 'RuntimeError: Existing native Debug level required; no level write'
            and not failure.get('connect_start_sent') and not failure.get('native_log_enable_sent')
            and failure['profile_writes']['probe']['verified']
            and failure['public_logout_verified'] and failure['close_verified'], 'Preserved exact enum-width preflight stop required')
    model = h.profile.collector.decoder.model()
    enum, = [t for t in model['types'] if t['name'] == 'tILog_Level']
    require(enum['type'] == 'uint8', 'Independent exact metadata enum width required')
    check = previous.active.workers.PRIVATE / 'network-lifetime-v2-checks.txt'
    text = check.read_text().replace('\r\n', '\n')
    require('Ran 3 tests' in text and '\nOK\n' in text and 'FAILED' not in text, 'Enum and first-recovery checks required')
    for name in ('logging_network_trace_v2.py', 'test_logging_network_trace_v2.py'):
        data['sources'][name] = previous.active.saved.sha((h.ROOT / name).read_bytes())
    for path in (FAILED / 'result.json', FAILED / 'original-profile.jbor', check):
        data['proofs'][path.relative_to(h.ROOT.parent).as_posix()] = previous.active.saved.sha(path.read_bytes())
    data['scope'] += ' First recover the known Idle probe profile with exact saved preimage/readback. Log level is uint8 as independently declared by metadata and compiled wrapper. The failed trace is retained; no consumed connect or logging action is replayed.'
    return data


previous.plan_data = plan_data


if __name__ == '__main__':
    raise SystemExit(previous.main())
