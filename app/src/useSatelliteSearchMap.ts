import {useState} from 'react'
import {useNativeMapLayer} from './useNativeMapLayer'

type Point = [number,number]
type PriorPosition = {
  point:Point; accuracy_mm:number; read_at:string; age_seconds:number;
  source:'native_capture'|'nearby_position'; cell_origin:Point|null; travel_supported?:boolean;
}
type Episode = {
  id:string; first_observed:string; duration_seconds:number|null; prior_position:PriorPosition|null;
  outcome:'last_report_searching'|'search_state_cleared'|'observation_discontinuity'|null;
  location_status:'needs_registration'|'no_recent_position'|'unmatched_report_time'|'prior_position'|'conflicting_positions';
}
type TravelCell = {origin:Point;distance_mm:number;pair_count:number;entry_count:number}
export type Travel = {from_day:string|null;through_day:string|null;cells:TravelCell[];limit_reached:boolean}
export type SatelliteCellLayer = 'searches'|'travel'|'comparison'
type SearchMap = {
  mower_id:string; map_sha256:string; status:'ready'|'needs_registration'; registration_read_at:string|null;
  episodes:Episode[]; truncated:boolean; cell_size_mm:number; max_accuracy_mm:number; max_read_age_seconds:number; travel?:Travel;
}

export function useSatelliteSearchMap(mowerId:string,mapSha:string,enabled:boolean,captureCount:number,positionReadAt:string|null) {
  const [from,setFrom] = useState(''), [to,setTo] = useState('')
  const [showPositions,setShowPositions] = useState(true), [selected,setSelected] = useState<string|null>(null)
  const [cellLayer,setCellLayer] = useState<SatelliteCellLayer>('searches')
  const invalidRange = !!from && !!to && from>to
  const query = new URLSearchParams()
  if (from) query.set('from_day',from)
  if (to) query.set('through_day',to)
  const layer = useNativeMapLayer<SearchMap,never>('satellite-search-map',mowerId,mapSha,enabled&&!invalidRange,
    captureCount,positionReadAt,query.toString())
  const episodes = invalidRange ? [] : (layer.data?.episodes??[]).filter(episode=>{
    const date = episode.first_observed.slice(0,10)
    return (!from || date>=from) && (!to || date<=to)
  })
  const current = !layer.busy && layer.data?.status==='ready' && layer.data.registration_read_at===positionReadAt
  const located = current ? episodes.flatMap(episode=>episode.prior_position ? [{id:episode.id,...episode.prior_position}] : []) : []
  const cells = new Map<string,{origin:Point;count:number}>()
  const matched = new Map<string,number>()
  for (const {cell_origin:origin,travel_supported} of located) {
    if (!origin) continue
    const key = origin.join(',')
    const cell = cells.get(key)
    if (cell) cell.count++
    else cells.set(key,{origin,count:1})
    if (travel_supported) matched.set(key,(matched.get(key)??0)+1)
  }
  const travel = layer.data?.travel
  const travelReady = current && !invalidRange && travel?.from_day===(from||null) && travel?.through_day===(to||null)
  const travelCells = travelReady ? travel.cells.map(cell=>{
    const key = cell.origin.join(',')
    const matches = matched.get(key)??0
    return {...cell,key,matches,searches:cells.get(key)?.count??0,
      per100m:layer.data?.truncated ? null : 100_000*matches/cell.distance_mm}
  }) : []
  return {...layer,episodes,located,cells,from,setFrom,to,setTo,invalidRange,showPositions,setShowPositions,selected,setSelected,
    cellLayer,setCellLayer,travelReady,travelCells}
}
