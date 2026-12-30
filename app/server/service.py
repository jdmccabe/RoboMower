"""Cloud bridge with persistent observations and fixed, explicitly requested commands."""
from datetime import datetime, timezone
import os
import json
import logging
from pathlib import Path
import sqlite3
import sys
import threading
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'connect'))
from automower import Client, ApiError, identifier  # noqa: E402
from .site_map import MapCache, MapError, download_site_map
from . import maintenance_point
from .credentials import CredentialVault, CredentialError
from .commands import (PARK_ACTIONS, PARK_DOCK_PHASES, PARK_OBSERVATION_SECONDS, SCHEDULE_EXCEPTION, command_plan,
                       park_phase, request_id, schedule_exception_view, validate_command, verification)
from .details import read_detail, validate_detail, fingerprint
from .stay_out_zones import checked_zone
from .local_data import maintenance_entry, reference_archive
from .map_locations import LocationCache, LocationError, NativeLocationBridge, serial_number
from .activity import ActivityLog, stamp
from .preferences import Preferences
from .map_revisions import revisions,read_revision,compare_maps
from .ground_notes import GroundNotes
from .diagnostics import diagnostic_document
from .recovery_reference import read_reference
from .start_requirements import NativeStartBridge,StartRequirements
from .firmware_inventory import FirmwareInventory,NativeInventoryBridge
from .health import HealthCache,NativeHealthBridge
from .native_connectivity import ConnectivityCache,NativeConnectivityBridge
from .native_settings import NativeSettingsCache,NativeSettingsBridge
from .security_settings import SecurityCache,NativeSecurityBridge
from .firmware_preflight import FirmwarePreflightCache,NativeFirmwarePreflightBridge
from .firmware_jobs import FirmwareJobs
from .firmware_launcher import FirmwareLauncher
from .firmware_inspection import FirmwareInspections,NativeFirmwareInspectionBridge
from .native_lease import NativeOperationGate,NativeFileMutex
from .native_setting_commands import (KIND as NATIVE_SPOT_KIND,validate_params as validate_native_spot,
    decode_change as decode_native_change,observed_verification,NativeChangeUncertain)
from .operator_setting_commands import (KIND as NATIVE_OPERATOR_KIND,validate_params as validate_operator_setting,
    decode_change as decode_operator_change,observed_verification as observed_operator_setting)
from .owner_pin import OwnerPinVault,validate_pin
from .recovery_drafts import RecoveryDrafts
from .recovery_reports import read_recovery_reports
from .telemetry_history import read_telemetry_history
from .history_privacy import HistoryPrivacy
from .message_archive import MessageArchive
from .native_telemetry import NativeTelemetry,NativeTelemetryBridge
from .collector_terrain import view as collector_tilt_view
from .onboard_frame import verified_frame
from .onboard_host import DATABASE as ONBOARD_DATABASE
from .collector_delivery import CollectorListener
from .onboard_store import OnboardStore
from .fault_map import fault_map
from .collector_map_activity import view as collector_map_activity
from .fault_episode_map import fault_episode_map
from .satellite_search_map import satellite_search_map
from .collector_history import saved_logs
from .collector_store import CollectorStore
from . import stop_trace
from .terrain import TerrainSurvey
from .motion_replay import saved_replay_windows
from .cutting_coverage import CuttingCoverage
from .collector_visits import view as collector_visits
from .schedule_events import ScheduleEvents, window_problem
from .weather_rules import WeatherError, WeatherRules, assess_forecast, fetch_forecast, validate_rule
from .growth_rules import GrowthProfiles, assess_growth, fetch_growth_forecast
from .mowing_profiles import (ACTIVATE_PROFILE, CREATE_PROFILE, PROFILE_COMMANDS, PROFILE_EDITS, PROFILE_SCOPED_COMMANDS,
                              RENAME_PROFILE, conflicting_profile_response, profile_context, profile_edit_verification,
                              read_current_profile, response_profile_id, review_profiles, scoped_fingerprint)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def demo_snapshot():
    """Invented workspace, with no owner identity, coordinates or sensor claims."""
    return {
        'source': 'demo', 'observed_at': utc_now(), 'source_timestamp': None,
        'mower': {'id': 'example-mower', 'name': 'Garden mower', 'model': 'Automower 440 iQ'},
        'connected': False, 'battery_percent': 78,
        'status': {'state': 'IN_OPERATION', 'activity': 'MOWING', 'inactive_reason': 'NONE',
                   'error_code': 0, 'error_confirmable': False, 'work_area_id': 1},
        'capabilities': {'workAreas': True, 'position': True, 'headlights': True},
        'positions': [], 'position_timing': 'not_available',
        'calendar': [
            {'start': 480, 'duration': 420, 'monday': True, 'tuesday': True, 'wednesday': True,
             'thursday': True, 'friday': True, 'saturday': False, 'sunday': False}],
        'work_areas': [
            {'workAreaId': 1, 'name': 'Main lawn', 'progress': 64, 'enabled': True,
             'type': 'SYSTEMATIC', 'cuttingHeight': 50},
            {'workAreaId': 2, 'name': 'Orchard', 'progress': 28, 'enabled': True,
             'type': 'SYSTEMATIC', 'cuttingHeight': 60},
            {'workAreaId': 3, 'name': 'Side lawn', 'progress': 0, 'enabled': True,
             'type': 'SYSTEMATIC', 'cuttingHeight': 50}],
        'statistics': {}, 'settings': {}, 'planner': {},
        'note': 'All displayed lawn geometry, progress and events are examples. No mower is connected.',
    }


def normalize(resource):
    data = resource.get('data')
    if not isinstance(data, dict) or not isinstance(data.get('attributes'), dict):
        raise ApiError('Cloud returned an incomplete mower resource.')
    attrs = data['attributes']
    system, status, metadata = (attrs.get(k) or {} for k in ('system', 'mower', 'metadata'))
    battery = (attrs.get('battery') or {}).get('batteryPercent')
    return {
        'source': 'cloud', 'observed_at': utc_now(),
        'source_timestamp': metadata.get('statusTimestamp'),
        'mower': {'id': data['id'], 'name': system.get('name') or 'Mower',
                  'model': system.get('model') or 'Unknown model', 'serial_number':system.get('serialNumber')},
        'remaining_charging_seconds':(attrs.get('battery') or {}).get('remainingChargingTime'),
        'connected': metadata.get('connected'),
        'battery_percent': battery if type(battery) in (int, float) and 0 <= battery <= 100 else None,
        'status': {'state': status.get('state'), 'activity': status.get('activity'), 'mode': status.get('mode'),
                   'inactive_reason': status.get('inactiveReason'), 'error_code': status.get('errorCode'),
                   'error_confirmable': status.get('isErrorConfirmable'),
                   'work_area_id': status.get('workAreaId')},
        'capabilities': attrs.get('capabilities') or {}, 'positions': attrs.get('positions') or [],
        'position_timing': 'no_per_position_timestamp_in_inspected_schema',
        'calendar': attrs.get('calendar') or [], 'work_areas': attrs.get('workAreas') or [],
        'statistics': attrs.get('statistics') or {}, 'settings': attrs.get('settings') or {},
        'planner': attrs.get('planner') or {},
        'note': 'Cloud observations are not a verified cutting trace or synchronized terrain survey.',
    }


def read_snapshot(client, mower_id):
    resource = client.mower(mower_id)
    if (resource.get('data') or {}).get('id') != mower_id:
        raise ApiError('The cloud response does not match the selected mower.')
    return normalize(resource)


class CompanionService:
    def __init__(self, store, client_factory=Client, map_fetcher=download_site_map, vault=None, location_bridge=None,
                 telemetry_bridge=None, forecast_fetcher=fetch_forecast, growth_fetcher=fetch_growth_forecast,start_bridge=None,
                 inventory_bridge=None,health_bridge=None,settings_bridge=None,owner_pin_vault=None,security_bridge=None,
                 firmware_preflight_bridge=None,firmware_launcher=None,firmware_inspection_bridge=None,connectivity_bridge=None,
                 collector_listener=None):
        self.store = store
        self.activity_log=ActivityLog(store)
        self.preferences=Preferences(store)
        self.rule_drafts=RecoveryDrafts(store)
        self.schedule_events=ScheduleEvents(store)
        self.schedule_event_error=None
        self.weather_rules=WeatherRules(store)
        self.forecast_fetcher=forecast_fetcher
        self.weather_check_error=None
        self.weather_thread=None
        self.growth_profiles=GrowthProfiles(store)
        self.growth_fetcher=growth_fetcher
        self.notes=GroundNotes(store)
        self.privacy=HistoryPrivacy(store)
        self.message_archive=MessageArchive(store)
        self.client_factory = client_factory
        self.map_fetcher = map_fetcher
        self.maps = MapCache(store.path.parent / 'maps')
        self.locations=LocationCache(store.path.parent/'locations')
        self.location_bridge=location_bridge or NativeLocationBridge()
        self.firmware_jobs=FirmwareJobs(store)
        self.firmware_launcher=firmware_launcher or FirmwareLauncher(store)
        native_lock=getattr(self.location_bridge,'lock',None) or threading.Lock()
        if isinstance(native_lock,NativeOperationGate):native_lock=native_lock.thread_lock
        self.location_bridge.lock=NativeOperationGate(native_lock,
            self.firmware_jobs,store.path.parent/'native-activity.lock')
        self.firmware_inspections=FirmwareInspections(store)
        self.firmware_inspection_bridge=firmware_inspection_bridge or NativeFirmwareInspectionBridge(store,self.location_bridge)
        self.start_requirements=StartRequirements(store.path.parent/'start-requirements')
        self.start_bridge=start_bridge or NativeStartBridge(self.location_bridge)
        self.firmware_inventory=FirmwareInventory(store.path.parent/'firmware-inventory')
        self.inventory_bridge=inventory_bridge or NativeInventoryBridge(self.location_bridge)
        self.health=HealthCache(store.path.parent/'health')
        self.health_bridge=health_bridge or NativeHealthBridge(self.location_bridge)
        self.connectivity=ConnectivityCache(store.path.parent/'connectivity')
        self.connectivity_bridge=connectivity_bridge or NativeConnectivityBridge(self.location_bridge)
        self.native_settings=NativeSettingsCache(store.path.parent/'native-settings')
        self.settings_bridge=settings_bridge or NativeSettingsBridge(self.location_bridge)
        self.security=SecurityCache(store.path.parent/'security')
        self.security_bridge=security_bridge or NativeSecurityBridge(self.location_bridge)
        self.firmware_preflight=FirmwarePreflightCache(store.path.parent/'firmware-preflight')
        self.firmware_preflight_bridge=firmware_preflight_bridge or NativeFirmwarePreflightBridge(self.location_bridge)
        self.owner_pin_vault=owner_pin_vault or OwnerPinVault(store.path.parent/'credentials/mower-pins')
        self.location_errors={}
        self.native_telemetry=NativeTelemetry(store)
        self.terrain_survey=TerrainSurvey(store,self.native_telemetry)
        self.cutting_coverage=CuttingCoverage(store,self.native_telemetry)
        self.onboard_telemetry=OnboardStore(store.path.parent/'onboard'/ONBOARD_DATABASE,readonly=True)
        self.collector_uploads=CollectorStore(store.path.parent/'onboard'/ONBOARD_DATABASE,readonly=True)
        self.collector_listener=collector_listener or CollectorListener(store.path.parent/'onboard')
        self.telemetry_bridge=telemetry_bridge or NativeTelemetryBridge(self.location_bridge)
        self.telemetry_errors={}
        self.lock = threading.RLock()
        self.io_lock = threading.RLock()
        self.vault = vault or CredentialVault(store.path.parent / "credentials" / "cloud-login.dpapi")
        self.connection = {"state":"disconnected", "message":"Not connected", "connected_at":None, "attempted_at":None, "source":None, "storage_error":None}
        self.restore_thread = None
        self.client = None
        self.snapshot = demo_snapshot()
        self.mowers = []
        self.recording = False
        self.interval = 60
        self.last_recorded = None
        self.last_error = None
        self.next_record = 0
        self.status_retry_at = 0
        self.status_failures = 0
        self.stop_event = threading.Event()
        self.thread = None

    def view(self):
        with self.lock:
            snapshot = self.snapshot
            exception = self.store.latest_schedule_exception(snapshot['mower']['id']) if self.client else None
            orders = self.store.commands(snapshot['mower']['id']) if self.client else []
            alerts = stop_trace.warnings(snapshot, orders) if self.client else None
            context=profile_context(self.store.latest_profile_activation(snapshot['mower']['id'])) if self.client else None
            return {'mode': 'live' if self.client else 'demo', 'snapshot': snapshot,
                    'status_refresh_failed': bool(self.client and self.status_failures),
                    'mowers': self.mowers, 'env_credentials_available': bool(
                        os.getenv('HUSQVARNA_CLIENT_ID') and os.getenv('HUSQVARNA_CLIENT_SECRET')),
                    'recording': {'active': self.recording, 'interval_seconds': self.interval,
                                  'last_recorded': self.last_recorded, 'error': self.last_error,
                                  'count': self.store.count(snapshot['source'], snapshot['mower']['id'])},
                    'read_only': False, 'phone_access': 'not_configured',
                    'installation_revision':fingerprint(context) if context else None,
                    'commands': [{k:v for k,v in c.items() if k not in ('before','profile_before')} for c in orders],
                    'return_notices': [message for _,message in (alerts or {}).values()],
                    'schedule_exception':schedule_exception_view(exception,snapshot,stamp(utc_now())) if exception else None,
                    'connection': {**self.connection, 'active':bool(self.client),
                                   'saved_credentials':self.vault.available},
                    'nearby_locations':{'configured':bool(self.client) and self.location_bridge.configured(snapshot),
                                        'busy':self.location_bridge.busy,'error':self.location_errors.get(snapshot['mower']['id'])},
                    'nearby_start_requirements':{'configured':bool(self.client) and self.start_bridge.configured(snapshot),
                                                 'busy':self.start_bridge.busy},
                    'nearby_firmware_inventory':{'configured':bool(self.client) and self.inventory_bridge.configured(snapshot),
                                                'busy':self.inventory_bridge.busy},
                    'nearby_health':{'configured':bool(self.client) and self.health_bridge.configured(snapshot),
                                     'busy':self.health_bridge.busy},
                    'nearby_connectivity':{'configured':bool(self.client) and self.connectivity_bridge.configured(snapshot),
                                           'busy':self.connectivity_bridge.busy},
                    'nearby_security':{'configured':bool(self.client) and self.security_bridge.configured(snapshot),
                                       'busy':self.security_bridge.busy},
                    'nearby_firmware_preflight':{'configured':bool(self.client) and self.firmware_preflight_bridge.configured(snapshot),
                                                 'busy':self.firmware_preflight_bridge.busy},
                    'native_owner_pin':self.owner_pin_vault.status(snapshot) if self.client else {'saved':False,'error':None},
                    'nearby_settings':{'configured':bool(self.client) and self.settings_bridge.configured(snapshot),
                                       'busy':self.settings_bridge.busy}}

    def connect(self, key=None, secret=None):
        with self.io_lock:
            with self.lock:
                self.connection.update(state='connecting', message='Connecting to Husqvarna…', attempted_at=utc_now())
            candidate = None
            try:
                saved = None
                source = 'entered'
                if key is None and secret is None:
                    saved = self.vault.load()
                    if saved:
                        key, secret, source = saved['key'], saved['secret'], 'saved'
                    else:
                        key, secret, source = os.getenv('HUSQVARNA_CLIENT_ID'), os.getenv('HUSQVARNA_CLIENT_SECRET'), 'environment'
                if not key or not secret:
                    raise ApiError('Enter the application key and secret, or reconnect a saved account.')
                candidate = self.client_factory(key, secret)
                raw = candidate.mowers()
                rows = raw.get('data')
                if not isinstance(rows, list) or not rows:
                    raise ApiError('No mowers were returned for this account.')
                choices = []
                for row in rows:
                    mid = row['id']
                    identifier(mid)
                    system = row.get('attributes', {}).get('system', {})
                    choices.append({'id': mid, 'name': system.get('name') or 'Mower',
                                    'model': system.get('model') or 'Unknown model'})
                preferred = saved.get('mower_id') if saved else self.snapshot['mower']['id']
                selected = preferred if preferred in {m['id'] for m in choices} else choices[0]['id']
                snapshot = read_snapshot(candidate, selected)
                self.activity_log.observe(snapshot)
                storage_error = None
                try:
                    self.vault.save(key, secret, selected)
                except (CredentialError, OSError):
                    storage_error = 'Connected, but Windows could not save the login. It will need to be entered again after restart.'
            except Exception:
                if candidate:
                    try: candidate.close()
                    except Exception: pass
                with self.lock:
                    message = 'Connection failed. Check the application credentials, API access and network.'
                    if self.client: message += ' The previous connection is still active.'
                    self.connection.update(state='failed', message=message)
                raise
            with self.lock:
                old = self.client
                self.client, self.mowers, self.snapshot = candidate, choices, snapshot
                self.status_failures = self.status_retry_at = 0
                self.recording = False
                self.last_error = None
                self.last_recorded = None
                self.connection.update(state='connected', message='Connected to Husqvarna', connected_at=utc_now(),
                                       source=source, storage_error=storage_error)
            if old:
                try: old.close()
                except ApiError: pass
            return self.view()

    def _close_client(self):
        with self.lock:
            old, self.client = self.client, None
        if old:
            try: old.close()
            except ApiError: pass

    def demo(self):
        with self.io_lock:
            self._close_client()
            with self.lock:
                self.recording = False
                self.mowers = []
                self.snapshot = demo_snapshot()
                self.last_error = None
                self.last_recorded = None
                self.connection.update(state='disconnected', message='Disconnected. Saved login is kept for reconnecting.')
            return self.view()

    def forget_credentials(self):
        with self.io_lock:
            self.demo()
            self.vault.forget()
            with self.lock:
                self.connection.update(state='disconnected', message='Saved login removed from this PC.', source=None)
            return self.view()

    def refresh(self, mower_id=None):
        with self.io_lock:
            with self.lock:
                client = self.client
                mid = mower_id or self.snapshot['mower']['id']
                if client and mid not in {m['id'] for m in self.mowers}:
                    raise ValueError('Select a mower from the connected account.')
            snapshot = read_snapshot(client, mid) if client else demo_snapshot()
            self.activity_log.observe(snapshot)
            if client:
                self._observe_park(snapshot)
            with self.lock:
                self.snapshot = snapshot
                self.status_failures = self.status_retry_at = 0
                if self.recording:
                    self.last_error = None
            return self.view()

    def _observe_park(self, snapshot):
        """Use a status read already made by Refresh or the active recorder."""
        latest = self.store.commands(snapshot['mower']['id'], limit=1)
        if not latest:
            return
        operation = latest[0]
        maintenance=operation['kind']==maintenance_point.KIND
        if (operation['kind'] not in PARK_ACTIONS and not maintenance) or operation['status'] not in ('accepted','uncertain'):
            return
        previous = operation.get('verification') or {}
        last = (previous.get('maintenance' if maintenance else 'park') or {}).get('last_evidence') or {}
        if last.get('phase') in ({'parked_reported'} if maintenance else PARK_DOCK_PHASES):
            return
        before = operation.get('before') or {}
        try:
            elapsed = (stamp(snapshot['observed_at']) - stamp(before.get('observed_at'))).total_seconds()
        except ValueError:
            return
        if not 0 <= elapsed <= (maintenance_point.MAX_OBSERVATION_SECONDS if maintenance else PARK_OBSERVATION_SECONDS):
            return
        result = verification(operation['kind'], operation['params'], snapshot, before, previous)
        if result['newer_source_status']:
            self.store.update_command(operation['id'], verification=result, verification_error=None)

    def record_once(self):
        with self.io_lock:
            self.refresh()
            with self.lock:
                self.store.append(self.snapshot)
                self.last_recorded = self.snapshot['observed_at']
            return self.view()

    def set_recording(self, enabled, interval=60):
        with self.lock:
            if enabled and not self.client:
                raise ValueError('Connect a real mower before starting continuous recording.')
            self.recording, self.interval = enabled, interval
            self.next_record = 0
            self.last_error = None
            return self.view()

    def history(self):
        with self.lock:
            return self.store.recent(self.snapshot['source'], self.snapshot['mower']['id'])

    def telemetry_history(self, expected_mower_id, expected_source, view, file_sha256=None, boot_session=None):
        with self.lock:
            snapshot = self.snapshot
            if (snapshot['mower']['id'],snapshot['source']) != (expected_mower_id,expected_source):
                raise ValueError('The selected workspace changed. Refresh its saved measurements.')
            if expected_source == 'cloud' and (not self.client or expected_mower_id not in {m['id'] for m in self.mowers}):
                raise ValueError('Connect and select the mower before loading its saved measurements.')
            if expected_source != 'cloud' and view != 'battery':
                raise ValueError('Select a real mower to view its saved native readings.')
            if file_sha256 is not None and view != 'collector':
                raise ValueError('Choose the collector view to select a saved file.')
            if boot_session is not None and view not in ('onboard','native_logs'):
                raise ValueError('Choose the onboard view to select a saved boot session.')
            if view!='epos':
                return read_telemetry_history(self.store, snapshot, view, file_sha256,
                                              onboard_store=self.onboard_telemetry,boot_session=boot_session,
                                              collector_store=self.collector_uploads)
        report=read_telemetry_history(self.store,snapshot,view,file_sha256)
        with self.lock:
            if (not self.client or self.snapshot['mower']['id']!=expected_mower_id or
                serial_number(self.snapshot['mower'].get('serial_number'))!=serial_number(snapshot['mower'].get('serial_number')) or
                expected_mower_id not in {m['id'] for m in self.mowers}):
                raise ValueError('The selected mower changed. Refresh its saved measurements.')
        return report

    def recovery_reports(self, expected_mower_id):
        with self.lock:
            if not self.client or self.snapshot['source'] != 'cloud' or self.snapshot['mower']['id'] != expected_mower_id:
                raise ValueError('Connect and select the mower before loading its saved recovery reports.')
            with self.store.connect() as db:
                db.execute('BEGIN')
                return read_recovery_reports(db, expected_mower_id)

    def activity(self):
        with self.lock:source,mid=self.snapshot['source'],self.snapshot['mower']['id']
        return self._activity(source,mid)

    def _activity(self,source,mid):
        result=self.activity_log.list(source,mid)
        result['commands']=[{k:v for k,v in c.items() if k!='before'} for c in self.store.commands(mid,200)] if source=='cloud' else []
        return result

    def jobs(self):
        with self.lock:source,mid=self.snapshot['source'],self.snapshot['mower']['id']
        return self.activity_log.jobs(source,mid)

    def diagnostic_bundle(self,expected_mower_id=None,expected_source=None):
        with self.lock:
            snapshot=self.snapshot;source,mid=snapshot['source'],snapshot['mower']['id']
            if expected_mower_id is not None and (mid!=expected_mower_id or source!=expected_source):
                raise ValueError('The selected workspace changed. Reload before exporting diagnostics.')
        messages=None
        if source=='cloud':
            self.message_archive.index_cache(mid,self.store.detail(mid,'messages',''))
            messages={'data':{'messages':self.message_archive.recent(mid,101)['entries']}}
        return diagnostic_document(snapshot,self.store.recent(source,mid,501),self.activity_log.list(source,mid,201)['events'],
            self.store.commands(mid,101) if source=='cloud' else [],messages)

    def privacy_usage(self):
        with self.lock:source,mid=self.snapshot['source'],self.snapshot['mower']['id']
        return self.privacy.usage(source,mid)

    def recovery_rule_drafts(self, expected_mower_id, expected_source, change=None):
        with self.lock:
            source, mid = self.snapshot['source'], self.snapshot['mower']['id']
            if (source, mid) != (expected_source, expected_mower_id):
                raise ValueError('The selected workspace changed. Reload its recovery rule drafts.')
            if change is None:
                return self.rule_drafts.read(source, mid)
            return self.rule_drafts.change(source, mid, *change)

    def history_change(self,expected_mower_id,expected_source,operation,days=None,cutoff=None,preview_hash=None):
        with self.io_lock:
            with self.lock:
                source,mid=self.snapshot['source'],self.snapshot['mower']['id']
                if (source,mid)!=(expected_source,expected_mower_id):raise ValueError('The selected workspace changed. Create a new history preview.')
                if source=='cloud' and (not self.client or mid not in {m['id'] for m in self.mowers}):raise ValueError('Reconnect the selected mower account first.')
            if preview_hash is None:return self.privacy.preview(source,mid,operation,days)
            return self.privacy.apply(source,mid,operation,cutoff,preview_hash)

    def capture_diagnostics(self,expected_mower_id,expected_source):
        with self.io_lock:
            with self.lock:
                mid=self.snapshot['mower']['id']
                if not self.client or expected_source!='cloud' or expected_mower_id!=mid:
                    raise ValueError('Connect and review the selected mower before capturing its report.')
            self.record_once()
            with self.lock:snapshot=self.snapshot
            messages_fresh=False
            try:self.details('messages',download=True);messages_fresh=True
            except ApiError:pass
            at=utc_now();report={'schema_version':1,'source':'cloud','mower_id':mid,'captured_at':at,'snapshot':snapshot,
                'messages_fresh':messages_fresh,'cached_messages':self.store.detail(mid,'messages',''),'native_logs':'not_captured'}
            directory=self.store.path.parent/'diagnostics'
            try:
                directory.mkdir(parents=True,exist_ok=True)
                path=directory/(datetime.now(timezone.utc).strftime('capture-%Y%m%dT%H%M%SZ-')+str(uuid.uuid4())+'.json')
                raw=json.dumps(report,ensure_ascii=False,indent=2)+'\n'
                if len(raw.encode('utf-8'))>8*1024*1024:raise ValueError('The cloud observation is saved, but the full diagnostic report exceeds 8 MiB.')
                path.write_text(raw,encoding='utf-8')
            except OSError:raise ValueError('The cloud observation is saved, but this PC could not save the complete diagnostic file.') from None
            return {'status':'complete' if messages_fresh else 'partial','captured_at':at,'snapshot_recorded':True,
                    'messages_fresh':messages_fresh,'private_report_saved':True,'native_logs':'not_captured'}

    def acknowledge_notices(self,ids,expected_mower_id,expected_source,desktop=False):
        with self.lock:
            source,mid=self.snapshot['source'],self.snapshot['mower']['id']
            if (source,mid)!=(expected_source,expected_mower_id):raise ValueError('The selected workspace changed. No notices were marked read.')
            if desktop:return {'ids':self.activity_log.claim_desktop(source,mid,ids),'source':source,'mower_id':mid}
            self.activity_log.acknowledge(source,mid,ids)
        return self.activity()

    def full_history(self):
        with self.lock:
            source,mid=self.snapshot['source'],self.snapshot['mower']['id']
        return self.store.iterate(source,mid)

    def maintenance(self):
        with self.lock:
            source,mid=self.snapshot['source'],self.snapshot['mower']['id']
        return {'source':source,'mower_id':mid,'entries':self.store.maintenance(source,mid)}

    def add_maintenance(self,entry,expected_mower_id=None,expected_source=None):
        entry=maintenance_entry(entry)
        with self.lock:
            source,mid=self.snapshot['source'],self.snapshot['mower']['id']
            if expected_mower_id is not None and (expected_mower_id!=mid or expected_source!=source):
                raise ValueError('The selected workspace changed. Review it before adding a record.')
        self.store.add_maintenance(source,mid,{**entry,'created_at':utc_now()})
        return self.maintenance()

    def remove_maintenance(self,entry_id,expected_mower_id=None,expected_source=None):
        request_id(entry_id)
        with self.lock:
            source,mid=self.snapshot['source'],self.snapshot['mower']['id']
            if expected_mower_id is not None and (expected_mower_id!=mid or expected_source!=source):
                raise ValueError('The selected workspace changed. No record was removed.')
        self.store.remove_maintenance(source,mid,entry_id)
        return self.maintenance()

    def installation_backup(self):
        with self.lock: snapshot=self.snapshot
        source,mid=snapshot['source'],snapshot['mower']['id']
        return reference_archive(snapshot,self.maps.read(mid) if source=='cloud' else None,
            self.store.all_details(mid) if source=='cloud' else [],self.store.maintenance(source,mid),
            self.store.iterate(source,mid),utc_now(),
            {'app-preferences.json':self.preferences.read()['values'],'activity.json':self._activity(source,mid),
             'ground-notes.json':self.notes.list(source,mid,self.maps.read(mid) if source=='cloud' else None),
             'native-telemetry.json':self.native_telemetry.for_backup(mid) if source=='cloud' else [],
             'archived-messages.json':self.message_archive.for_backup(mid) if source=='cloud' else [],
             **({'nearby-locations.json':self.locations.view(snapshot,self.maps.read(mid))} if source=='cloud' else {})})

    def _current_site_map(self,mower_id):
        site=self.maps.read(mower_id)
        if site and site.get('profile_context')==profile_context(self.store.latest_profile_activation(mower_id)):
            return site
        return None

    def _checked_profile_context(self,client,mower_id):
        activation=self.store.latest_profile_activation(mower_id)
        if not activation:
            return None
        profile=read_current_profile(client,mower_id)
        checked=self._record_profile_check(activation,profile)
        if not profile:
            raise ValueError('The current mowing profile is unavailable. Check the profile and reload the installation.')
        return profile_context(checked)

    def site_map(self, download=False):
        with self.io_lock:
            with self.lock:
                client = self.client
                if not client: return {'status':'not_connected'}
                mower_id = self.snapshot['mower']['id']
                if mower_id not in {m['id'] for m in self.mowers}:
                    raise ValueError('Select a mower from the connected account.')
            activation=self.store.latest_profile_activation(mower_id)
            if not download:
                status='profile_refresh_required' if activation else 'not_downloaded'
                return self._current_site_map(mower_id) or {'status':status}
            if not activation:
                return self.maps.save(mower_id,self.map_fetcher(client,mower_id))
            before=read_current_profile(client,mower_id)
            if not before:
                raise MapError('The current profile is unavailable. Check the profile before downloading its map.')
            raw=self.map_fetcher(client,mower_id)
            after=read_current_profile(client,mower_id)
            checked=self._record_profile_check(activation,after)
            if not after or before['profile_id']!=after['profile_id']:
                raise MapError('The current profile changed while reading its map. Download again when the profile is ready.')
            if checked['profile_verification']['matches'] and not (activation.get('profile_verification') or {}).get('matches'):
                self._refresh_profile_snapshot(client,mower_id,activation['id'])
            return self.maps.save(mower_id,raw,profile_context(checked))

    def map_locations(self):
        with self.lock:
            if not self.client: return {'status':'not_connected','markers':[]}
            snapshot=self.snapshot
            if snapshot['mower']['id'] not in {m['id'] for m in self.mowers}: raise ValueError('Select a mower from this account.')
        site=self._current_site_map(snapshot['mower']['id'])
        result=self.locations.view(snapshot,site)
        return {**result,'configured':self.location_bridge.configured(snapshot),'busy':self.location_bridge.busy,
                'last_error':self.location_errors.get(snapshot['mower']['id'])}

    def epos_status(self):
        with self.lock:
            if not self.client:
                return {'status':'not_connected'}
            snapshot=self.snapshot
            if snapshot['mower']['id'] not in {m['id'] for m in self.mowers}:
                raise ValueError('Select a mower from this account.')
            return self.locations.epos_status(snapshot)

    def stop_history(self, expected_mower_id):
        with self.lock:
            mower = self.snapshot['mower']
            if not self.client or mower['id'] != expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('Select the connected mower before reviewing stop history.')
            serial = serial_number(mower.get('serial_number'))
        return stop_trace.history(self.collector_uploads, expected_mower_id, serial,
                                  self.store.commands(expected_mower_id))

    def native_start_requirements(self,expected_mower_id):
        with self.lock:
            if not self.client:
                return {'status':'not_connected'}
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Review its start requirements again.')
            return self.start_requirements.view(snapshot)

    def saved_firmware_inventory(self,expected_mower_id):
        with self.lock:
            if not self.client:
                return {'status':'not_connected'}
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its firmware report.')
            return self.firmware_inventory.view(snapshot)

    def saved_health(self,expected_mower_id):
        with self.lock:
            if not self.client:return {'status':'not_connected'}
            if self.snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its health report.')
            return self.health.view(self.snapshot)

    def saved_native_settings(self,expected_mower_id):
        with self.lock:
            if not self.client:return {'status':'not_connected'}
            if self.snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its settings report.')
            return self.native_settings.view(self.snapshot)

    def saved_security(self,expected_mower_id):
        with self.lock:
            if not self.client:return {'status':'not_connected'}
            if self.snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its security report.')
            return self.security.view(self.snapshot)

    def saved_connectivity(self,expected_mower_id):
        with self.lock:
            if not self.client:return {'status':'not_connected'}
            if self.snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its connection report.')
            return self.connectivity.view(self.snapshot)

    def read_connectivity(self,expected_mower_id):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its connection report.')
        record=self.connectivity_bridge.capture(snapshot)
        with self.lock:
            if (not self.client or self.snapshot['mower']['id']!=expected_mower_id or
                serial_number(self.snapshot['mower'].get('serial_number'))!=serial_number(snapshot['mower'].get('serial_number')) or
                expected_mower_id not in {m['id'] for m in self.mowers}):
                raise ValueError('The selected mower changed during the connection read. The saved report was retained.')
            self.connectivity.accept(self.snapshot,record)
            return self.connectivity.view(self.snapshot)

    def saved_firmware_preflight(self,expected_mower_id):
        with self.lock:
            if not self.client:return {'status':'not_connected'}
            if self.snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its firmware checks.')
            return self.firmware_preflight.view(self.snapshot)

    def saved_firmware_jobs(self,expected_mower_id):
        with self.lock:
            if not self.client:return {'status':'not_connected'}
            if self.snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its firmware jobs.')
            return {'status':'ready','mower_id':expected_mower_id,'jobs':[
                {**job,'inspections':self.firmware_inspections.view(job['id'])} for job in self.firmware_jobs.list(expected_mower_id)],
                'native_busy':self.firmware_jobs.busy(),'execution_available':self.firmware_launcher.configured(self.snapshot),
                'wifi_delivery_available':bool(self.firmware_launcher.wifi_configured(self.snapshot)),
                'saved_pin':self.owner_pin_vault.status(self.snapshot),
                'inspection_available':self.firmware_inspection_bridge.configured(self.snapshot)}

    def _firmware_snapshot(self,expected_mower_id):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account first.')
            if self.snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its firmware jobs.')
            return self.snapshot

    def _firmware_job(self,expected_mower_id,job_id,*,require_current_serial=True):
        with self.lock:
            snapshot=self._firmware_snapshot(expected_mower_id);job=self.firmware_jobs.get(job_id)
            if job['mower_id']!=expected_mower_id:raise ValueError('This firmware job belongs to another mower.')
            if require_current_serial and serial_number(snapshot['mower'].get('serial_number'))!=job['serial_number']:
                raise ValueError('The selected mower serial changed. Review its current hardware before a nearby operation.')
            return job

    def review_firmware_job(self,expected_mower_id,nonce,mode):
        with self.lock:
            snapshot=self._firmware_snapshot(expected_mower_id)
            if not self.firmware_launcher.configured(snapshot):raise ValueError('The fixed firmware worker is not configured on this PC.')
            self.firmware_jobs.review(snapshot,nonce,mode,self.firmware_preflight.view(snapshot))
            return self.saved_firmware_jobs(expected_mower_id)

    def review_wifi_delivery(self,expected_mower_id,nonce,mode,network):
        with self.lock:
            snapshot=self._firmware_snapshot(expected_mower_id)
            if not self.firmware_launcher.wifi_configured(snapshot):raise ValueError('The fixed Wi-Fi delivery worker is not configured on this PC.')
            self.firmware_jobs.review(snapshot,nonce,mode,self.firmware_preflight.view(snapshot),
                operation='wifi_delivery',network=network)
            return self.saved_firmware_jobs(expected_mower_id)

    def start_firmware_job(self,expected_mower_id,job_id,revision,*,safe_space,pico_detached,keep_stopped,
            operation='install',pin=None,remember_pin=False):
        job=self._firmware_job(expected_mower_id,job_id)
        if job.get('operation','install')!=operation:raise ValueError('This job belongs to a different reviewed firmware action.')
        if job['status']!='review':return self.saved_firmware_jobs(expected_mower_id)
        # Reserve while the ordinary native gate is held, then release it for
        # the child. The durable reservation excludes readers during handoff.
        with self.location_bridge.lock:
            with self.lock:
                snapshot=self._firmware_snapshot(expected_mower_id)
                self._firmware_job(expected_mower_id,job_id)
                if not self.firmware_launcher.configured(snapshot):raise ValueError('The fixed firmware worker is not configured on this PC.')
                if operation=='logger':
                    validate_pin(pin)
                elif operation=='wifi_delivery':
                    if not self.firmware_launcher.wifi_configured(snapshot):raise ValueError('The Wi-Fi delivery worker is not configured on this PC.')
                    if type(remember_pin) is not bool:raise ValueError('Choose whether to save the mower PIN.')
                    if pin is None:pin=self.owner_pin_vault.load(snapshot)
                    if pin is not None:validate_pin(pin)
                claim=self.firmware_jobs.reserve(job_id,revision,safe_space=safe_space,
                    pico_detached=pico_detached,keep_stopped=keep_stopped)
        if claim['claimed']:
            try:
                if operation=='logger':self.firmware_launcher.launch_logger(claim['job'],claim['lease'],pin)
                elif operation=='wifi_delivery':self.firmware_launcher.launch_wifi(claim['job'],claim['lease'],pin,remember_pin)
                else:self.firmware_launcher.launch(claim['job'],claim['lease'])
            except (OSError,RuntimeError):
                # The child may have received its lease. Never infer that no
                # command ran or launch another process after an ambiguous handoff.
                return {**self.saved_firmware_jobs(expected_mower_id),'handoff_uncertain':True}
        return self.saved_firmware_jobs(expected_mower_id)

    def cancel_unstarted_firmware_job(self,expected_mower_id,job_id,revision):
        self._firmware_job(expected_mower_id,job_id,require_current_serial=False)
        self.firmware_jobs.cancel_unstarted(job_id,revision)
        return self.saved_firmware_jobs(expected_mower_id)

    def inspect_firmware_job(self,expected_mower_id,job_id,revision,nonce):
        snapshot=self._firmware_snapshot(expected_mower_id);job=self._firmware_job(expected_mower_id,job_id)
        if job.get('operation')=='logger':
            raise ValueError('Use the independent logger image check for this update.')
        with self.store.connect() as db:old=db.execute('SELECT 1 FROM firmware_inspections WHERE id=?',(nonce,)).fetchone()
        if old:
            previous=self.firmware_inspections.get(nonce)
            if previous['job_id']!=job_id or previous['expected_revision']!=revision:
                raise ValueError('This inspection ID belongs to another request.')
            return self.saved_firmware_jobs(expected_mower_id)
        if job['status'] not in ('running','uncertain') or job['revision']!=revision:
            raise ValueError('Reload the current started or unresolved firmware job before inspection.')
        self.firmware_inspection_bridge.capture(snapshot,job,nonce)
        self._firmware_job(expected_mower_id,job_id)
        return self.saved_firmware_jobs(expected_mower_id)

    def close_firmware_job_before_activation(self,expected_mower_id,job_id,revision):
        job=self._firmware_job(expected_mower_id,job_id,require_current_serial=False)
        if job['status']=='not_activated' and job.get('last_error')=='closed_before_activation':
            return self.saved_firmware_jobs(expected_mower_id)
        local_lock=self.location_bridge.lock.thread_lock
        if not local_lock.acquire(blocking=False):raise LocationError('A nearby operation is active. No job was closed.')
        try:
            with NativeFileMutex(self.store.path.parent/'native-activity.lock') as guard:
                self._firmware_job(expected_mower_id,job_id,require_current_serial=False)
                self.firmware_jobs.close_before_activation(job_id,revision,guard)
        finally:local_lock.release()
        return self.saved_firmware_jobs(expected_mower_id)

    def read_firmware_preflight(self,expected_mower_id):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its firmware checks.')
        record=self.firmware_preflight_bridge.capture(snapshot)
        with self.lock:
            if (not self.client or self.snapshot['mower']['id']!=expected_mower_id or
                serial_number(self.snapshot['mower'].get('serial_number'))!=serial_number(snapshot['mower'].get('serial_number')) or
                expected_mower_id not in {m['id'] for m in self.mowers}):
                raise ValueError('The selected mower changed during the firmware checks. The saved report was retained.')
            self.firmware_preflight.accept(self.snapshot,record)
            return self.firmware_preflight.view(self.snapshot)

    def read_security(self,expected_mower_id):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its security report.')
        record=self.security_bridge.capture(snapshot)
        with self.lock:
            if (not self.client or self.snapshot['mower']['id']!=expected_mower_id or
                serial_number(self.snapshot['mower'].get('serial_number'))!=serial_number(snapshot['mower'].get('serial_number')) or
                expected_mower_id not in {m['id'] for m in self.mowers}):
                raise ValueError('The selected mower changed during the security read. The saved report was retained.')
            self.security.accept(self.snapshot,record)
            return self.security.view(self.snapshot)

    def _native_spot_target(self,expected_mower_id):
        if not self.client:raise ValueError('Connect the mower account before changing a native setting.')
        snapshot=self.snapshot;mid=snapshot['mower']['id']
        if mid!=expected_mower_id or mid not in {m['id'] for m in self.mowers}:
            raise ValueError('The selected mower changed. Review its native settings.')
        return snapshot

    def _native_spot_response(self,nonce,snapshot):
        try:report=self.native_settings.view(snapshot)
        except (ValueError,LocationError,OSError):report=None
        return {**self.view(),'native_settings_update':{'command_id':nonce,'report':report}}

    def change_native_spot_sensitivity(self,nonce,expected_mower_id,params):
        request_id(nonce);validate_native_spot(params)
        with self.io_lock:
            with self.lock:snapshot=self._native_spot_target(expected_mower_id)
            claimed,operation=self.store.claim_command({'id':nonce,'kind':NATIVE_SPOT_KIND,'params':params,
                'mower_id':expected_mower_id,'created_at':utc_now(),'status':'preparing',
                'message':'Checking the nearby mower before one sensitivity change.','verification':None})
            if claimed:
                self.store.update_command(nonce,status='submitting',message='Reading the nearby mower and submitting at most once.')
                try:
                    raw=self.settings_bridge.change_sensitivity(snapshot,nonce,params)
                    try:result=decode_native_change(raw,snapshot,nonce,params)
                    except (ValueError,LocationError,OSError):
                        raise NativeChangeUncertain('The worker result cannot prove the submission outcome.') from None
                except LocationError as error:
                    self.store.update_command(nonce,status='not_sent',message='No change sent. '+str(error))
                except (NativeChangeUncertain,ValueError,OSError):
                    native=observed_verification(None,None,params['value'])
                    self.store.update_command(nonce,status='uncertain',native_verification=native,
                        message='The native change outcome is unknown. Read nearby settings before another edit; nothing was retried.')
                else:
                    self.store.update_command(nonce,**result['command'])
                    if result['snapshot'] is not None:
                        try:self.native_settings.accept(snapshot,result['snapshot'])
                        except (ValueError,LocationError,OSError):
                            native={**result['command']['native_verification'],'requires_read':True}
                            self.store.update_command(nonce,native_verification=native,
                                verification_error='The native readback could not be saved. Read nearby settings again.')
            return self._native_spot_response(nonce,snapshot)

    def verify_native_spot_sensitivity(self,nonce,expected_mower_id):
        request_id(nonce)
        with self.io_lock:
            with self.lock:snapshot=self._native_spot_target(expected_mower_id)
            operation=self.store.command(nonce,expected_mower_id)
            if not operation or operation['kind']!=NATIVE_SPOT_KIND:raise ValueError('Native setting command not found for this mower.')
            try:
                capture=self.settings_bridge.capture(snapshot)
                self.native_settings.accept(snapshot,capture)
                native=observed_verification(capture,serial_number(snapshot['mower'].get('serial_number')),operation['params']['value'],
                    before_value=(operation.get('native_verification') or {}).get('before_value'))
                self.store.update_command(nonce,native_verification=native,verification_error=None)
            except (ValueError,LocationError,OSError):
                self.store.update_command(nonce,verification_error='Could not read the current native setting. The change was not resubmitted.')
            return self._native_spot_response(nonce,snapshot)

    def change_native_operator_setting(self,nonce,expected_mower_id,params,pin=None,remember_pin=False):
        request_id(nonce);validate_operator_setting(params)
        if type(remember_pin) is not bool:raise ValueError('Choose whether to save the mower PIN on this PC.')
        with self.io_lock:
            with self.lock:snapshot=self._native_spot_target(expected_mower_id)
            claimed,_=self.store.claim_command({'id':nonce,'kind':NATIVE_OPERATOR_KIND,'params':params,
                'mower_id':expected_mower_id,'created_at':utc_now(),'status':'preparing',
                'message':'Preparing one nearby owner setting change.','verification':None})
            if not claimed:return self._native_spot_response(nonce,snapshot)
            used_saved=pin is None
            try:
                try:
                    secret=self.owner_pin_vault.load(snapshot) if used_saved else pin
                    if secret is None:raise ValueError('Enter the mower PIN for this setting change.')
                    validate_pin(secret)
                except (ValueError,CredentialError,OSError):
                    self.store.update_command(nonce,status='not_sent',message='No change sent. Enter the mower PIN or replace its saved PIN on this PC.')
                    return self._native_spot_response(nonce,snapshot)
                self.store.update_command(nonce,status='submitting',message='Checking the nearby mower and submitting one owner setting change.')
                try:
                    raw=self.settings_bridge.change_operator_setting(snapshot,nonce,params,secret)
                    try:result=decode_operator_change(raw,snapshot,nonce,params)
                    except Exception:raise NativeChangeUncertain('The owner setting result cannot prove the outcome.') from None
                except LocationError as error:
                    self.store.update_command(nonce,status='not_sent',message='No change sent. '+str(error))
                except Exception:
                    native=observed_operator_setting(None,None,params)
                    self.store.update_command(nonce,status='uncertain',native_verification=native,
                        owner_auth={'status':'uncertain','logout_verified':False,'saved_pin':False,'used_saved_pin':used_saved},
                        message='The owner setting outcome is unknown. Read nearby settings; nothing was retried.')
                    if used_saved:self.owner_pin_vault.forget(snapshot)
                else:
                    command=result['command'];owner={**command['owner_auth'],'used_saved_pin':used_saved}
                    if remember_pin and owner['status']=='verified' and owner['logout_verified']:
                        try:self.owner_pin_vault.save(snapshot,secret);owner['saved_pin']=True
                        except (CredentialError,OSError,ValueError):command['credential_error']='The PIN could not be saved on this PC.'
                    if used_saved and owner['status'] in ('rejected','uncertain'):
                        self.owner_pin_vault.forget(snapshot)
                        command['credential_error']='The unverified saved PIN was forgotten. Enter the PIN before another owner change.'
                    command['owner_auth']=owner;self.store.update_command(nonce,**command)
                    if result['snapshot'] is not None:
                        try:self.native_settings.accept(snapshot,result['snapshot'])
                        except (ValueError,LocationError,OSError):
                            native={**command['native_verification'],'requires_read':True}
                            self.store.update_command(nonce,native_verification=native,
                                verification_error='The readback could not be saved. Read nearby settings again.')
                return self._native_spot_response(nonce,snapshot)
            finally:pin=None;secret=None

    def verify_native_operator_setting(self,nonce,expected_mower_id):
        request_id(nonce)
        with self.io_lock:
            with self.lock:snapshot=self._native_spot_target(expected_mower_id)
            operation=self.store.command(nonce,expected_mower_id)
            if not operation or operation['kind']!=NATIVE_OPERATOR_KIND:raise ValueError('Native operator command not found for this mower.')
            try:
                capture=self.settings_bridge.capture(snapshot);self.native_settings.accept(snapshot,capture)
                native=observed_operator_setting(capture,serial_number(snapshot['mower'].get('serial_number')),operation['params'],
                    before_value=(operation.get('native_verification') or {}).get('before_value'))
                self.store.update_command(nonce,native_verification=native,verification_error=None)
            except (ValueError,LocationError,OSError):
                self.store.update_command(nonce,verification_error='Could not read the current native setting. Nothing was resubmitted.')
            return self._native_spot_response(nonce,snapshot)

    def forget_native_owner_pin(self,expected_mower_id):
        with self.io_lock:
            with self.lock:snapshot=self._native_spot_target(expected_mower_id)
            self.owner_pin_vault.forget(snapshot);return self.view()

    def read_native_settings(self,expected_mower_id):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its settings report.')
        record=self.settings_bridge.capture(snapshot)
        with self.lock:
            if (not self.client or self.snapshot['mower']['id']!=expected_mower_id or
                serial_number(self.snapshot['mower'].get('serial_number'))!=serial_number(snapshot['mower'].get('serial_number')) or
                expected_mower_id not in {m['id'] for m in self.mowers}):
                raise ValueError('The selected mower changed during the settings read. The saved report was retained.')
            self.native_settings.accept(self.snapshot,record)
            return self.native_settings.view(self.snapshot)

    def read_health(self,expected_mower_id):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its health report.')
        record=self.health_bridge.capture(snapshot)
        with self.lock:
            if (not self.client or self.snapshot['mower']['id']!=expected_mower_id or
                serial_number(self.snapshot['mower'].get('serial_number'))!=serial_number(snapshot['mower'].get('serial_number')) or
                expected_mower_id not in {m['id'] for m in self.mowers}):
                raise ValueError('The selected mower changed during the health read. The saved report was retained.')
            self.health.accept(self.snapshot,record)
            return self.health.view(self.snapshot)

    def read_firmware_inventory(self,expected_mower_id):
        with self.lock:
            if not self.client:
                raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Reload its firmware report.')
        record=self.inventory_bridge.capture(snapshot)
        with self.lock:
            if (not self.client or self.snapshot['mower']['id']!=expected_mower_id or
                serial_number(self.snapshot['mower'].get('serial_number'))!=serial_number(snapshot['mower'].get('serial_number')) or
                expected_mower_id not in {m['id'] for m in self.mowers}):
                raise ValueError('The selected mower changed during the inventory read. The saved report was retained.')
            self.firmware_inventory.accept(self.snapshot,record)
            return self.firmware_inventory.view(self.snapshot)

    def read_native_start_requirements(self,expected_mower_id):
        with self.lock:
            if not self.client:
                raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Review its start requirements again.')
        record=self.start_bridge.capture(snapshot)
        with self.lock:
            if (not self.client or self.snapshot['mower']['id']!=expected_mower_id or
                serial_number(self.snapshot['mower'].get('serial_number'))!=serial_number(snapshot['mower'].get('serial_number'))):
                raise ValueError('The selected mower changed during the nearby read. The saved report was retained.')
            self.start_requirements.accept(self.snapshot,record)
            return self.start_requirements.view(self.snapshot)

    def read_epos_status(self,expected_mower_id):
        with self.lock:
            client,snapshot=self.client,self.snapshot
            if not client:
                raise ValueError('Connect the mower account first.')
            if snapshot['mower']['id']!=expected_mower_id or expected_mower_id not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Review it before reading nearby EPOS status.')
        record=self.location_bridge.capture(snapshot)
        with self.lock:
            if self.client is not client or self.snapshot['mower']['id']!=expected_mower_id:
                raise LocationError('The selected mower changed during the read. The saved EPOS status was retained.')
            self.locations.accept_epos_status(self.snapshot,record)
            return self.locations.epos_status(self.snapshot)

    def map_revisions(self,before=None,after=None,expected_mower_id=None):
        with self.io_lock:
            with self.lock:
                if not self.client:
                    if before is not None:raise ValueError('Connect the account before comparing saved maps.')
                    return {'status':'not_connected','versions':[]}
                mid=self.snapshot['mower']['id']
                if mid not in {m['id'] for m in self.mowers} or expected_mower_id is not None and expected_mower_id!=mid:
                    raise ValueError('The selected mower changed. Reload its saved maps.')
            if before is None:return {'status':'ready',**revisions(self.maps,mid)}
            return {'status':'ready','mower_id':mid,**compare_maps(read_revision(self.maps,mid,before),read_revision(self.maps,mid,after))}

    def ground_notes(self):
        with self.io_lock:
            with self.lock:source,mid=self.snapshot['source'],self.snapshot['mower']['id']
            return self.notes.list(source,mid,self._current_site_map(mid) if source=='cloud' else None)

    def fault_reports(self):
        with self.io_lock:
            with self.lock:
                if not self.client:return {'status':'not_connected','reports':[]}
                snapshot=self.snapshot;mid=snapshot['mower']['id']
                if mid not in {m['id'] for m in self.mowers}:raise ValueError('Select a mower from the connected account.')
            cache=self.store.detail(mid,'messages','');self.message_archive.index_cache(mid,cache)
            site=self._current_site_map(mid)
            registration=self.locations.for_site(snapshot,site)
            result=fault_map(snapshot,site,registration,self.message_archive.recent(mid))
            result['native_reports']=collector_map_activity(snapshot,site,registration,self.collector_uploads)['incidents']
            if any(r['category']=='other' for r in result['native_reports']):
                result['categories']=[*result['categories'],{'id':'other','label':'Other logged faults','codes':[]}]
            result['messages_read_at']=(cache or {}).get('observed_at')
            return result

    def full_message_archive(self):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account before exporting saved messages.')
            mid=self.snapshot['mower']['id']
        self.message_archive.index_cache(mid,self.store.detail(mid,'messages',''))
        return self.message_archive.iterate(mid)

    def save_ground_note(self,entry,expected_mower_id,expected_source,expected_map_sha256,expected_revision):
        with self.io_lock:
            with self.lock:
                mid=self.snapshot['mower']['id']
                if not self.client or expected_source!='cloud' or expected_mower_id!=mid or mid not in {m['id'] for m in self.mowers}:
                    raise ValueError('The selected mower changed. No ground note was saved.')
            site=self._current_site_map(mid)
            if not site or site['source_sha256']!=expected_map_sha256:raise ValueError('The exported map changed. Refresh before saving this note.')
            self.notes.save('cloud',mid,site,entry,expected_revision)
            return self.notes.list('cloud',mid,site)

    def remove_ground_note(self,note_id,expected_mower_id,expected_source,expected_revision):
        with self.io_lock:
            with self.lock:
                mid=self.snapshot['mower']['id']
                if not self.client or expected_source!='cloud' or expected_mower_id!=mid or mid not in {m['id'] for m in self.mowers}:
                    raise ValueError('The selected mower changed. No ground note was removed.')
            self.notes.remove('cloud',mid,note_id,expected_revision)
            return self.notes.list('cloud',mid,self._current_site_map(mid))

    def telemetry(self):
        with self.lock:
            if not self.client:return {'status':'not_connected','samples':[]}
            snapshot=self.snapshot;mid=snapshot['mower']['id']
            if mid not in {m['id'] for m in self.mowers}:raise ValueError('Select a mower from this account.')
        site=self._current_site_map(mid);result=self.native_telemetry.view(mid,site['source_sha256'] if site else None)
        result.update(configured=self.telemetry_bridge.configured(snapshot),busy=self.telemetry_bridge.busy,last_error=self.telemetry_errors.get(mid))
        try:
            result['onboard_uploads'] = {'status':'waiting_for_upload'}
            if self.onboard_telemetry.path.is_file():
                frame = verified_frame(snapshot, site, self.locations.read(mid))
                result['onboard_uploads'] = self.onboard_telemetry.upload_status(mid, frame)
        except sqlite3.Error:
            result['onboard_uploads'] = {'status':'unavailable'}
        return result

    def read_native_telemetry(self,expected_mower_id,expected_map_sha256,*,wheels=False):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot;mid=snapshot['mower']['id']
            if mid!=expected_mower_id or mid not in {m['id'] for m in self.mowers}:raise ValueError('The selected mower changed. Review it before reading sensors.')
        site=self._current_site_map(mid)
        if not site or site['source_sha256']!=expected_map_sha256:raise ValueError('The saved map changed. Refresh before reading sensors.')
        try:
            record=self.telemetry_bridge.capture(snapshot,wheels=True) if wheels else self.telemetry_bridge.capture(snapshot)
            with self.lock:
                if not self.client or self.snapshot['mower']['id']!=mid:raise ValueError('The selected mower changed during capture. No samples were imported.')
                current=self.snapshot
            latest_site=self._current_site_map(mid)
            if not latest_site or latest_site['source_sha256']!=site['source_sha256']:raise ValueError('The saved map changed during capture. No samples were imported.')
            decoded=self.native_telemetry.accept(current,latest_site,self.locations.for_site(current,latest_site),record)
        except (ValueError,LocationError) as error:
            self.telemetry_errors[mid]=str(error);raise
        self.telemetry_errors[mid]='Capture stopped early; complete samples were retained. No retry was sent.' if decoded['status']=='partial' else None
        return self.telemetry()

    def full_native_telemetry(self,expected_mower_id):
        with self.lock:
            if not self.client:raise ValueError('Connect the mower account before exporting native telemetry.')
            mid=self.snapshot['mower']['id']
            if mid!=expected_mower_id:raise ValueError('The selected mower changed before native export.')
        return self.native_telemetry.iterate(mid)

    def _native_map_target(self, expected_mower_id, expected_map_sha256):
        with self.lock:
            snapshot = self.snapshot
            mid = snapshot['mower']['id']
            if not self.client or mid != expected_mower_id or mid not in {item['id'] for item in self.mowers}:
                raise ValueError('The selected mower changed. Refresh the map.')
        site = self._current_site_map(mid)
        if not site or site['source_sha256'] != expected_map_sha256:
            raise ValueError('The saved map changed. Refresh the map.')
        return snapshot,site,self.locations.for_site(snapshot,site)

    def terrain(self, expected_mower_id, expected_map_sha256, calibration=None):
        with self.io_lock:
            snapshot,site,registration = self._native_map_target(expected_mower_id,expected_map_sha256)
            registration=self.locations.for_site(snapshot,site)
            if calibration is not None:
                self.terrain_survey.calibrate(snapshot,*calibration,site=site,registration=registration)
            result=self.terrain_survey.view(snapshot,site,registration)
            result['historical_tilt']=collector_tilt_view(snapshot,site,registration,self.collector_uploads,result['calibration'])
            return result

    def satellite_searches(self, expected_mower_id, expected_map_sha256, from_day=None, through_day=None):
        with self.io_lock:
            snapshot,site,registration = self._native_map_target(expected_mower_id,expected_map_sha256)
            return satellite_search_map(snapshot,site,registration,self.activity_log,self.native_telemetry,from_day,through_day)

    def motion_replay_windows(self, expected_mower_id, expected_map_sha256, expected_revision=None):
        with self.io_lock:
            snapshot,site,registration = self._native_map_target(expected_mower_id,expected_map_sha256)
            calibration = self.terrain_survey.calibration(snapshot['mower'])
            if expected_revision is not None and expected_revision!=(calibration or {}).get('revision'):
                raise ValueError('The heading calibration changed. Refresh the terrain survey.')
            return saved_replay_windows(snapshot,site,registration,calibration,self.native_telemetry)

    def fault_episodes(self, expected_mower_id, expected_map_sha256, from_day=None, through_day=None):
        with self.io_lock:
            snapshot,site,registration = self._native_map_target(expected_mower_id,expected_map_sha256)
            return fault_episode_map(snapshot,site,registration,self.activity_log,self.native_telemetry,from_day,through_day)

    def coverage(self, expected_mower_id, expected_map_sha256, calibration=None):
        with self.io_lock:
            snapshot,site,registration = self._native_map_target(expected_mower_id,expected_map_sha256)
            if calibration is not None:
                self.cutting_coverage.calibrate(snapshot,site,registration,*calibration)
            result=self.cutting_coverage.view(snapshot,site,registration)
            result['recorded_activity']=collector_map_activity(snapshot,site,registration,self.collector_uploads)
            result['visitation']=collector_visits(snapshot,site,registration,self.collector_uploads)
            return result

    def coverage_comparison(self, expected_mower_id, expected_map_sha256, a_map_sha256, window_a, window_b):
        with self.io_lock:
            snapshot,site,registration = self._native_map_target(expected_mower_id,expected_map_sha256)
            earlier = read_revision(self.maps,expected_mower_id,a_map_sha256) if a_map_sha256 and a_map_sha256!=expected_map_sha256 else site
            return self.cutting_coverage.compare(snapshot,site,registration,earlier,window_a,window_b)

    def saved_collector_logs(self, expected_mower_id, file_sha256=None):
        with self.io_lock:
            with self.lock:
                if not self.client:
                    raise ValueError('Connect the mower account to view its saved collector files.')
                mower = self.snapshot['mower']
                mid = mower['id']
                if mid != expected_mower_id or mid not in {item['id'] for item in self.mowers}:
                    raise ValueError('The selected mower changed. Reload the saved files.')
            serial = serial_number(mower.get('serial_number'))
            if serial is None:
                raise ValueError('The selected mower has no verified serial in the account.')
            return {'mower_id': mid, 'delivery': self.collector_listener.status(mid),
                    'capacity_percent':self.collector_uploads.capacity_percent(),
                    **saved_logs(self.store, serial, file_sha256, uploads=self.collector_uploads, mower_id=mid)}

    def saved_recovery_reference(self, expected_mower_id):
        with self.io_lock:
            with self.lock:
                if not self.client:
                    raise ValueError('Connect the mower account to view its saved recovery reference.')
                mid = self.snapshot['mower']['id']
                if mid != expected_mower_id or mid not in {item['id'] for item in self.mowers}:
                    raise ValueError('The selected mower changed. Reload its saved recovery reference.')
            return read_reference(self.store.path.parent, mid)

    def full_onboard_telemetry(self, expected_mower_id):
        with self.lock:
            if not self.client:
                raise ValueError('Connect the mower account before exporting onboard telemetry.')
            mid = self.snapshot['mower']['id']
            if mid != expected_mower_id or mid not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed before onboard export.')
        if not self.onboard_telemetry.path.is_file():
            return iter(())
        try:
            self.onboard_telemetry.upload_status(mid)
        except sqlite3.Error:
            raise ValueError('The saved onboard upload database is unavailable.') from None
        return self.onboard_telemetry.iterate(mid)

    def read_map_locations(self,expected_mower_id):
        with self.lock:
            if not self.client: raise ValueError('Connect the mower account first.')
            snapshot=self.snapshot
            mid=snapshot['mower']['id']
            if mid!=expected_mower_id or mid not in {m['id'] for m in self.mowers}:
                raise ValueError('The selected mower changed. Review it before reading nearby positions.')
        site=self._current_site_map(mid)
        if not site: raise ValueError('Download the EPOS map before reading nearby positions.')
        try:
            record=self.location_bridge.capture(snapshot)
            with self.lock:
                if not self.client or self.snapshot['mower']['id']!=mid:
                    raise LocationError('The selected mower changed during the read. No overlay was replaced.')
                snapshot=self.snapshot
            current_site=self._current_site_map(mid)
            if not current_site or current_site['source_sha256']!=site['source_sha256']:
                raise LocationError('The exported map changed during the read. Read nearby positions again.')
            self.locations.accept(snapshot,current_site,record)
        except LocationError as error:
            with self.lock: self.location_errors[mid]=str(error)
            raise
        with self.lock: self.location_errors[mid]=None
        return self.map_locations()

    def _schedule_event_target(self, expected_mower_id):
        mid=self.snapshot['mower']['id']
        if not self.client or mid!=expected_mower_id or mid not in {m['id'] for m in self.mowers}:
            raise ValueError('Select the same mower in the connected account.')
        return mid

    def schedule_event_list(self):
        with self.lock:
            if not self.client: return {'status':'not_connected','events':[]}
            mid=self._schedule_event_target(self.snapshot['mower']['id'])
            return {'status':'ready','mower_id':mid,'check_error':self.schedule_event_error,
                    **self.schedule_events.list(mid)}

    def create_schedule_event(self,event_id,expected_mower_id,values):
        with self.lock:
            mid=self._schedule_event_target(expected_mower_id)
            self.schedule_events.add(event_id,mid,values,stamp(utc_now()))
            return self.schedule_event_list()

    def cancel_schedule_event(self,event_id,expected_mower_id):
        with self.lock:
            mid=self._schedule_event_target(expected_mower_id)
            self.schedule_events.cancel(event_id,mid,stamp(utc_now()))
            return self.schedule_event_list()

    def set_automation_paused(self, paused, expected_revision):
        return self.store.set_automation_paused(paused,expected_revision,utc_now())

    def weather_rule(self,expected_mower_id):
        with self.lock:
            mid=self._schedule_event_target(expected_mower_id)
            return {**self.weather_rules.read(mid),'check_error':self.weather_check_error}

    def save_weather_rule(self,expected_mower_id,revision,values):
        with self.lock:
            mid=self._schedule_event_target(expected_mower_id)
            return self.weather_rules.save(mid,revision,values)

    def preview_weather_rule(self,expected_mower_id,values):
        rule=validate_rule(values)
        with self.lock:
            mid=self._schedule_event_target(expected_mower_id)
            client=self.client
        try:
            document=self.forecast_fetcher(rule['latitude'],rule['longitude'])
            checked=stamp(utc_now())
            result=assess_forecast(rule,document,checked)
        except WeatherError as error:
            raise ApiError(str(error)) from error
        with self.lock:
            if self.client is not client:
                raise ValueError('The connected account changed during the forecast check.')
            self._schedule_event_target(mid)
        return {**result,'mower_id':mid,'checked_at':checked.isoformat()}

    def _growth_target(self,expected_mower_id,area_id):
        mid=self._schedule_event_target(expected_mower_id)
        validate_detail('calendar',area_id)
        if self.snapshot['capabilities'].get('workAreas') is True:
            if area_id is None or sum(area.get('workAreaId')==area_id for area in self.snapshot['work_areas'])!=1:
                raise ValueError('Choose an existing work area before adjusting its schedule.')
        elif area_id is not None:
            raise ValueError('This mower does not advertise work-area schedules.')
        return mid

    def growth_profile(self,expected_mower_id,area_id):
        with self.lock:
            mid=self._growth_target(expected_mower_id,area_id)
            document=self.growth_profiles.read(mid,area_id)
            weather=self.weather_rules.read(mid)['rule']
            point={key:weather[key] for key in ('latitude','longitude')} if weather else None
            return {**document,'forecast_point':point}

    def save_growth_profile(self,expected_mower_id,area_id,revision,values,tasks):
        with self.lock:
            mid=self._growth_target(expected_mower_id,area_id)
            return self.growth_profiles.save(mid,area_id,revision,values,tasks,utc_now())

    def preview_growth(self,expected_mower_id,area_id,revision):
        with self.lock:
            mid=self._growth_target(expected_mower_id,area_id)
            client=self.client
            saved=self.growth_profiles.read(mid,area_id)
            profile=saved['profile']
            if not profile or type(revision) is not int or revision!=saved['revision']:
                raise ValueError('Load the current growth profile before checking the forecast.')
        try:
            document=self.growth_fetcher(profile['latitude'],profile['longitude'])
            result=assess_growth(profile,document,stamp(utc_now()))
        except WeatherError as error:
            raise ApiError(str(error)) from error
        with self.lock:
            if self.client is not client:
                raise ValueError('The connected account changed during the forecast check.')
            self._growth_target(mid,area_id)
            if self.growth_profiles.read(mid,area_id)['revision']!=revision:
                raise ValueError('The growth profile changed during the forecast check. Reload it before previewing.')
        return {**result,'mower_id':mid,'area_id':area_id,'revision':revision}

    def run_due_weather_check(self):
        if self.stop_event.is_set():
            return
        with self.lock:
            client=self.client
            mower_ids=[m['id'] for m in self.mowers]
        if not client:
            return
        check=self.weather_rules.claim_due(mower_ids,stamp(utc_now()))
        if not check:
            return
        rule=check['rule']
        result,error=None,None
        try:
            document=self.forecast_fetcher(rule['latitude'],rule['longitude'])
            result=assess_forecast(rule,document,stamp(utc_now()))
        except WeatherError as failure:
            error=str(failure)
        with self.lock:
            if self.client is not client or self.stop_event.is_set():
                error='The account or PC service changed during the forecast check.'
            self.weather_rules.finish(check,result,stamp(utc_now()),error)

    def run_due_schedule_event(self):
        with self.io_lock:
            if self.stop_event.is_set(): return
            with self.lock:
                client=self.client
                mower_ids=[m['id'] for m in self.mowers]
            if not client: return
            due=self.schedule_events.claim_due(mower_ids,stamp(utc_now()))
            if not due: return
            event,operation=due
            try:
                self._execute_command(client,operation,scheduled_event=event)
            except Exception:
                self.store.mark_interrupted_commands(operation['id'])
                raise

    def command(self, nonce, kind, params, expected_mower_id=None):
        request_id(nonce)
        validate_command(kind, params)
        with self.io_lock:
            with self.lock:
                if not self.client: raise ValueError('Connect a real mower before sending a command.')
                client, mid = self.client, self.snapshot['mower']['id']
                if mid not in {m['id'] for m in self.mowers}: raise ValueError('Select a mower from this account.')
                if expected_mower_id is not None and expected_mower_id != mid:
                    raise ValueError('The selected mower changed. Review the current mower before sending a command.')
            claimed, operation = self.store.claim_command({'id':nonce, 'kind':kind, 'params':params,
                'mower_id':mid, 'created_at':utc_now(), 'status':'preparing', 'message':'Checking current mower status.',
                'verification':None})
            if claimed: self._execute_command(client,operation)
            return self.view()

    def _execute_command(self,client,operation,scheduled_event=None):
        """Execute a command reserved by this caller while it holds io_lock."""
        nonce,kind,params,mid=(operation[key] for key in ('id','kind','params','mower_id'))
        previous_id = params['expected_exception_id'] if kind==SCHEDULE_EXCEPTION else None
        previous_exception = self.store.command(previous_id,mid) if previous_id else None
        try:
            fresh = read_snapshot(client, mid)
            if scheduled_event:
                if self.stop_event.is_set(): raise ValueError('The PC service is shutting down.')
                if problem:=window_problem(scheduled_event,stamp(fresh['observed_at'])): raise ValueError(problem)
            detail=None
            context=self._checked_profile_context(client,mid) if kind in PROFILE_SCOPED_COMMANDS else None
            if kind in ('SetCalendar','SetArea'):
                detail=read_detail(client,mid,'calendar' if kind=='SetCalendar' else 'work-area',params['area_id'])
            elif kind=='SetStayOutZone':
                detail=read_detail(client,mid,'zones')
            elif kind in PROFILE_COMMANDS:
                detail=read_detail(client,mid,'profiles')
            elif kind==maintenance_point.KIND:
                detail=maintenance_point.read_resource(client,fresh)
            plan = command_plan(kind,params,fresh,detail,fingerprint(context) if context else None)
            if kind in PROFILE_EDITS:
                current=read_current_profile(client,mid)
                if not current or current['profile_id']!=plan['profile_before']['current_profile_id']:
                    raise ValueError('The current profile changed or is unavailable. Refresh the list before trying again.')
            if previous_exception:
                before = previous_exception.get('before') or {}
                phase = park_phase(fresh,before,None)
                submitted = previous_exception.get('submitted_at')
                if (phase in ('offline','stale','unknown')
                    or submitted and fresh['source_timestamp'] <= int(stamp(submitted).timestamp()*1000)):
                    raise ValueError('A newer mower report is needed to check the previous exception.')
            self.activity_log.observe(fresh)
            with self.lock:
                if self.snapshot['mower']['id']==mid: self.snapshot=fresh
            details={key:plan[key] for key in ('parking_minutes','profile_before') if key in plan}
            if scheduled_event:
                if not self.store.begin_automated_submission(nonce,operation['automation_revision'],fresh,**details):
                    return
            else:
                self.store.update_command(nonce,before=fresh,status='submitting',message='Submitting once to Husqvarna.',**details)
        except ValueError as error:
            self.store.update_command(nonce, status='not_sent', message='No change sent. '+str(error))
            return
        except ApiError:
            self.store.update_command(nonce, status='not_sent', message='The fresh status/capability check failed. No command was sent.')
            return
        try:
            status, response = maintenance_point.submit(client,plan) if kind==maintenance_point.KIND else client.request(plan['method'], plan['path'], plan['body'])
        except ApiError as error:
            status = getattr(error,'http_status',None)
            rejected = status is not None and 400 <= status < 500
            self.store.update_command(nonce, status='rejected' if rejected else 'uncertain', http_status=status,
                message='Husqvarna rejected the request. It was not retried.' if rejected else
                        'The submission outcome is unknown. Inspect current status before another command; nothing was retried.')
            return
        returned=response_profile_id(response) if kind in (CREATE_PROFILE,RENAME_PROFILE) else None
        conflict=returned is not None and conflicting_profile_response(kind,params,plan,returned)
        accepted=(status in (200,202,204) if kind==maintenance_point.KIND else status==plan.get('accepted_status',202)) and not conflict
        message='Unexpected cloud response. Inspect status before another command.'
        if accepted:
            message='Accepted by Husqvarna. Waiting for the reported result.'
        elif conflict:
            message='Husqvarna returned a different profile than expected. Review the latest list.'
        self.store.update_command(nonce, status='accepted' if accepted else 'uncertain', http_status=status,
            message=message,submitted_at=utc_now(),**({'profile_response_id':returned} if returned is not None else {}))
        self._verify_command(client,nonce,mid)

    def details(self, kind, key=None, download=False):
        validate_detail(kind,key)
        with self.io_lock:
            with self.lock:
                if not self.client: return {'status':'not_connected'}
                mid,client=self.snapshot['mower']['id'],self.client
                if mid not in {m['id'] for m in self.mowers}: raise ValueError('Select a mower from this account.')
            cached=self.store.detail(mid,kind,str(key) if key is not None else '')
            if kind=='messages':self.message_archive.index_cache(mid,cached)
            context=profile_context(self.store.latest_profile_activation(mid)) if kind in ('calendar','work-area','zones','profiles') else None
            if not download:
                if not cached or cached.get('profile_context')!=context:
                    return {'status':'not_downloaded'}
                if kind=='profiles':
                    return {**cached,'data':{**cached['data'],'review':review_profiles(cached['data'])}}
                return cached
            if context and kind!='profiles':
                context=self._checked_profile_context(client,mid)
            data=read_detail(client,mid,kind,key)
            review=review_profiles(data) if kind=='profiles' else None
            result=self._save_detail(mid,kind,key,data,context)
            if kind=='messages':self.message_archive.index_cache(mid,result)
            return {**result,'data':{**data,'review':review}} if review is not None else result

    def _save_detail(self,mower_id,kind,key,data,context):
        revision=fingerprint(context) if context else None
        result={'status':'ready','kind':kind,'mower_id':mower_id,'observed_at':utc_now(),'data':data,
                'fingerprint':scoped_fingerprint(data,revision)}
        if context:
            result['profile_context']=context
            result['installation_revision']=revision
        self.store.save_detail(mower_id,kind,str(key) if key is not None else '',result)
        return result

    def verify_command(self, nonce):
        request_id(nonce)
        with self.io_lock:
            with self.lock:
                if not self.client: raise ValueError('Connect the mower before checking a command.')
                mid, client = self.snapshot['mower']['id'], self.client
            self._verify_command(client,nonce,mid)
            return self.view()

    def _verify_command(self,client,nonce,mid):
        operation = self.store.command(nonce, mid)
        if not operation: raise ValueError('Command not found for the selected mower.')
        if operation['kind'] in (NATIVE_SPOT_KIND,NATIVE_OPERATOR_KIND):raise ValueError('Check this native setting from its PC nearby-settings control.')
        if operation['kind']=='SetStayOutZone':
            try:
                context=self._checked_profile_context(client,mid)
                if operation['params'].get('expected_installation_revision')!=(fingerprint(context) if context else None):
                    raise ValueError('The current installation changed; this zone result is unconfirmed.')
                data=read_detail(client,mid,'zones')
                zone=checked_zone(data,operation['params']['zone_id'])
                saved=self._save_detail(mid,'zones',None,data,context)
            except (ApiError,ValueError) as error:
                self.store.update_command(nonce,verification_error=str(error) if isinstance(error,ValueError) else
                                          'The zone read failed. The change was not resubmitted.')
            else:
                self.store.update_command(nonce,verification_error=None,verification={
                    'observed_at':saved['observed_at'],'source_timestamp':self.snapshot.get('source_timestamp'),
                    'status':self.snapshot['status'],'newer_source_status':False,
                    'matches':zone['enabled']==operation['params']['enabled'],
                    'zone_enabled':zone['enabled'],'zone_id':zone['id'],
                    'note':'Fresh cloud zone-state readback. This does not prove physical mower motion.'})
            return
        if operation['kind'] in PROFILE_EDITS:
            self._verify_profile_edit(client,mid,operation)
            return
        if operation['kind']==ACTIVATE_PROFILE:
            try:
                profile=read_current_profile(client,mid)
            except ApiError:
                self.store.update_command(nonce,verification_error='Could not read the current profile. Use Check profile status to try again.')
            else:
                checked=self._record_profile_check(operation,profile)
                if checked['profile_verification']['matches']:
                    self._refresh_profile_snapshot(client,mid,nonce)
            return
        try:
            snapshot = read_snapshot(client, mid)
        except ApiError:
            self.store.update_command(nonce, verification_error='The status read failed. The command was not resubmitted.')
        else:
            self.activity_log.observe(snapshot)
            result = verification(operation['kind'], operation['params'], snapshot,
                                  operation.get('before') or {}, operation.get('verification'))
            self.store.update_command(nonce, verification=result, verification_error=None)
            with self.lock:
                if self.snapshot['mower']['id']==mid: self.snapshot=snapshot

    def _verify_profile_edit(self,client,mower_id,operation):
        try:
            data=read_detail(client,mower_id,'profiles')
            review=review_profiles(data)
        except (ApiError,ValueError):
            self.store.update_command(operation['id'],verification_error='Could not read the profile list. Use Check profile status to try again.')
            return
        context=profile_context(self.store.latest_profile_activation(mower_id))
        saved=self._save_detail(mower_id,'profiles',None,data,context)
        check={**profile_edit_verification(operation,review),'observed_at':saved['observed_at']}
        self.store.update_command(operation['id'],profile_verification=check,verification_error=None)

    def _record_profile_check(self,operation,profile):
        key=profile['profile_id'] if profile else None
        check={'profile_id':key,'name':profile['name'] if profile else None,'observed_at':utc_now(),
               'matches':key==operation['params']['profile_id'] if key is not None else None}
        self.store.update_command(operation['id'],profile_verification=check,verification_error=None)
        return {**operation,'profile_verification':check}

    def _refresh_profile_snapshot(self,client,mower_id,command_id):
        try:
            snapshot=read_snapshot(client,mower_id)
        except ApiError:
            self.store.update_command(command_id,verification_error='The profile is current, but the mower report could not be refreshed. Check profile status again.')
            return
        self.activity_log.observe(snapshot)
        with self.lock:
            if self.snapshot['mower']['id']==mower_id:
                self.snapshot=snapshot

    def refresh_status_if_due(self):
        # One shared cloud read for all windows, independent of history recording.
        if not self.io_lock.acquire(blocking=False):
            return
        try:
            with self.lock:
                if not self.client or time.monotonic() < self.status_retry_at:
                    return
                age = (stamp(utc_now()) - stamp(self.snapshot['observed_at'])).total_seconds()
                if 0 <= age < 45:
                    return
            try:
                self.refresh()
            except Exception:
                with self.lock:
                    self.status_failures += 1
                    self.status_retry_at = time.monotonic() + min(600, 60 * 2 ** min(4, self.status_failures - 1))
        finally:
            self.io_lock.release()

    def observe_wifi_fault(self):
        with self.lock:
            if not self.client:
                return
            snapshot = self.snapshot
            mower = snapshot['mower']
        now = datetime.now(timezone.utc)
        tail = stop_trace.fresh_tail(self.collector_uploads, mower['id'], serial_number(mower.get('serial_number')), now)
        self.activity_log.observe_wifi(snapshot, tail, now)

    def _loop(self):
        next_inbox = 0
        while not self.stop_event.wait(1):
            if time.monotonic() >= next_inbox:
                next_inbox = time.monotonic() + 15
                try:
                    self.observe_wifi_fault()
                except (sqlite3.Error, OSError, ValueError, KeyError, IndexError, TypeError):
                    logging.getLogger(__name__).warning('Wi-Fi fault observation unavailable. Check the local inbox.')
            error=None
            try:
                self.run_due_schedule_event()
            except Exception:
                error='The PC service could not check scheduled events. Review the event list.'
            with self.lock:
                self.schedule_event_error=error
                due = self.recording and time.monotonic() >= self.next_record
            if not due:
                self.refresh_status_if_due()
                continue
            try:
                self.record_once()
                with self.lock: self.next_record = time.monotonic() + self.interval
            except Exception:
                with self.lock:
                    self.recording = False
                    self.last_error = 'Recording paused after a failed cloud read. Check the connection before resuming.'

    def _weather_loop(self):
        while not self.stop_event.wait(5):
            error=None
            try:
                self.run_due_weather_check()
            except Exception:
                error='The PC service could not check weather rules.'
            with self.lock:
                self.weather_check_error=error

    def restore_saved(self):
        try:
            self.connect()
        except Exception:
            # One attempt only; failure remains visible until the user retries.
            pass

    def start(self):
        self.store.mark_interrupted_commands()
        self.collector_listener.start()
        self.thread = threading.Thread(target=self._loop, daemon=True, name='mower-recorder')
        self.thread.start()
        self.weather_thread = threading.Thread(target=self._weather_loop, daemon=True, name='weather-checks')
        self.weather_thread.start()
        if self.vault.available:
            self.restore_thread = threading.Thread(target=self.restore_saved, daemon=True, name='cloud-reconnect')
            self.restore_thread.start()

    def close(self):
        self.collector_listener.close()
        self.stop_event.set()
        for worker in (self.thread, self.restore_thread, self.weather_thread):
            if worker: worker.join(timeout=35)
        with self.io_lock:
            self._close_client()
