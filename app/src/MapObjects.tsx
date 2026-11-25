import {useEffect,useMemo,useRef,useState} from 'react'
import {RefreshCw} from 'lucide-react'
import {api} from './api'
import type {Action} from './CommandPanel'
import type {MapFeature} from './SiteMapView'
import type {Detail} from './useDetail'
import {useDetail} from './useDetail'
import type {WorkArea,Workspace} from './types'
import {mapKindLabels,mapKindOrder,sortedMapObjects,workAreaForObject,zoneForObject} from './mapObjectModel'
import type {StayOutZones} from './mapObjectModel'

export function MapObjects({features,selected,onSelect,workspace:w,act,busy,onStates}:{
  features:MapFeature[];selected:string|null;onSelect:(feature:MapFeature)=>void;
  workspace:Workspace;act:Action;busy:boolean;
  onStates:(states:Record<string,boolean>)=>void;
}) {
  const sorted=useMemo(()=>sortedMapObjects(features),[features])
  const buttons=useRef(new Map<string,HTMLButtonElement>())
  const mounted=useRef(true),locked=useRef(false)
  const [pending,setPending]=useState<string|null>(null),[message,setMessage]=useState(''),[error,setError]=useState('')
  const [submitted,setSubmitted]=useState<Record<string,string>>({})
  const [lastRequest,setLastRequest]=useState<{id:string;label:string;enabled:boolean}|null>(null)
  const [reported,setReported]=useState<Record<number,{enabled:boolean;at:string}>>({})
  const [zoneRead,setZoneRead]=useState<Detail<StayOutZones>|null>(null)
  const zoneRevision=w.commands?.filter(c=>c.kind==='SetStayOutZone').map(c=>`${c.id}:${c.verification?.observed_at??''}`).join(',')??''
  const zoneDetail=useDetail<StayOutZones>('zones',w.snapshot.mower.id,w.mode==='live'&&w.snapshot.capabilities.stayOutZones===true,
    undefined,`${w.installation_revision??''}:${zoneRevision}`)
  const zoneDocument=zoneRead&&(!zoneDetail.result||Date.parse(zoneRead.observed_at)>Date.parse(zoneDetail.result.observed_at))?zoneRead:zoneDetail.result
  const zones=useMemo(()=>Array.isArray(zoneDocument?.data.zones)?zoneDocument.data.zones:[],[zoneDocument])
  useEffect(()=>{
    const states:Record<string,boolean>={}
    for(const feature of features){
      const area=workAreaForObject(feature,features,w.snapshot.work_areas),zone=zoneForObject(feature,features,zones)
      const enabled=area?.enabled??zone?.enabled
      if(typeof enabled==='boolean')states[feature.id]=enabled
    }
    onStates(states)
  },[features,w.snapshot.work_areas,zones,onStates])
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[])
  useEffect(()=>{if(selected)buttons.current.get(selected)?.scrollIntoView({block:'nearest',inline:'nearest'})},[selected])

  async function toggle(feature:MapFeature,enabled:boolean) {
    const area=workAreaForObject(feature,features,w.snapshot.work_areas)
    const zone=zoneForObject(feature,features,zones)
    if(locked.current||!area&&!zone)return
    locked.current=true;setPending(feature.id);setMessage('');setError('');setLastRequest(null)
    try {
      const detail=area?await api<Detail<WorkArea>>(`details/work-area/download?area_id=${area.workAreaId}`,{}):
        await api<Detail<StayOutZones>>('details/zones/download',{})
      if(!mounted.current)return
      if(detail.status!=='ready'||detail.mower_id!==w.snapshot.mower.id||(detail.installation_revision??null)!==(w.installation_revision??null))
        throw new Error('The mower or installation changed. Refresh before changing this object.')
      let current:boolean,params:Record<string,unknown>,kind:string
      if(area){
        const value=(detail as Detail<WorkArea>).data
        if(value.workAreaId!==area.workAreaId||typeof value.enabled!=='boolean')throw new Error('The current area state is unavailable.')
        current=value.enabled;kind='SetArea'
        setReported(previous=>({...previous,[area.workAreaId]:{enabled:current,at:detail.observed_at}}))
        params={area_id:area.workAreaId,changes:{enable:enabled},expected:{enable:current}}
      }else{
        const value=detail as Detail<StayOutZones>
        setZoneRead(value)
        if(value.data.dirty!==false)throw new Error('Synchronize the zones in Automower Connect before changing them.')
        const matches=value.data.zones?.filter(z=>z.id.toLowerCase()===zone!.id.toLowerCase())??[]
        if(matches.length!==1||typeof matches[0].enabled!=='boolean'||matches[0].name!==zone!.name)throw new Error('The zone changed. Refresh the map before changing it.')
        current=matches[0].enabled;kind='SetStayOutZone'
        params={zone_id:matches[0].id,enabled,expected_enabled:current,expected_name:matches[0].name}
      }
      if(current===enabled){setMessage(`${feature.label} is already ${enabled?'enabled':'disabled'}.`);return}
      const id=crypto.randomUUID()
      setLastRequest({id,label:feature.label,enabled})
      setSubmitted(previous=>({...previous,[feature.id]:id}))
      const ok=await act('commands',{request_id:id,expected_mower_id:w.snapshot.mower.id,kind,params:{...params,
        ...(detail.installation_revision?{expected_installation_revision:detail.installation_revision}:{})}})
      if(mounted.current)setMessage(ok?`${enabled?'Enable':'Disable'} requested for ${feature.label}. Waiting for reported state.`:
        'The change is unconfirmed. Check the command status before trying again.')
    }catch(e){if(mounted.current)setError(e instanceof Error?e.message:'Could not change the map object.')}
    finally{locked.current=false;if(mounted.current)setPending(null)}
  }

  const lastCommand=lastRequest&&w.commands?.find(c=>c.id===lastRequest.id)
  const verified=lastCommand?.verification?.matches===true
  const status=verified&&lastRequest?`${lastRequest.label} is reported ${lastRequest.enabled?'enabled':'disabled'}.`:
    lastCommand&&['not_sent','rejected','uncertain'].includes(lastCommand.status)?lastCommand.message:message
  return <aside className="map-objects" aria-label="Map objects">
    <div className="map-objects-heading"><h3>Map objects</h3><span>{features.length}</span>
      {w.mode==='live'&&w.snapshot.capabilities.stayOutZones===true&&<button className="icon-button" aria-label="Refresh zone states"
        title="Refresh zone states" disabled={zoneDetail.busy||pending!==null||busy} onClick={()=>void zoneDetail.download()}><RefreshCw size={14}/></button>}
    </div>
    <p className="map-objects-help">Checkboxes enable or disable objects on the mower.</p>
    <div className="map-object-scroll">{mapKindOrder.map(kind=>{
      const group=sorted.filter(feature=>feature.kind===kind)
      return group.length>0&&<section key={kind} aria-label={mapKindLabels[kind]}>
        <h4>{mapKindLabels[kind]}</h4><ul>{group.map(feature=>{
          const area=workAreaForObject(feature,features,w.snapshot.work_areas)
          const zone=zoneForObject(feature,features,zones)
          const fresh=area&&reported[area.workAreaId]
          const enabled=fresh&&Date.parse(fresh.at)>Date.parse(w.snapshot.observed_at)?fresh.enabled:area?.enabled??zone?.enabled
          const supported=w.mode==='live'&&(w.snapshot.capabilities.workAreas===true&&!!area||
            w.snapshot.capabilities.stayOutZones===true&&!!zone&&zoneDocument?.data.dirty===false&&!zoneDetail.busy)
          const command=w.commands?.find(c=>c.id===submitted[feature.id])
          const awaiting=!!submitted[feature.id]&&(!command||['preparing','submitting','accepted','uncertain'].includes(command.status)&&command.verification?.matches!==true)
          const reason=!supported?(feature.kind==='stay_out'?zoneDetail.busy?'Reading zone states…':zoneDocument?.data.available===false?
            'The cloud did not return zone controls for this mower.':zoneDocument?.data.dirty===true?
            'Synchronize the zones in Automower Connect before changing them.':'No unique synchronized stay-out zone matches this object.':
            feature.kind==='work_area'?'No unique controllable work area matches this object.':
            'Mower enable/disable control is not implemented for this object type.'):
            awaiting?'A change is pending. Check its command status.':undefined
          return <li key={feature.id} className={selected===feature.id?'selected':''} data-object-row={feature.id}>
            <input type="checkbox" aria-label={`Enable ${feature.label||'unnamed object'}`} checked={enabled===true}
              ref={node=>{if(node)node.indeterminate=enabled===undefined}} title={reason}
              disabled={!supported||busy||pending!==null||awaiting||w.snapshot.connected===false}
              onChange={e=>void toggle(feature,e.target.checked)}/>
            <button type="button" ref={node=>{if(node)buttons.current.set(feature.id,node);else buttons.current.delete(feature.id)}}
              aria-label={feature.label||'Unnamed object'} aria-pressed={selected===feature.id} onClick={()=>onSelect(feature)} title={feature.label}>
              <span>{feature.label||'Unnamed object'}</span><small>{pending===feature.id?'Reading current state…':awaiting?'Change pending':
                !supported?'Control unavailable':enabled===true?'Enabled':enabled===false?'Disabled':'State not reported'}</small>
            </button>
          </li>
        })}</ul>
      </section>
    })}</div>
    {status&&<p className="map-object-status" role="status">{status}</p>}
    {error&&<p className="map-object-status error" role="alert">{error}</p>}
    {zoneDetail.error&&<p className="map-object-status error" role="alert">{zoneDetail.error}</p>}
    {zoneDocument?.data.available===false&&<p className="map-object-status" role="status">The cloud returned no zone controls. Zone enable/disable is unavailable.</p>}
  </aside>
}
