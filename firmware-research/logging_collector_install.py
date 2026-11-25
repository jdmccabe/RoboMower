"""Fixed logger/exact-support-image install; no acquisition or settings writes.

The independently qualified collector transaction is a later, separate action.
This adapter retains the stopped/paused, released-driver, 25% and image gates.
"""
import inspect
import json
from pathlib import Path

import native_autofota_install as prior
import logging_collector_workers as workers
from record_json import save
from storage_reply_wait import bind

host = prior.isolated('native_autofota_install.py', '_logging_collector_fixed_host')
host.workers = workers
host.PRIVATE = workers.PRIVATE
host.PLAN, host.PLAN_DIGEST = host.PRIVATE / 'installation-plan.json', host.PRIVATE / 'installation-plan.sha256'
host.BASE_SHA = workers.patch.BASE_SHA
host.DIAG_SHA = workers.patch.access.sha(workers.candidate(workers.before.read_bytes()))
manifest = json.loads((workers.OUTPUT / 'manifest.json').read_text())
host.SPECS = {mode: (row['payload_filename'], row['sha256'], row['expected_before_sha256'], row['target_sha256'])
              for mode, row in manifest['packages'].items()}
host.HOST_TESTS = 20
host.EXTRA_SOURCES = tuple(sorted(set(host.EXTRA_SOURCES) | set(workers.SOURCES) | {
    'logging_collector_install.py', 'test_logging_collector_install.py',
    'storage_reply_wait.py', 'test_storage_reply_wait.py', 'record_json.py'}))
old_adapter = host.adapter


def adapter():
    runner = old_adapter()

    async def current_image(session, record, field, persist):
        image = workers.before.read_bytes()
        host.require(host.sha(image) == host.BASE_SHA, 'Exact current logging-support image required')
        record[field] = []
        for index, offset in enumerate(range(0, 0x200000, 0x4000)):
            if index % 16 == 0:
                await runner.access.startup.keep_awake(session)
            digest = await runner.access.verifier.read_fingerprint(session, offset)
            host.require(digest == bytes.fromhex(host.sha(image[offset:offset + 0x4000])),
                         'Internal flash differs from current logging support')
            record[field].append(dict(offset=offset, sha256=digest.hex()))
            if len(record[field]) % 32 == 0:
                persist()
        runner.access.verifier.check_blocks(record[field], image)
        persist()

    runner.current_image_check = current_image
    source = inspect.getsource(prior.isolated('collector_read_trial.py', '_logger_original_upload').upload)
    anchor = "record['stopped_state'] == 2"
    host.require(source.count(anchor) == 1, 'Original upload state check required')
    source = source.replace(anchor, "record['stopped_state'] in (2, 5)")
    host.require(host.sha(source.encode()) == runner.paused_upload_source_sha256,
                 'Exact qualified Paused-aware upload required')
    anchor = 'await access.image_check(session, record, '
    host.require(source.count(anchor) == 1, 'Original upload image check required')
    source = source.replace(anchor, 'await current_image_check(session, record, ')
    exec(compile(source, __file__ + ':current_support_upload', 'exec'), runner.__dict__)
    runner.current_upload_source_sha256 = host.sha(source.encode())

    def claim_upload():
        host.frozen.frozen.durable_claim(host.PRIVATE / 'upload-attempt.json', dict(
            plan_sha256=host.sha(host.PLAN.read_bytes()),
            scope='One exact installed logging-support to fixed logger/restore package upload; never replay.'))

    runner.admit_upload_attempt = claim_upload
    previous = runner.make_kernel

    def make_kernel(record):
        kernel = previous(record)
        kernel.PassiveSession = bind(kernel.PassiveSession)
        kernel.save = save
        return kernel

    runner.make_kernel = make_kernel
    return runner


host.adapter = adapter
old_seal = host.seal_data


def seal_data():
    data = old_seal()
    data.update(status='FIXED_LOGGER_AND_EXACT_SUPPORT_RESTORE_OFFLINE_SEALED',
                current_upload_source_sha256=adapter().current_upload_source_sha256,
                scope='Only exact logging-support to native logger controller and exact support restore. No collector settings, start, movement or network connection; install ownership and native admission retained.')
    return data


host.seal_data = seal_data


def live(action, mode):
    import sys
    import threading
    host.require(Path(sys.executable).resolve() == host.PYTHON.resolve(), 'Fixed BLE interpreter required')
    host.require(action in ('upload', 'execute') and mode in host.SPECS, 'Fixed install action/mode required')
    with host.NativeOperationGate(threading.Lock(), host.ReadOnlyJobs(host.APP_PRIVATE / 'observations.sqlite3'),
                                  host.APP_PRIVATE / 'native-activity.lock'):
        host.preparation()
        host.frozen.frozen.durable_claim(host.PRIVATE / (action + '-' + mode + '-driver-attempt.json'),
            dict(plan_sha256=host.sha(host.PLAN.read_bytes()), action=action, mode=mode,
                 scope='One fixed logging install action; no replay or collector configuration.'))
        runner = host.adapter()
        args = ['--upload'] if action == 'upload' else ['--execute', '--mode', mode]
        return runner.main(args + ['--owner-ready', '--assembled-safe-space', '--pico-detached'])


host.live = live


def __getattr__(name):
    return getattr(host, name)


if __name__ == '__main__':
    raise SystemExit(host.main())
