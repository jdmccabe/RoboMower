import {useNativeMapLayer} from './useNativeMapLayer'

export type TerrainCell = {x_mm:number;y_mm:number;slope_deg:number|null;observations:number;spread_deg:number;
  quality:'single'|'repeated'|'cross_heading'|'conflicting';
  downhill?:{bearing_deg:number;observations:number;spread_deg:number}|null}
type Survey = {
  status:'needs_calibration'|'needs_registration'|'ready';mower_id:string;map_sha256:string;cell_size_mm:number;
  registration_read_at:string|null;direction_ready?:boolean;
  calibration:{revision:string;reference_deg:number;check_error_deg:number;
    direction?:{reference_bearing_deg:number;check_error_deg:number}}|null;
  candidates:{id:string;observed_at:string;roll_deg:number;pitch_deg:number}[];cells:TerrainCell[];
}
type References = {level_capture_id:string;incline_capture_id:string;check_capture_id:string;reference_deg:number;
  downhill_bearing_deg?:number;expected_revision:string|null}

export function useTerrainSurvey(mowerId:string,mapSha:string,enabled:boolean,captureCount:number,positionReadAt:string|null,initiallyShown=true) {
  const layer=useNativeMapLayer<Survey,References>('terrain',mowerId,mapSha,enabled,captureCount,positionReadAt,'',initiallyShown)
  const {data}=layer
  const current=!!positionReadAt&&!layer.busy&&data?.status==='ready'&&data.registration_read_at===positionReadAt
    && data.mower_id===mowerId&&data.map_sha256===mapSha
  return {...layer,current}
}
