"""Separate fixed-pair installer admitting Paused/Stopped only with driver released.

Preserves raw state evidence and all other PIN-free installer gates. Uses new
packages, seals and claims; never edits or replays the Stopped-only trial.
"""
from datetime import datetime, timezone
import inspect
import json

import stock_wifi_service_install as frozen

ROOT, BASE_SHA = frozen.ROOT, frozen.BASE_SHA
PRIVATE = ROOT/'private/paused-wifi-service-20261114'
PLAN, PLAN_DIGEST = PRIVATE/'installation-plan.json', PRIVATE/'installation-plan.sha256'
DIAG_SHA = '59177f1f40be077b3f8e6f000aac99b17d84b8ae73c61b2f67ebf95b9dd9c7ff'
SPECS = {
    'diagnostic':('cxu-f91dbebf3e7f6333.bin','6f13706f963793a93b47d5cee354c12d1f6d75bfc34d176b3bb2ed30a18d0100',BASE_SHA,DIAG_SHA),
    'restore':('cxu-12abfae10bc18073.bin','9816d3946af63899a8a8ec39f1a244345a8d2505ae589ea25054e1ccb4196abb',DIAG_SHA,BASE_SHA),
}
QUALIFICATIONS = ('docs/verification/paused-wifi-service-preparation-2026-11-14.json',
                  'docs/verification/paused-wifi-install-admission-2026-11-14.json',
                  'docs/verification/native-pause-live-2026-11-14.json')
EXTRA_SOURCES = tuple(frozen.EXTRA_SOURCES)+(
    'prepare_paused_wifi_service.py','prepare_paused_wifi_service_workers.py',
    'test_paused_wifi_service.py','test_paused_wifi_service_workers.py','test_paused_wifi_service_loader.py',
    'paused_wifi_service_recovery.py','paused_wifi_service_install.py','test_paused_wifi_service_install.py')
legacy, sha, require, isolated = frozen.legacy, frozen.sha, frozen.require, frozen.isolated
APP_PRIVATE, PYTHON, ReadOnlyJobs, NativeOperationGate = frozen.APP_PRIVATE, frozen.PYTHON, frozen.ReadOnlyJobs, frozen.NativeOperationGate


def template():
    module = isolated('stock_wifi_service_install.py', '_paused_wifi_fixed_installer')
    for name in ('PRIVATE','PLAN','PLAN_DIGEST','BASE_SHA','DIAG_SHA','SPECS','QUALIFICATIONS','EXTRA_SOURCES',
                 'APP_PRIVATE','PYTHON','ReadOnlyJobs','NativeOperationGate'):
        setattr(module, name, globals()[name])
    module.preparation = preparation
    return module


def adapter():
    runner = template().adapter()
    # Change this one admission expression in a new module namespace. The
    # actual getter result remains5; no report or wire value is substituted.
    source = inspect.getsource(runner.upload)
    anchor = "record['stopped_state'] == 2"
    require(source.count(anchor) == 1, 'Exact upload-state predicate required')
    adapted = source.replace(anchor, "record['stopped_state'] in (2, 5)")
    exec(compile(adapted, str(ROOT/'collector_read_trial.py')+'[paused-admission]', 'exec'), runner.__dict__)
    runner.paused_upload_source_sha256 = sha(adapted.encode())
    prior_factory = runner.make_kernel

    def make_kernel(record):
        kernel = prior_factory(record)
        post_boot = kernel.fresh_status

        async def fresh(session, current):
            if current.get('stage_acknowledged') is True and current.get('restart_frame_transmitted') is True:
                return await post_boot(session, current)
            await runner.old.accepted.fresh_status(session, current)
            await runner.access.current(session, current)
            kernel.startup.admit(current['live_queries'])
            require(current['stopped_state'] in (2,5) and current['active_error'] == 0
                    and current['driver_owner'] == 0 and current['pin_required'] == 0 and current['power_mode'] == 1,
                    'Quiescent Paused/Stopped, PIN-off, error-free Main with released driver required')
            local = await runner.access.getter(session,4664,12)
            trust = await runner.access.getter(session,4664,8)
            login = await session.service(4664,0)
            require(local in (b'\0',b'\1') and trust == b'\0' and login in (b'\0',b'\2'),
                    'Expected local HMI, no safety-PIN trust and public/service login')
            current.setdefault('no_keypad_state_checks',[]).append(dict(
                utc=datetime.now(timezone.utc).isoformat(),local_operator=local[0],trusted_safety_pin=0,
                login_level=login[0],require_pin=0,battery_percent=current['live_queries'][2]['value'],
                native_mower_state=current['stopped_state']))

        kernel.fresh_status = fresh
        return kernel

    runner.make_kernel = make_kernel
    return runner


def seal_data():
    result = template().seal_data()
    result['status'] = 'PAUSED_OR_STOPPED_FIXED_WIFI_PAIR_OFFLINE_SEALED'
    result['native_states'] = [2,5]
    result['driver_owner'] = 0
    result['adapted_upload_source_sha256'] = adapter().paused_upload_source_sha256
    return result


def preparation():
    raw = PLAN.read_bytes()
    require(sha(raw) == PLAN_DIGEST.read_text().strip(), 'Installation plan digest differs')
    require(json.loads(raw) == json.loads(json.dumps(seal_data())), 'Paused installation source/proof seal differs')


def live(action, mode):
    module = template()
    module.adapter = adapter
    return module.live(action,mode)


def main(argv=None):
    module = template()
    module.adapter, module.seal_data, module.live = adapter, seal_data, live
    return module.main(argv)


if __name__ == '__main__':
    raise SystemExit(main())
