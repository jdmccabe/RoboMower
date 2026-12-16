import {useEffect,useState} from 'react'
import {useNativeMapLayer} from './useNativeMapLayer'

export type TerrainCell = {x_mm:number;y_mm:number;slope_deg:number|null;observations:number;spread_deg:number;
  quality:'single'|'repeated'|'cross_heading'|'conflicting';
  downhill?:{bearing_deg:number;observations:number;spread_deg:number}|null}
type Survey = {
  status:'needs_calibration'|'needs_registration'|'ready';mower_id:string;map_sha256:string;cell_size_mm:number;
  registration_read_at:string|null;direction_ready?:boolean;
  measurement_source?:'mower_reported'|'reference_calibrated';capture_count?:number;
  calibration:{revision:string;reference_deg:number;check_error_deg:number;
    direction?:{reference_bearing_deg:number;check_error_deg:number}}|null;
  candidates:{id:string;observed_at:string;roll_deg:number;pitch_deg:number}[];cells:TerrainCell[];
  historical_tilt?:{status:'ready'|'needs_registration';cells:TerrainCell[];samples_used:number;
    survey?:{cells:{x_mm:number;y_mm:number;slope_deg:number;observations:number;downhill?:TerrainCell['downhill'];
      quality:'single'|'repeated'|'cross_heading'|'estimated'}[];
      measured:number;estimated:number;conflicting:number;unsteady:number;
      areas:{label:string;total:number;measured:number;missing:number}[];
      gaps:number[][];conflicts:number[][];unscreened:number[][]};
    coverage:{map_cells:number;covered_cells:number;percent:number};note:string;time_note:string;
    terrain_qualified:boolean;absolute_time_qualified:boolean;cutting_credit:boolean};
}
type References = {level_capture_id:string;incline_capture_id:string;check_capture_id:string;reference_deg:number;
  downhill_bearing_deg?:number;native_heading_reference?:boolean;expected_revision:string|null}

export function useTerrainSurvey(mowerId:string,mapSha:string,enabled:boolean,captureCount:number,positionReadAt:string|null,initiallyShown=true) {
  const layer=useNativeMapLayer<Survey,References>('terrain',mowerId,mapSha,enabled,captureCount,positionReadAt,'',initiallyShown)
  const [showHistoricalCells,setShowHistoricalCells]=useState(true)
  const [surveyMode,setSurveyMode]=useState<'screened'|'confidence'|'raw'>('screened')
  const [showEstimates,setShowEstimates]=useState(true)
  const {showCells,read,busy}=layer
  useEffect(()=>{
    if (!enabled || !showCells || busy) return
    const timer=window.setInterval(()=>{
      if (!document.hidden) void read()
    },60000)
    return ()=>window.clearInterval(timer)
  },[enabled,showCells,busy,read])
  const {data}=layer
  const visible=!!positionReadAt&&data?.status==='ready'&&data.registration_read_at===positionReadAt
    && data.mower_id===mowerId&&data.map_sha256===mapSha
  return {...layer,visible,current:visible&&!busy,showHistoricalCells,setShowHistoricalCells,surveyMode,setSurveyMode,showEstimates,setShowEstimates}
}
