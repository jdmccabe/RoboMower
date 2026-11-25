"""A new cached C1 diagnostic/restore experiment with prompt BLE observation.

Reuses exact signed sector5/23 workers and all installer admission/retirement
checks. No upload, PIN, setting, motion or automatic recovery operation.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import shutil
import struct
import threading
import time

import native_autofota_install as fixed
import physical_restart_control as physical
import verified_wireless_worker as qualified
from no_keypad_install import isolated
from record_json import save

ROOT=fixed.ROOT
PRIVATE=ROOT/'private/cached-radio-install-20261119'
PLAN=PRIVATE/'plan.json'
require=fixed.require
PIN_PROOF=ROOT.parent/'docs/verification/pin-off-startup-live-2026-11-19.json'


def sources():
    return tuple(sorted(set(fixed.seal_data()['sources'])|set(physical.SOURCES)|{
        'cached_radio_install.py','test_cached_radio_install.py','record_json.py','test_record_json.py'}))


def preparation():
    plan=json.loads(PLAN.read_text())
    require(set(plan['sources'])==set(sources()),'Complete new cached-install source seal required')
    for name,digest in plan['sources'].items():
        require(sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Changed cached-install source: '+name)
    for name,digest in plan['proofs'].items():
        require(sha256((ROOT.parent/name).read_bytes()).hexdigest()==digest,'Changed cached-install evidence: '+name)
    require(plan['fixed_qualification']==json.loads(json.dumps(fixed.seal_data())),
            'Unchanged worker/loader/recovery qualification required')
    proof=json.loads(PIN_PROOF.read_text())
    require(proof['status']=='PIN_OFF_NORMAL_STARTUP_AND_EXACT_BASELINE_VERIFIED'
            and proof['pin_off_persisted'] and proof['startup_classification']['kind']=='SINGLE_MAIN_START',
            'Independent PIN-off ordinary startup control required')


def adapter(run,record):
    runner=fixed.adapter();runner.PRIVATE,runner.PLAN=PRIVATE,PLAN
    runner.preparation=preparation
    kernel=runner.make_kernel(record);kernel.PLAN=PLAN;kernel.save=save
    kernel.config_cycle=physical.observer.classifier
    parent_session=kernel.PassiveSession

    class ClaimedSession(parent_session):
        async def authenticate_service(self,key):
            # Existing exact-image checks precede both calls in the qualified
            # pipeline. Reject an unowned role and claim before any challenge.
            physical.login.matching_key(self.spec['before'],key)
            require(await self.service(4664,0)==b'\0','Fresh public link required before Service authentication')
            raw=await self.service(4664,22);require(len(raw)==16,'Four current authentication counters required')
            counts=list(struct.unpack('<4I',raw));require(counts[1]>0,'Service attempts exhausted')
            phase='retirement' if record.get('stage_acknowledged') else 'prestage'
            physical.trace.durable_claim(run/(phase+'-authentication-attempt.json'),dict(
                plan_sha256=sha256(PLAN.read_bytes()).hexdigest(),scope='One existing matched-key Service login; no replay'))
            await super().authenticate_service(key)
            require(await self.service(4664,22)==raw,'Authentication counters changed during Service login')
            if phase=='prestage':record['attempts_before']=counts
            else:require(counts==record['attempts_before'],'Counters changed after restart')
            record.setdefault('authenticated_phases',[]).append(phase);save(run/'result.json',record)

    kernel.PassiveSession=ClaimedSession
    reset=kernel.send_restart_once

    async def send_reset(session,current,persist):
        current['_restart_ns']=time.monotonic_ns()
        await reset(session,current,persist)

    kernel.send_restart_once=send_reset
    close=kernel.startup.close

    async def close_transport(client,session,current):
        if current.get('restart_transmission_begun') and session.stage_sent:
            current['obsolete_main_link_not_reused']=True
            try:await client.stop_notify(physical.read.READ)
            except Exception as error:current['old_notification_cleanup_error_type']=type(error).__name__
        else:
            await close(client,session,current)

    kernel.startup.close=close_transport

    async def observe(current_run,baseline,current,persist):
        current['baseline_files']=json.loads((current_run/'files-before.json').read_text())
        current['baseline_log_sequence']=baseline
        current['after_blocks']=[];current['pin_before']=False
        control=isolated('physical_restart_control.py','_cached_radio_fresh_observer_'+record['mode'])
        control.PLAN=PLAN;control.OBS_CLAIM=PRIVATE/(record['mode']+'-observation-attempt.json')
        control.observer.save=save
        await control.observe_fresh(current_run,current,persist,runner.bundle(record['mode'],signed=True)['target'])
        require(current.get('auth_counters_unchanged') and current.get('public_state_and_pin_unchanged')
                and current.get('last_physical_link_cleanup_verified'),'Current startup observation incomplete')

    kernel.startup.observe=observe
    return runner,kernel


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',choices=tuple(fixed.SPECS));args=parser.parse_args(argv)
    if not args.execute:
        for mode in fixed.SPECS:fixed.adapter().bundle(mode,signed=True)
        print('OFFLINE_CACHED_RADIO_PAIR_NO_HARDWARE');return 0
    preparation()
    with fixed.NativeOperationGate(threading.Lock(),fixed.ReadOnlyJobs(fixed.APP_PRIVATE/'observations.sqlite3'),fixed.APP_PRIVATE/'native-activity.lock'):
        mode=args.execute
        require(not (PRIVATE/(mode+'-driver-attempt.json')).exists(),'Driver attempt consumed; never replay')
        physical.observer.pico_absent();qualified.no_debugger()
        run=PRIVATE/(mode+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));run.mkdir()
        record=dict(status='CACHED_RADIO_PAIR_PENDING',mode=mode,no_active_debugger=True,
            probe_mode='detached',recovery_pico_present=False,usb_pico_absent=True,pico_signal_leads_detached=True,
            owner_safe_space_confirmed=True,new_geometry_confirmed=True,operator_pin_requests_sent=0,
            restart_transmission_begun=False,motor_isolation=False,firmware_uploads=0,motion_requests=0,
            preparation_sha256=sha256(PLAN.read_bytes()).hexdigest(),
            scope='New cached exact C1/restore, full before/after fingerprints, fixed source readback, native admission and fresh physical observer. No PIN, upload, movement or automatic recovery.')
        runner,kernel=adapter(run,record)
        require(not runner.claim(mode).exists(),'Stage attempt consumed; never replay')
        if mode=='restore':kernel.require_diagnostic('detached')
        spec=runner.bundle(mode,signed=True)
        record.update(expected_before_sha256=spec['before_sha'],expected_after_sha256=spec['after_sha'])
        snapshot=run/'source-snapshot';snapshot.mkdir()
        for name in json.loads(PLAN.read_text())['sources']:shutil.copy2(ROOT/name,snapshot/name)
        physical.trace.durable_claim(PRIVATE/(mode+'-driver-attempt.json'),dict(run=str(run),plan_sha256=record['preparation_sha256'],
            scope='One cached fixed install driver. No upload, settings, movement, PIN, retry or automatic restore.'))
        save(run/'result.json',record);print('RUN_DIRECTORY='+str(run),flush=True)
        code=asyncio.run(kernel.execute(run,spec,record))
        print(record['status'],flush=True);return code


if __name__=='__main__':raise SystemExit(main())
