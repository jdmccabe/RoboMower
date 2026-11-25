export type LocationMarker={
  id:string;label:string;available:boolean;point:[number,number]|null;
  source:string;read_at:string|null;accuracy_mm:number|null;stale:boolean;note:string;
  fix_at?:string;
  radius_mm?:number;
}
export type MapLocations={
  status:'ready'|'partial'|'needs_read'|'map_changed'|'not_connected';mower_id?:string;map_sha256?:string;
  markers:LocationMarker[];captured_at?:string|null;configured?:boolean;busy?:boolean;last_error?:string|null;
  message?:string;cloud_separation_m?:number|null;
  position_ready?:boolean;position_reliable?:boolean;latest_accuracy_mm?:number|null;
  quality?:{rtk_solution?:string|null;rtk_satellites?:number|null;gps_satellites?:number|null;reference_signal_percent?:number|null;epos_enabled?:boolean|null};
  calibration?:{frame:string;dock_endpoint_error_mm:number;native_global_error_mm:number|null;geographic_verified:boolean}|null;
}

export function locationAge(date:string|null) {
  if(!date)return 'not read'
  const seconds=Math.max(0,Math.floor((Date.now()-Date.parse(date))/1000))
  return seconds<60?`${seconds}s ago`:seconds<3600?`${Math.floor(seconds/60)}m ago`:`${Math.floor(seconds/3600)}h ago`
}

export function locationSource(marker:LocationMarker) {
  return marker.source==='ground_note'?'Saved ground note':marker.source==='nearby_rtk'?(marker.stale?'Last nearby RTK':'Nearby RTK'):
    marker.source==='nearby_gps'?(marker.stale?'Last nearby GPS':'Nearby GPS (approximate)'):
    marker.source==='cloud_gps'?'Approximate cloud GPS':'Installed position'
}

export function reportedAccuracy(mm:number) {
  return mm<1000?`${mm} mm`:`${(mm/1000).toLocaleString(undefined,{maximumFractionDigits:1})} m`
}
