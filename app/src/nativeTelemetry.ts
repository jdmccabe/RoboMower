export type NativeSample={id:string;observed_at:string;started_at:string;duration_ms:number;point:[number,number]|null;
 position:{x_mm:number|null;y_mm:number|null;heading_deg:number|null;accuracy_mm:number|null;reliable:boolean};
 orientation:{roll_deg:number|null;pitch_deg:number|null;yaw_deg:number|null;slope_deg:number|null;sensor_ok:boolean;imu_ready:boolean|null;imu_reliability_raw:number|null};
 motion:{driver_mm_s:number|null;right_mm_s:number|null;left_mm_s:number|null;right_rotation_raw:number|null;left_rotation_raw:number|null};
 blade:{measured_rpm:number|null;running_state:number|null;feedback_running:boolean;defect:boolean|null;blocked:boolean|null};
 quality:{frame_matches:boolean;position_available:boolean;within_pairing_window:boolean;unavailable_getters:string[];terrain_qualified:false;cutting_credit:false;terrain_note:string;cutting_note:string};
 read_windows:Record<string,{started_at:string;observed_at:string;elapsed_ms:number;result:number}>}
export type OnboardUploads={status:'unavailable'|'waiting_for_upload'}|{status:'received';records:number;sessions:number;last_new_record_received_at:string;sessions_with_uncertain_source_counters:number;map_frame_ready?:boolean;frame_matched_records?:number}
type WheelEvent={start:number;flag:number;end:number}
type WheelStudy={
 samples:number;paired:number;moving:number;qualified:number;median_period_ms:number|null;max_pair_span_ms:number|null;
 candidates:WheelEvent[];pivots:number;usable_motion:number;longest_run_ms:number;pivot_drift:WheelEvent[];
 weak_turns:(WheelEvent&{yaw_deg:number;model_deg:number;differential_mm:number})[];model_track_mm:number
 turns?:{start:number;end:number;model_deg:number;heading_deg:number;orientation_deg:number|null;review:boolean}[]
}
export type NativeTelemetryData={status:'ready'|'needs_read'|'not_connected';mower_id:string;map_sha256:string;configured:boolean;busy:boolean;last_error:string|null;onboard_uploads?:OnboardUploads;
 last_wheel_study?:{observed_at:string;status:string;summary:WheelStudy;rows:Pick<NativeSample,'id'|'observed_at'|'motion'|'position'|'orientation'>[]}|null;
 latest_capture?:{observed_at:string;wheel_study?:WheelStudy}|null;
 capture_count:number;sample_count:number;captures_for_map:number;samples:NativeSample[];truncated:boolean;note:string;qualification:{terrain:false;cutting:false;dead_reckoning:false}}
