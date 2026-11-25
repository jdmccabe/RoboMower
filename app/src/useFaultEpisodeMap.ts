import {useState} from 'react'
import {useNativeMapLayer} from './useNativeMapLayer'
import type {DetourGridInput} from './detourPreview'
import type {Travel} from './useSatelliteSearchMap'

export type Point = [number,number]
export type FaultEpisodeCategory = 'trapped'|'dock'|'collision'
export type FaultEpisode = {
  id:string; category:FaultEpisodeCategory; code:number; first_observed:string; observed_span_seconds:number;
  closure_observed_at:string|null;
  beginning:'transition_observed'|'active_when_first_seen';
  outcome:'active_at_last_report'|'reported_cleared'|'different_error'|'observation_gap';
  location_status:'needs_registration'|'no_qualified_cell'|'conflicting_positions'|'stationary_during_report_span';
  position:{point:Point; cell_origin:Point; accuracy_mm:number; read_at:string}|null;
}
type EpisodeMap = {
  mower_id:string; map_sha256:string; registration_read_at:string|null; status:'ready'|'needs_registration';
  categories:{id:FaultEpisodeCategory; label:string}[]; episodes:FaultEpisode[]; cell_size_mm:number; truncated:boolean; travel?:Travel;
}
export const faultEpisodeOutcomes:Record<FaultEpisode['outcome'],string> = {
  active_at_last_report:'Active at last report',reported_cleared:'Fresh report showed clear',
  different_error:'A different error was reported',observation_gap:'Observation gap · outcome unknown',
}

export function useFaultEpisodeMap(mowerId:string,mapSha:string,enabled:boolean,captureCount:number,positionReadAt:string|null) {
  const [category,setCategory]=useState<FaultEpisodeCategory>('trapped'),[from,setFrom]=useState(''),[through,setThrough]=useState('')
  const invalidRange=!!from&&!!through&&from>through
  const query=new URLSearchParams()
  if (from) query.set('from_day',from)
  if (through) query.set('through_day',through)
  const layer=useNativeMapLayer<EpisodeMap,never>('fault-episode-map',mowerId,mapSha,enabled&&!invalidRange,
    captureCount,positionReadAt,query.toString())
  const inRange=invalidRange?[]:(layer.data?.episodes??[]).filter(episode=>{
    const day=episode.first_observed.slice(0,10)
    return (!from||day>=from)&&(!through||day<=through)
  })
  const episodes=inRange.filter(episode=>episode.category===category)
  const {data}=layer
  const current=!!positionReadAt&&!layer.busy&&!layer.error&&data?.status==='ready'&&data.registration_read_at===positionReadAt
    && data.mower_id===mowerId&&data.map_sha256===mapSha
  const cells=new Map<string,{origin:Point; count:number}>()
  const positions=new Map<string,NonNullable<FaultEpisode['position']>>()
  if (current) for (const episode of episodes) {
    if (!episode.position||episode.location_status!=='stationary_during_report_span') continue
    positions.set(episode.id,episode.position)
    const origin=episode.position.cell_origin,key=origin.join(',')
    const cell=cells.get(key)
    if (cell) cell.count++
    else cells.set(key,{origin,count:1})
  }
  const routeInput:DetourGridInput|null=current&&!invalidRange ?
    {cellSizeMm:data.cell_size_mm,origins:[...cells.values()].map(cell=>cell.origin)} : null
  const routeFilterKey=JSON.stringify([category,from,through])
  const savedTravel=data?.travel
  const travel=current&&!invalidRange&&savedTravel?.from_day===(from||null)&&savedTravel.through_day===(through||null) ? savedTravel : null
  const travelByCell=new Map(travel&&!travel.limit_reached ? travel.cells.map(cell=>[cell.origin.join(','),cell]) : [])
  return {...layer,category,setCategory,from,setFrom,through,setThrough,invalidRange,inRange,episodes,cells,positions,
    routeInput,routeFilterKey,travel,travelByCell}
}
