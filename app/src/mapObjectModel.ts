import type {MapFeature,MapKind} from './SiteMapView'
import type {WorkArea} from './types'
export type StayOutZone={id:string;name:string;enabled:boolean}
export type StayOutZones={available?:boolean;dirty:boolean|null;zones:StayOutZone[]|null}

export const mapKindOrder:MapKind[]=['work_area','stay_out','transport_path','connection','other_boundary']
export const mapKindLabels:Record<MapKind,string>={work_area:'Work areas',stay_out:'Stay-out zones',
  transport_path:'Transport paths',connection:'Other connections',other_boundary:'Other boundaries'}
const normalized=(name:string)=>name.normalize('NFC').trim().toLowerCase()

export function sortedMapObjects(features:MapFeature[]) {
  return [...features].sort((a,b)=>mapKindOrder.indexOf(a.kind)-mapKindOrder.indexOf(b.kind)||
    a.label.localeCompare(b.label,undefined,{numeric:true,sensitivity:'base'})||a.id.localeCompare(b.id))
}

export function workAreaForObject(feature:MapFeature,features:MapFeature[],areas:WorkArea[]):WorkArea|null {
  if(feature.kind!=='work_area')return null
  const source=feature.source_id
  if(source&&/^(0|[1-9][0-9]*)$/.test(source)) {
    const matches=areas.filter(area=>String(area.workAreaId)===source)
    if(matches.length===1&&features.filter(f=>f.kind==='work_area'&&f.source_id===source).length===1)return matches[0]
    return null
  }
  const name=normalized(feature.label)
  if(!name||features.filter(f=>f.kind==='work_area'&&normalized(f.label)===name).length!==1)return null
  const matches=areas.filter(area=>normalized(area.name)===name)
  return matches.length===1?matches[0]:null
}

export function zoneForObject(feature:MapFeature,features:MapFeature[],zones:StayOutZone[]):StayOutZone|null {
  if(feature.kind!=='stay_out')return null
  zones=zones.filter(zone=>zone&&typeof zone.id==='string'&&typeof zone.name==='string'&&typeof zone.enabled==='boolean')
  const source=feature.source_id?.toLowerCase()
  if(source&&/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(source)) {
    const matches=zones.filter(zone=>zone.id.toLowerCase()===source)
    return matches.length===1&&features.filter(f=>f.kind==='stay_out'&&f.source_id?.toLowerCase()===source).length===1?matches[0]:null
  }
  const name=normalized(feature.label)
  if(!name||features.filter(f=>f.kind==='stay_out'&&normalized(f.label)===name).length!==1)return null
  const matches=zones.filter(zone=>normalized(zone.name)===name)
  return matches.length===1?matches[0]:null
}
