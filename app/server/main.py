"""Companion service with fixed cloud commands and opt-in phone access."""
from contextlib import asynccontextmanager
from datetime import date
import json
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr, StrictBool, StrictInt, model_validator

from .service import CompanionService, ApiError
from .simulation import mount_simulation
from .receiver_diagnostics import diagnose_receiver
from .store import Store
from .site_map import MapError
from .credentials import CredentialError
from .map_locations import LocationError
from .phone_access import CompanionHosts, PhoneAccess, is_phone_request

APP_ROOT = Path(__file__).resolve().parents[1]


class Credentials(BaseModel):
    key: str | None = Field(default=None, max_length=512)
    secret: SecretStr | None = None


class Recording(BaseModel):
    enabled: bool
    interval_seconds: int = Field(default=60, ge=60, le=3600)


class PhoneStart(BaseModel):
    model_config={'extra':'forbid'}
    address: str = Field(min_length=7,max_length=15)
    port: int = Field(default=8443,ge=1024,le=65535,strict=True)


class PhonePairing(BaseModel):
    model_config={'extra':'forbid'}
    name: str = Field(min_length=1,max_length=60)


class Selection(BaseModel):
    mower_id: str | None = Field(default=None, max_length=128)


class Command(BaseModel):
    model_config = {'extra':'forbid'}
    request_id: str = Field(min_length=36, max_length=36)
    expected_mower_id: str = Field(min_length=1, max_length=128)
    kind: str = Field(max_length=40)
    params: dict = Field(default_factory=dict, max_length=16)


class ScheduleEventTarget(BaseModel):
    model_config = {'extra':'forbid'}
    expected_mower_id: str = Field(min_length=1,max_length=128)


class ScheduleEventCreate(ScheduleEventTarget):
    request_id: str = Field(min_length=36,max_length=36)
    start_at: str = Field(min_length=24,max_length=24)
    end_at: str = Field(min_length=24,max_length=24)
    reason: Literal['event','maintenance','weather','other']
    resume_policy: Literal['timed','manual']
    missed_start: Literal['skip','while_open']


class AutomationControlChange(BaseModel):
    model_config = {'extra':'forbid'}
    paused: bool = Field(strict=True)
    expected_revision: int | None = Field(default=None,ge=0,strict=True)

class WeatherRuleChange(ScheduleEventTarget):
    expected_revision: int = Field(ge=0,strict=True)
    latitude: float = Field(ge=-90,le=90,strict=True)
    longitude: float = Field(ge=-180,le=180,strict=True)
    enabled: bool = Field(strict=True)
    rain_enabled: bool = Field(strict=True)
    frost_enabled: bool = Field(strict=True)
    rain_mm: float = Field(ge=0.1,le=50,strict=True)
    frost_c: float = Field(ge=-15,le=10,strict=True)
    dry_minutes: int = Field(ge=0,le=180,strict=True)


class GrowthTarget(ScheduleEventTarget):
    area_id: int | None = Field(default=None,ge=0,le=2147483647,strict=True)
    expected_revision: int = Field(ge=0,strict=True)


class GrowthProfileChange(GrowthTarget):
    latitude: float = Field(ge=-90,le=90,strict=True)
    longitude: float = Field(ge=-180,le=180,strict=True)
    turf_type: Literal['cool','warm']
    minimum_percent: int = Field(ge=0,le=100,strict=True)
    tasks: list[dict] | None = Field(default=None,max_length=64)


class LocalTarget(BaseModel):
    expected_mower_id: str = Field(min_length=1,max_length=128)
    expected_source: Literal['cloud','demo']


class NativeRead(BaseModel):
    model_config={'extra':'forbid'}
    expected_mower_id: str = Field(min_length=1,max_length=128)
    expected_map_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')

class TerrainCalibration(NativeRead):
    level_capture_id: UUID
    incline_capture_id: UUID
    check_capture_id: UUID
    reference_deg: float = Field(ge=3, le=25, strict=True)
    downhill_bearing_deg: float | None = Field(default=None, ge=0, lt=360, strict=True)
    native_heading_reference: bool = Field(default=False,strict=True)
    expected_revision: str | None = Field(pattern=r'^[0-9a-f]{64}$')

class CoverageCalibration(NativeRead):
    capture_id: UUID
    width_mm: int = Field(ge=100,le=240,strict=True)
    margin_mm: int = Field(ge=1,le=120,strict=True)
    expected_revision: str | None = Field(pattern=r'^[0-9a-f]{64}$')


class Maintenance(LocalTarget):
    model_config={'extra':'forbid'}
    id: str = Field(min_length=36,max_length=36)
    category: str = Field(max_length=20)
    performed_on: str = Field(max_length=10)
    note: str = Field(default='',max_length=2000)
    due_on: str | None = Field(default=None,max_length=10)


class NearbyLocationRead(BaseModel):
    model_config={'extra':'forbid'}
    expected_mower_id: str = Field(min_length=1,max_length=128)


class FirmwareReview(NearbyLocationRead):
    request_id: UUID
    mode: Literal['diagnostic','restore']


class FirmwareJobTarget(NearbyLocationRead):
    job_id: UUID
    expected_revision: int = Field(ge=0,strict=True)


class FirmwareStart(FirmwareJobTarget):
    safe_space: StrictBool
    pico_detached: StrictBool
    keep_stopped: StrictBool


class FirmwareLan(BaseModel):
    model_config={'extra':'forbid'}
    bind: str = Field(min_length=7,max_length=15)
    client_ip: str = Field(min_length=7,max_length=15)
    port: int = Field(ge=1024,le=65535,strict=True)


class FirmwareWifiReview(FirmwareReview):
    network: FirmwareLan


class FirmwareLoggerStart(FirmwareStart):
    pin: SecretStr


class FirmwareWifiStart(FirmwareStart):
    pin: SecretStr | None = None
    remember_pin: StrictBool = False


class FirmwareInspection(FirmwareJobTarget):
    request_id: UUID


class NativeSpotSensitivity(NearbyLocationRead):
    request_id: UUID
    expected_value: int = Field(ge=0,le=4,strict=True)
    expected_enabled: bool = Field(strict=True)
    value: int = Field(ge=0,le=4,strict=True)


class NativeOperatorSetting(NearbyLocationRead):
    request_id: UUID
    setting: Literal['lighting_scheme','error_flashing','automatic_timer_enabled','automatic_timer_sensitivity','eco_mode','mower_house']
    expected_value: StrictBool | StrictInt
    value: StrictBool | StrictInt
    pin: SecretStr | None = None
    remember_pin: bool = Field(default=False,strict=True)


class PreferenceUpdate(BaseModel):
    model_config={'extra':'forbid'}
    revision:str=Field(min_length=64,max_length=64)
    values:dict=Field(max_length=30)


class RecoveryDraftKey(LocalTarget):
    model_config = {'extra':'forbid'}
    error_code: int = Field(ge=0, le=2_147_483_647, strict=True)
    expected_revision: str = Field(pattern=r'^[0-9a-f]{64}$')


class RecoveryDraftSave(RecoveryDraftKey):
    action: Literal['notify','offer_acknowledgement']
    minimum_battery_percent: int | None = Field(ge=0, le=100, strict=True)
    lifetime_hours: int = Field(ge=1, le=168, strict=True)

    @model_validator(mode='after')
    def stopped_notice(self):
        if self.error_code == 0 and self.action != 'notify':
            raise ValueError('Choose a recovery notice for the Stopped trigger.')
        return self


class NoticeRead(LocalTarget):
    model_config={'extra':'forbid'}
    ids:list[str]=Field(max_length=200)


class MapComparison(NearbyLocationRead):
    before_sha256:str=Field(pattern='^[0-9a-f]{64}$')
    after_sha256:str=Field(pattern='^[0-9a-f]{64}$')


class GroundNoteSave(LocalTarget):
    model_config={'extra':'forbid'}
    expected_map_sha256:str=Field(pattern='^[0-9a-f]{64}$')
    expected_revision:str|None=Field(default=None,pattern='^[0-9a-f]{64}$')
    entry:dict=Field(max_length=6)


class GroundNoteRemove(LocalTarget):
    model_config={'extra':'forbid'}
    expected_revision:str=Field(pattern='^[0-9a-f]{64}$')


class DiagnosticCapture(LocalTarget):
    model_config={'extra':'forbid'}


class HistoryPreview(LocalTarget):
    model_config={'extra':'forbid'}
    operation:Literal['redact_positions','delete_observations','delete_events']
    older_than_days:int=Field(ge=0,le=3650,strict=True)


class HistoryApply(LocalTarget):
    model_config={'extra':'forbid'}
    operation:Literal['redact_positions','delete_observations','delete_events']
    cutoff:str=Field(min_length=20,max_length=64)
    preview_hash:str=Field(pattern='^[0-9a-f]{64}$')
    confirmation:Literal['apply-previewed-history-change']


def create_app(service=None,phone=None,dist=None):
    fixture_service=service is not None
    service = service or CompanionService(Store(APP_ROOT / 'private' / 'observations.sqlite3'))
    phone=phone or PhoneAccess(service.store.path.parent/'phone')

    @asynccontextmanager
    async def lifespan(app):
        service.start()
        try:
            diagnose_receiver(getattr(service, 'collector_listener', None))
            yield
        finally:
            phone.stop()
            service.close()

    app = FastAPI(title='RoboMower companion', version='0.1.0', lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service
    app.state.phone=phone
    app.add_middleware(CompanionHosts, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])

    @app.middleware('http')
    async def local_requests(request: Request, call_next):
        if not is_phone_request(request.scope):
            peer=request.client.host if request.client else ''
            if peer not in ('127.0.0.1','::1') and not (fixture_service and peer=='testclient'):
                return JSONResponse({'detail':'Open the PC app on this computer.'},status_code=403)
        if request.method not in ('GET', 'HEAD'):
            origin = request.headers.get('origin')
            expected = str(request.base_url).rstrip('/')
            if (origin and origin != expected) or request.headers.get('sec-fetch-site') == 'cross-site':
                return JSONResponse({'detail': 'Use the companion app on this PC.'}, status_code=403)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Framework validation defaults can echo credential input.
        return JSONResponse({'detail': 'Invalid input. Check the entered values.'}, status_code=422)

    @app.exception_handler(ApiError)
    async def cloud_error(request, exc):
        return JSONResponse({'detail': 'The cloud read failed. Check credentials, API access and connectivity. '
                                      'No mower command was sent; this request was not retried.'}, status_code=502)

    @app.exception_handler(MapError)
    async def map_error(request, exc):
        return JSONResponse({'detail': str(exc)}, status_code=exc.status)

    @app.exception_handler(LocationError)
    async def location_error(request,exc):
        return JSONResponse({'detail':str(exc)},status_code=exc.status)

    @app.exception_handler(ValueError)
    async def invalid_selection(request, exc):
        return JSONResponse({'detail': str(exc)}, status_code=400)

    @app.exception_handler(CredentialError)
    async def credential_error(request, exc):
        return JSONResponse({'detail': str(exc)}, status_code=400)

    @app.get('/api/health')
    def health():
        return {'application': 'robomower-companion', 'status': 'ok', 'read_only': False, 'version': '0.1.0'}

    @app.get('/api/workspace')
    def workspace(request:Request):
        data=service.view()
        if is_phone_request(request.scope):
            data.update(access_role='phone',phone_device=request.state.phone_device,phone_access='enabled')
        return data

    @app.get('/api/phone')
    def phone_status():
        return phone.status()

    @app.post('/api/phone/start')
    def phone_start(settings:PhoneStart):
        return phone.start(settings.address,settings.port,app)

    @app.post('/api/phone/stop')
    def phone_stop():
        return phone.stop()

    @app.post('/api/phone/pairing')
    def phone_pairing(device:PhonePairing):
        return phone.pairing_code(device.name)

    @app.post('/api/phone/devices/{device_id}/revoke')
    def phone_revoke(device_id:str):
        phone.sessions.revoke(device_id)
        return phone.status()

    @app.get('/api/phone/trust-certificate')
    def phone_trust_certificate():
        return Response(phone.trust_certificate(),media_type='application/x-x509-ca-cert',
                        headers={'Content-Disposition':'attachment; filename="robomower-phone-ca.cer"'})

    @app.get('/api/features')
    def features():
        return json.loads((APP_ROOT / 'feature-catalogue.json').read_text(encoding='utf-8'))

    @app.post('/api/connect')
    def connect(credentials: Credentials):
        secret = credentials.secret.get_secret_value() if credentials.secret else None
        if bool(credentials.key) != bool(secret):
            raise HTTPException(422, 'Enter both application credentials, or leave both empty to use the server environment.')
        if secret is not None and len(secret) > 2048:
            raise HTTPException(422, 'Invalid credential length.')
        return service.connect(credentials.key, secret)

    @app.post('/api/demo')
    def demo():
        return service.demo()

    @app.post('/api/credentials/forget')
    def forget_credentials():
        return service.forget_credentials()

    @app.post('/api/refresh')
    def refresh(selection: Selection):
        return service.refresh(selection.mower_id)

    @app.post('/api/commands')
    def command(command: Command):
        return service.command(command.request_id, command.kind, command.params, command.expected_mower_id)

    @app.post('/api/commands/{request_id}/verify')
    def verify_command(request_id: str):
        return service.verify_command(request_id)

    @app.get('/api/schedule-events')
    def schedule_events():
        return service.schedule_event_list()

    @app.post('/api/schedule-events')
    def create_schedule_event(event: ScheduleEventCreate):
        return service.create_schedule_event(event.request_id,event.expected_mower_id,
                                             event.model_dump(exclude={'request_id','expected_mower_id'}))

    @app.post('/api/schedule-events/{event_id}/cancel')
    def cancel_schedule_event(event_id: str,target: ScheduleEventTarget):
        return service.cancel_schedule_event(event_id,target.expected_mower_id)

    @app.get('/api/automation-control')
    def automation_control():
        return service.store.automation_control()

    @app.post('/api/automation-control')
    def set_automation_control(change: AutomationControlChange):
        return service.set_automation_paused(change.paused,change.expected_revision)

    @app.get('/api/weather-rule')
    def weather_rule(expected_mower_id: str = Query(min_length=1,max_length=128)):
        return service.weather_rule(expected_mower_id)

    @app.post('/api/weather-rule')
    def save_weather_rule(change: WeatherRuleChange):
        values=change.model_dump(exclude={'expected_mower_id','expected_revision'})
        return service.save_weather_rule(change.expected_mower_id,change.expected_revision,values)

    @app.post('/api/weather-rule/preview')
    def preview_weather_rule(change: WeatherRuleChange):
        return service.preview_weather_rule(change.expected_mower_id,change.model_dump(exclude={'expected_mower_id','expected_revision'}))

    @app.get('/api/growth-profile')
    def growth_profile(expected_mower_id: str = Query(min_length=1,max_length=128),
                       area_id: int | None = Query(default=None,ge=0,le=2147483647)):
        return service.growth_profile(expected_mower_id,area_id)

    @app.post('/api/growth-profile')
    def save_growth_profile(change: GrowthProfileChange):
        values=change.model_dump(exclude={'expected_mower_id','area_id','expected_revision','tasks'})
        return service.save_growth_profile(change.expected_mower_id,change.area_id,change.expected_revision,values,change.tasks)

    @app.post('/api/growth-preview')
    def preview_growth(target: GrowthTarget):
        return service.preview_growth(target.expected_mower_id,target.area_id,target.expected_revision)

    @app.post('/api/record-once')
    def record_once():
        return service.record_once()

    @app.post('/api/recording')
    def recording(options: Recording):
        return service.set_recording(options.enabled, options.interval_seconds)

    @app.get('/api/history')
    def history():
        return {'observations': service.history()}

    @app.get('/api/telemetry-history')
    def telemetry_history(expected_source: Literal['cloud','demo'], view: Literal['battery','nearby','epos','collector','onboard','native_logs'],
                          expected_mower_id: str = Query(min_length=1,max_length=128),
                          file_sha256: str | None = Query(default=None,pattern=r'^[0-9a-f]{64}$'),
                          boot_session: str | None = Query(default=None,pattern=r'^[0-9a-f]{64}$')):
        return service.telemetry_history(expected_mower_id, expected_source, view, file_sha256, boot_session)

    @app.get('/api/recovery-reports')
    def recovery_reports(expected_mower_id: str = Query(min_length=1,max_length=128)):
        return service.recovery_reports(expected_mower_id)

    @app.get('/api/preferences')
    def preferences():return service.preferences.read()

    @app.post('/api/preferences')
    def save_preferences(update:PreferenceUpdate):return service.preferences.save(update.values,update.revision)

    @app.get('/api/recovery-rule-drafts')
    def recovery_rule_drafts(expected_source: Literal['cloud','demo'], expected_mower_id: str = Query(min_length=1,max_length=128)):
        return service.recovery_rule_drafts(expected_mower_id, expected_source)

    @app.post('/api/recovery-rule-drafts')
    def save_recovery_rule_draft(draft: RecoveryDraftSave):
        values = draft.model_dump(include={'action','minimum_battery_percent','lifetime_hours'})
        return service.recovery_rule_drafts(draft.expected_mower_id, draft.expected_source,
                                            (draft.error_code, draft.expected_revision, values))

    @app.post('/api/recovery-rule-drafts/remove')
    def remove_recovery_rule_draft(draft: RecoveryDraftKey):
        return service.recovery_rule_drafts(draft.expected_mower_id, draft.expected_source,
                                            (draft.error_code, draft.expected_revision))

    @app.get('/api/activity')
    def activity():return service.activity()

    @app.post('/api/activity/read')
    def acknowledge_notices(target:NoticeRead):
        return service.acknowledge_notices(target.ids,target.expected_mower_id,target.expected_source)

    @app.post('/api/activity/claim-desktop')
    def claim_notices(target:NoticeRead):
        return service.acknowledge_notices(target.ids,target.expected_mower_id,target.expected_source,desktop=True)

    @app.get('/api/activity/export')
    def export_activity():
        return JSONResponse(service.activity(),headers={'Content-Disposition':'attachment; filename="robomower-activity.json"'})

    @app.get('/api/jobs')
    def jobs():return service.jobs()

    @app.get('/api/diagnostics/export')
    def export_diagnostics(expected_mower_id:str|None=None,expected_source:Literal['cloud','demo']|None=None):
        return JSONResponse(service.diagnostic_bundle(expected_mower_id,expected_source),
            headers={'Content-Disposition':'attachment; filename="robomower-diagnostics.json"'})

    @app.post('/api/diagnostics/capture')
    def capture_diagnostics(target:DiagnosticCapture):
        return service.capture_diagnostics(target.expected_mower_id,target.expected_source)

    @app.get('/api/recovery-reference')
    def saved_recovery_reference(expected_mower_id: str = Query(min_length=1, max_length=200)):
        return service.saved_recovery_reference(expected_mower_id)

    @app.get('/api/privacy')
    def privacy_usage():return service.privacy_usage()

    @app.post('/api/privacy/preview')
    def history_preview(target:HistoryPreview):
        return service.history_change(target.expected_mower_id,target.expected_source,target.operation,days=target.older_than_days)

    @app.post('/api/privacy/apply')
    def apply_history_change(target:HistoryApply):
        return service.history_change(target.expected_mower_id,target.expected_source,target.operation,cutoff=target.cutoff,preview_hash=target.preview_hash)

    @app.get('/api/site-map')
    def site_map():
        return service.site_map()

    @app.post('/api/site-map/download')
    def download_map():
        return service.site_map(download=True)

    @app.get('/api/site-map/revisions')
    def saved_maps():return service.map_revisions()

    @app.post('/api/site-map/compare')
    def compare_saved_maps(selection:MapComparison):
        return service.map_revisions(selection.before_sha256,selection.after_sha256,selection.expected_mower_id)

    @app.get('/api/ground-notes')
    def ground_notes():return service.ground_notes()

    @app.get('/api/native-telemetry')
    def native_telemetry():return service.telemetry()

    @app.post('/api/native-telemetry/read')
    def native_telemetry_read(target:NativeRead):return service.read_native_telemetry(target.expected_mower_id,target.expected_map_sha256)

    @app.post('/api/native-telemetry/wheel-study')
    def wheel_study(target:NativeRead):return service.read_native_telemetry(target.expected_mower_id,target.expected_map_sha256,wheels=True)

    mount_simulation(app, service)

    @app.get('/api/terrain')
    def terrain(expected_mower_id: str, expected_map_sha256: str):
        return service.terrain(expected_mower_id,expected_map_sha256)

    @app.get('/api/motion-replay-windows')
    def motion_replay_windows(expected_mower_id: str, expected_map_sha256: str, expected_revision: str | None = None):
        return service.motion_replay_windows(expected_mower_id,expected_map_sha256,expected_revision)

    @app.get('/api/satellite-search-map')
    def satellite_searches(expected_mower_id: str, expected_map_sha256: str,
                           from_day: date | None = None, through_day: date | None = None):
        return service.satellite_searches(expected_mower_id,expected_map_sha256,from_day,through_day)

    @app.get('/api/fault-episode-map')
    def fault_episodes(expected_mower_id: str, expected_map_sha256: str,
                       from_day: date | None = None, through_day: date | None = None):
        return service.fault_episodes(expected_mower_id,expected_map_sha256,from_day,through_day)

    @app.post('/api/terrain/calibration')
    def save_terrain_calibration(target: TerrainCalibration):
        ids = [str(target.level_capture_id),str(target.incline_capture_id),str(target.check_capture_id)]
        return service.terrain(target.expected_mower_id,target.expected_map_sha256,
                               (ids,target.reference_deg,target.expected_revision,target.downhill_bearing_deg,target.native_heading_reference))

    @app.get('/api/coverage')
    def cutting_coverage(expected_mower_id: str, expected_map_sha256: str):
        return service.coverage(expected_mower_id,expected_map_sha256)

    @app.get('/api/coverage/comparison')
    def coverage_comparison(expected_mower_id: str, expected_map_sha256: str, a_from: date, a_through: date,
                            b_from: date, b_through: date, a_map_sha256: str | None = Query(default=None, pattern=r'^[0-9a-f]{64}$')):
        return service.coverage_comparison(expected_mower_id,expected_map_sha256,a_map_sha256,(a_from,a_through),(b_from,b_through))

    @app.post('/api/coverage/calibration')
    def save_coverage_calibration(target: CoverageCalibration):
        return service.coverage(target.expected_mower_id,target.expected_map_sha256,
                                (str(target.capture_id),target.width_mm,target.margin_mm,target.expected_revision))

    @app.get('/api/native-telemetry/export')
    def native_telemetry_export(expected_mower_id:str):
        rows=service.full_native_telemetry(expected_mower_id)
        return StreamingResponse((json.dumps(row,ensure_ascii=False)+'\n' for row in rows),media_type='application/x-ndjson',
            headers={'Content-Disposition':'attachment; filename="robomower-native-telemetry.ndjson"'})

    @app.get('/api/native-telemetry/onboard/export')
    def onboard_telemetry_export(expected_mower_id:str):
        rows=service.full_onboard_telemetry(expected_mower_id)
        return StreamingResponse((json.dumps(row,ensure_ascii=False)+'\n' for row in rows),media_type='application/x-ndjson',
            headers={'Content-Disposition':'attachment; filename="robomower-onboard-telemetry.ndjson"','Cache-Control':'no-store'})

    @app.get('/api/native-telemetry/collector')
    def saved_collector_logs(expected_mower_id: str, file_sha256: str | None = Query(default=None, pattern=r'^[0-9a-f]{64}$')):
        return service.saved_collector_logs(expected_mower_id, file_sha256)

    @app.get('/api/fault-reports')
    def mapped_fault_reports():return service.fault_reports()

    @app.get('/api/messages/archive/export')
    def message_archive_export():
        rows=service.full_message_archive()
        return StreamingResponse((json.dumps(row,ensure_ascii=False)+'\n' for row in rows),media_type='application/x-ndjson',
            headers={'Content-Disposition':'attachment; filename="robomower-saved-messages.ndjson"'})

    @app.post('/api/ground-notes')
    def save_ground_note(note:GroundNoteSave):
        return service.save_ground_note(note.entry,note.expected_mower_id,note.expected_source,note.expected_map_sha256,note.expected_revision)

    @app.post('/api/ground-notes/{note_id}/remove')
    def remove_ground_note(note_id:str,target:GroundNoteRemove):
        return service.remove_ground_note(note_id,target.expected_mower_id,target.expected_source,target.expected_revision)

    @app.get('/api/map-locations')
    def map_locations():
        return service.map_locations()

    @app.post('/api/map-locations/read')
    def read_map_locations(target:NearbyLocationRead):
        return service.read_map_locations(target.expected_mower_id)

    @app.get('/api/epos-status')
    def epos_status():
        return service.epos_status()

    @app.post('/api/epos-status/read')
    def read_epos_status(target:NearbyLocationRead):
        return service.read_epos_status(target.expected_mower_id)

    @app.get('/api/stop-history')
    def stop_history(expected_mower_id:str=Query(min_length=1,max_length=128)):
        return service.stop_history(expected_mower_id)

    @app.get('/api/start-requirements')
    def start_requirements(expected_mower_id:str=Query(min_length=1,max_length=128)):
        return service.native_start_requirements(expected_mower_id)

    @app.post('/api/start-requirements/read')
    def read_start_requirements(target:NearbyLocationRead):
        return service.read_native_start_requirements(target.expected_mower_id)

    @app.get('/api/firmware-inventory')
    def firmware_inventory(expected_mower_id:str=Query(min_length=1,max_length=128)):
        return service.saved_firmware_inventory(expected_mower_id)

    @app.get('/api/native-health')
    def native_health(expected_mower_id:str):
        return service.saved_health(expected_mower_id)

    @app.get('/api/native-connectivity')
    def native_connectivity(expected_mower_id:str=Query(min_length=1,max_length=128)):
        return service.saved_connectivity(expected_mower_id)

    @app.post('/api/native-connectivity/read')
    def read_native_connectivity(values:NearbyLocationRead):
        return service.read_connectivity(values.expected_mower_id)

    @app.get('/api/native-settings')
    def native_settings(expected_mower_id:str):
        return service.saved_native_settings(expected_mower_id)

    @app.get('/api/native-security')
    def native_security(expected_mower_id:str=Query(min_length=1,max_length=128)):
        return service.saved_security(expected_mower_id)

    @app.get('/api/firmware-preflight')
    def firmware_preflight(expected_mower_id:str=Query(min_length=1,max_length=128)):
        return service.saved_firmware_preflight(expected_mower_id)

    @app.get('/api/firmware-jobs')
    def firmware_jobs(expected_mower_id:str=Query(min_length=1,max_length=128)):
        return service.saved_firmware_jobs(expected_mower_id)

    @app.post('/api/firmware-jobs/review')
    def review_firmware_job(values:FirmwareReview):
        return service.review_firmware_job(values.expected_mower_id,str(values.request_id),values.mode)

    @app.post('/api/firmware-jobs/start',status_code=202)
    def start_firmware_job(values:FirmwareStart):
        return service.start_firmware_job(values.expected_mower_id,str(values.job_id),values.expected_revision,
            safe_space=values.safe_space,pico_detached=values.pico_detached,keep_stopped=values.keep_stopped)

    @app.post('/api/firmware-jobs/review-wifi')
    def review_wifi_delivery(values:FirmwareWifiReview):
        return service.review_wifi_delivery(values.expected_mower_id,str(values.request_id),values.mode,values.network.model_dump())

    @app.post('/api/firmware-jobs/start-logger',status_code=202)
    def start_logger_update(values:FirmwareLoggerStart):
        return service.start_firmware_job(values.expected_mower_id,str(values.job_id),values.expected_revision,
            safe_space=values.safe_space,pico_detached=values.pico_detached,keep_stopped=values.keep_stopped,
            operation='logger',pin=values.pin.get_secret_value())

    @app.post('/api/firmware-jobs/start-wifi',status_code=202)
    def start_wifi_delivery(values:FirmwareWifiStart):
        pin=values.pin.get_secret_value() if values.pin is not None else None
        try:return service.start_firmware_job(values.expected_mower_id,str(values.job_id),values.expected_revision,
            safe_space=values.safe_space,pico_detached=values.pico_detached,keep_stopped=values.keep_stopped,
            operation='wifi_delivery',pin=pin,remember_pin=values.remember_pin)
        finally:pin=None

    @app.post('/api/firmware-jobs/cancel-unstarted')
    def cancel_firmware_job(values:FirmwareJobTarget):
        return service.cancel_unstarted_firmware_job(values.expected_mower_id,str(values.job_id),values.expected_revision)

    @app.post('/api/firmware-jobs/inspect')
    def inspect_firmware_job(values:FirmwareInspection):
        return service.inspect_firmware_job(values.expected_mower_id,str(values.job_id),values.expected_revision,str(values.request_id))

    @app.post('/api/firmware-jobs/close-before-activation')
    def close_firmware_job(values:FirmwareJobTarget):
        return service.close_firmware_job_before_activation(values.expected_mower_id,str(values.job_id),values.expected_revision)

    @app.post('/api/firmware-preflight/read')
    def read_firmware_preflight(values:NearbyLocationRead):
        return service.read_firmware_preflight(values.expected_mower_id)

    @app.post('/api/native-security/read')
    def read_native_security(values:NearbyLocationRead):
        return service.read_security(values.expected_mower_id)

    @app.post('/api/native-settings/read')
    def read_native_settings(values:NearbyLocationRead):
        return service.read_native_settings(values.expected_mower_id)

    @app.post('/api/native-settings/spot-sensitivity')
    def change_native_spot_sensitivity(values:NativeSpotSensitivity):
        params={key:getattr(values,key) for key in ('expected_value','expected_enabled','value')}
        return service.change_native_spot_sensitivity(str(values.request_id),values.expected_mower_id,params)

    @app.post('/api/native-settings/spot-sensitivity/{command_id}/verify')
    def verify_native_spot_sensitivity(command_id:UUID,values:NearbyLocationRead):
        return service.verify_native_spot_sensitivity(str(command_id),values.expected_mower_id)

    @app.post('/api/native-settings/operator-setting')
    def change_native_operator_setting(values:NativeOperatorSetting):
        params={key:getattr(values,key) for key in ('setting','expected_value','value')}
        pin=values.pin.get_secret_value() if values.pin is not None else None
        try:return service.change_native_operator_setting(str(values.request_id),values.expected_mower_id,params,pin,values.remember_pin)
        finally:pin=None

    @app.post('/api/native-settings/operator-setting/{command_id}/verify')
    def verify_native_operator_setting(command_id:UUID,values:NearbyLocationRead):
        return service.verify_native_operator_setting(str(command_id),values.expected_mower_id)

    @app.post('/api/native-settings/operator-pin/forget')
    def forget_native_owner_pin(values:NearbyLocationRead):
        return service.forget_native_owner_pin(values.expected_mower_id)

    @app.post('/api/native-health/read')
    def read_native_health(values:NearbyLocationRead):
        return service.read_health(values.expected_mower_id)

    @app.post('/api/firmware-inventory/read')
    def read_firmware_inventory(target:NearbyLocationRead):
        return service.read_firmware_inventory(target.expected_mower_id)

    @app.get('/api/details/{kind}')
    def details(kind: str, area_id: int | None = None):
        return service.details(kind,area_id)

    @app.post('/api/details/{kind}/download')
    def download_detail(kind: str, area_id: int | None = None):
        return service.details(kind,area_id,download=True)

    @app.get('/api/fault-catalogue')
    def fault_catalogue():
        source=json.loads((APP_ROOT.parent/'docs/verification/manual-action-catalogue-2026-11-01.json').read_text(encoding='utf-8'))
        return {k:source[k] for k in ('scope','counts','messages','dashboard_manual_states','dashboard_manual_activity')}

    @app.get('/api/export')
    def export():
        return JSONResponse({'schema_version': 1, 'observations': service.history()},
                            headers={'Content-Disposition': 'attachment; filename="robomower-observations.json"'})

    @app.get('/api/export/all')
    def export_all():
        rows=service.full_history()
        return StreamingResponse((json.dumps(row,ensure_ascii=False)+'\n' for row in rows),media_type='application/x-ndjson',
            headers={'Content-Disposition':'attachment; filename="robomower-observations.ndjson"'})

    @app.get('/api/backups/installation')
    def installation_backup():
        return Response(service.installation_backup(),media_type='application/zip',
            headers={'Content-Disposition':'attachment; filename="robomower-installation-reference.zip"'})

    @app.get('/api/maintenance')
    def maintenance():
        return service.maintenance()

    @app.post('/api/maintenance')
    def add_maintenance(entry: Maintenance):
        fields=entry.model_dump(exclude={'expected_mower_id','expected_source'})
        return service.add_maintenance(fields,entry.expected_mower_id,entry.expected_source)

    @app.post('/api/maintenance/{entry_id}/remove')
    def remove_maintenance(entry_id:str,target:LocalTarget):
        return service.remove_maintenance(entry_id,target.expected_mower_id,target.expected_source)

    dist = dist or APP_ROOT / 'dist'
    if dist.exists():
        app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='assets')

    @app.get('/{path:path}')
    def frontend(path: str):
        if path.startswith('api/'):
            raise HTTPException(404, 'Unknown app endpoint.')
        allowed = {'', 'index.html', 'manifest.webmanifest', 'sw.js', 'icon.svg',
                   'icon-192.png', 'icon-512.png', 'offline.html'}
        if path not in allowed:
            raise HTTPException(404, 'File not found.')
        file = dist / (path or 'index.html')
        if not file.is_file():
            raise HTTPException(503, 'Build the frontend with npm run build in app/.')
        return FileResponse(file, headers={'Cache-Control': 'no-cache'})

    return app


app = create_app()
