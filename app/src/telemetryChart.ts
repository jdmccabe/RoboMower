import type {NativeRunSummary} from './NativeRunQuality'
export type ChartView = 'battery'|'nearby'|'epos'|'collector'|'onboard'|'native_logs'
export type ChartClock = 'pc_receipt'|'getter_receipt'|'native_elapsed'|'record_order'|'boot_elapsed'|'boot_record_order'
export type ChartPoint = {
  x:number; value:number|null; break_before:boolean; quality:'recorded'|'limited'|'missing'; detail:string;
  source_time_ms?:number|null; receiver_fix_time_ms?:number|null; raw_time_ms?:number|null;
  sequence?:string;boot_tick_ms?:string;first_received_at?:string;missing_sequences_before?:string;
}
export type ChartSeries = {key:string; label:string; unit:string; points:ChartPoint[]; states?:Record<string,string>}
export type OnboardSampling = {
  adjacent_pairs:number; cadence_pairs:number; median_interval_ms:number|null; slowest_interval_ms:number|null;
  longest_run_ms:number|null; sequence_gaps:number; unreceived_sequences:string; clock_breaks:number;
  pause_count:number; longest_pause_ms:string|null; pause_threshold_ms:number;
}
export type HistoryChartData = {
  mower_id:string; source:'cloud'|'demo'; view:ChartView; clock:ChartClock; series:ChartSeries[]; truncated:boolean;
  files?:{sha256:string; imported_at:string; sample_count:number}[]; file_sha256?:string|null;
  boot_sessions?:{id:string;last_upload_at:string;application_restarts?:number;recording_segment?:number}[];boot_session?:string|null;
  boot_info?:{source_next_lower_bound:string;source_lost_lower_bound:string;unreceived_tail:string;counter_uncertainty_seen:boolean}|null;
  boot_sampling?:OnboardSampling|null;
  run_quality?:NativeRunSummary|null;
  delivery?:{source:string;files_in_window:number;samples_in_window:number;incomplete_samples:number;absolute_time_qualified:boolean}|null;
}

export function chartRuns(points:readonly ChartPoint[]) {
  const runs:number[][]=[]
  let run:number[]=[]
  function finish() {
    if (run.length>1) runs.push(run)
    run=[]
  }
  for (const [index,point] of points.entries()) {
    if (point.quality!=='recorded' || !Number.isFinite(point.x) || !Number.isFinite(point.value)) {
      finish()
      continue
    }
    const last=run.at(-1)
    if (point.break_before || (last!==undefined && point.x<=points[last].x)) finish()
    run.push(index)
  }
  finish()
  return runs
}
