export type Feature = { id: string; title: string; description: string; stage: 'ready' | 'planned' | 'research'; kind: 'standard' | 'upgrade';
  route: string; stage_detail?:string; route_detail?:string }
export type Screen = { id: string; title: string; description: string; features: Feature[] }
export type WorkArea = {workAreaId:number;name:string;progress?:number;enabled?:boolean;schedulable?:boolean;type?:string;
  cuttingHeight?:number;orientation?:number;orientationShift?:number;currentOrientation?:number;overlap?:number;
  lastTimeCompleted?:number;lastTimeAbandoned?:number}
export type Snapshot = {
  source: 'demo' | 'cloud'; observed_at: string; source_timestamp: number | null;
  mower: { id: string; name: string; model: string }; connected: boolean | null; battery_percent: number | null;
  remaining_charging_seconds?:number|null;
  status: { state: string | null; activity: string | null; mode?:string|null; inactive_reason: string | null; error_code: number | null; error_confirmable: boolean | null; work_area_id: number | null };
  capabilities: Record<string, boolean>; positions: { latitude: number; longitude: number }[];
  calendar: {tasks?: Record<string, number | boolean>[]} | Record<string, number | boolean>[];
  work_areas: WorkArea[];
  statistics: Record<string, unknown>; settings: Record<string, unknown>; planner: Record<string, unknown>; note: string;
}
export type PhoneDevice = {id:string;name:string;paired_at:string;expires_at:string}
export type Workspace = {
  status_refresh_failed?: boolean;
  return_notices?: string[];
  mode: 'demo' | 'live'; snapshot: Snapshot; read_only: boolean; phone_access: string;
  access_role?:'phone';phone_device?:PhoneDevice|null;
  connection?: {state: 'disconnected'|'connecting'|'connected'|'failed'; message: string; active: boolean; saved_credentials: boolean; connected_at: string|null; attempted_at: string|null; source: string|null; storage_error: string|null};
  commands?: MowerCommand[];
  installation_revision?:string|null;
  schedule_exception?: ScheduleException|null;
  nearby_locations?:{configured:boolean;busy:boolean;error:string|null};
  nearby_start_requirements?:{configured:boolean;busy:boolean};
  nearby_firmware_inventory?:{configured:boolean;busy:boolean};
  nearby_firmware_preflight?:{configured:boolean;busy:boolean};
  nearby_health?:{configured:boolean;busy:boolean};
  nearby_connectivity?:{configured:boolean;busy:boolean};
  nearby_security?:{configured:boolean;busy:boolean};
  nearby_settings?:{configured:boolean;busy:boolean};
  native_settings_update?:{command_id:string;report:NativeSettingsReport|null};
  native_owner_pin?:{saved:boolean;error:string|null};
  mowers: Snapshot['mower'][]; env_credentials_available: boolean;
  recording: { active: boolean; interval_seconds: number; last_recorded: string | null; error: string | null; count: number };
}

export type ParkPhase = 'park_requested'|'travelling'|'charging'|'docked'|'stopped'|'fault'|'awaiting'|'offline'|'stale'|'unknown'

export type MaintenancePhase = 'unknown'|'offline'|'stale'|'fault'|'manual_action'|'at_charger'|'satellite_search'|'travelling'|'parked_reported'|'requested'|'awaiting'

export type MowerCommand = {
  id: string; kind: string; params: Record<string, unknown>; created_at: string;
  submitted_at?:string|null;
  status: 'preparing'|'submitting'|'not_sent'|'accepted'|'uncertain'|'rejected'; message: string;
  verification?: {observed_at:string; source_timestamp:number|null; status:Snapshot['status']; matches:boolean|null;
    newer_source_status:boolean; maintenance?:{phase:MaintenancePhase;last_evidence:{phase:MaintenancePhase;observed_at:string;source_timestamp:number}|null}; blade_usage_seconds?:number|null; zone_enabled?:boolean;zone_id?:string;note:string;
    park?: {phase:ParkPhase; last_evidence:{phase:ParkPhase; observed_at:string; source_timestamp:number}|null}}|null;
  verification_error?:string|null;
  profile_verification?:{profile_id:string|null;name:string|null;observed_at:string;matches:boolean|null;message?:string}|null;
  native_verification?:{setting?:string;matches:boolean|null;before_value:number|boolean|null;after_value:number|boolean|null;observed_at:string|null;
    requires_read:boolean;completed_at:string;report_sha256:string|null;before_display?:string;after_display?:string};
  owner_auth?:{status:'not_attempted'|'verified'|'rejected'|'uncertain';logout_verified:boolean;saved_pin:boolean;used_saved_pin?:boolean};
  credential_error?:string;
}

export type ScheduleExceptionParams = {reason:'event'|'maintenance'|'weather'|'other';resume_policy:'timed'|'manual';
  end_at:string;expected_exception_id:string|null}
export type ScheduleException = {
  request:MowerCommand & {params:ScheduleExceptionParams};report:'awaiting'|'offline'|'timed_hold'|'manual_hold'|'schedule'|'other';
  reported_at:string|null;estimated_end_at:string|null;end_passed:boolean;
}

export type ScheduleEventValues = Pick<ScheduleExceptionParams,'reason'|'resume_policy'|'end_at'>&{
  start_at:string;missed_start:'skip'|'while_open'
}
export type ScheduleEvent = ScheduleEventValues & {
  id:string;state:'scheduled'|'claimed'|'skipped'|'cancelled';message?:string;resolved_at?:string
  command:Pick<MowerCommand,'id'|'status'|'message'|'verification'|'verification_error'|'submitted_at'>|null
  weather?:{message:string;forecast_end:string}
}
export type AutomationControl = {paused:boolean;revision:number;changed_at:string|null}
export type ScheduleConflict = {kind:'overlap'|'manual_hold';event_id:string;with_event_id:string}
export type ScheduleEventList = {status:'ready'|'not_connected';mower_id?:string;events:ScheduleEvent[];
  history_truncated?:boolean;check_error?:string|null;automation?:AutomationControl;conflicts?:ScheduleConflict[]}
import type {NativeSettingsReport} from './nativeSettingsTypes'
