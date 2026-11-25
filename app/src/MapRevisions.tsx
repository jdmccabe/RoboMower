import {useEffect,useState} from 'react'
import {GitCompareArrows,RefreshCw} from 'lucide-react'
import {api} from './api'
import {fitBounds} from './mapGeometry'
import {useDisplay} from './preferenceContext'
import type {Bounds} from './mapGeometry'
import type {MapFeature} from './SiteMapView'
import './map-revisions.css'

type Version={source_sha256:string;downloaded_at:string;first_downloaded_at:string;downloads:number;geometry_count:number;point_count:number}
type Versions={status:string;mower_id?:string;versions:Version[];truncated?:boolean;invalid_downloads?:number}
type Comparison={mower_id:string;before_sha256:string;after_sha256:string;bounds:Bounds;counts:Record<string,number>;direct_route_changes:number;frame_alignment:string;note:string;changes:{change:string;before:MapFeature|null;after:MapFeature|null;geometry_changed?:boolean;label_changed?:boolean;kind_changed?:boolean}[]}
function Contents({mowerId}:{mowerId:string}){
 const [list,setList]=useState<Versions|null>(null),[before,setBefore]=useState(''),[after,setAfter]=useState(''),[comparison,setComparison]=useState<Comparison|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[showUnchanged,setShowUnchanged]=useState(true),display=useDisplay()
 useEffect(()=>{let active=true;void api<Versions>('site-map/revisions').then(r=>{if(!active)return;if(r.mower_id!==mowerId)throw new Error('The selected mower changed. Reload the map.');setList(r);setBefore(r.versions[1]?.source_sha256??r.versions[0]?.source_sha256??'');setAfter(r.versions[0]?.source_sha256??'')}).catch(e=>{if(active)setError(e instanceof Error?e.message:'Could not load saved versions.')});return()=>{active=false}},[mowerId])
 async function refreshList(){setBusy(true);setError('');try{const r=await api<Versions>('site-map/revisions');if(r.mower_id!==mowerId)throw new Error('The selected mower changed. Reload the map.');setList(r);setBefore(r.versions[1]?.source_sha256??r.versions[0]?.source_sha256??'');setAfter(r.versions[0]?.source_sha256??'');setComparison(null)}catch(e){setError(e instanceof Error?e.message:'Could not load saved versions.')}finally{setBusy(false)}}
 async function compare(){setBusy(true);setError('');try{const r=await api<Comparison>('site-map/compare',{expected_mower_id:mowerId,before_sha256:before,after_sha256:after});if(r.mower_id!==mowerId||r.before_sha256!==before||r.after_sha256!==after)throw new Error('The comparison target changed. Try again after reloading the map.');setComparison(r)}catch(e){setError(e instanceof Error?e.message:'Comparison failed.')}finally{setBusy(false)}}
 const view=comparison?fitBounds(comparison.bounds):null
 const drawing=comparison?.changes.flatMap((change,index)=>{
  if(change.change==='unchanged')return showUnchanged&&change.after?[{key:`same-${index}`,kind:'unchanged',feature:change.after}]:[]
  return [...(change.before?[{key:`before-${index}`,kind:'before',feature:change.before}]:[]),...(change.after?[{key:`after-${index}`,kind:'after',feature:change.after}]:[])]
 })??[]
 return <div className="revision-contents">{error&&<div className="notice error" role="alert">{error}</div>}
  <p>Compare previously downloaded exports. Refresh map saves a new export; repeated identical downloads count as one version. Viewing a comparison keeps the current map and mower unchanged.</p><button className="button secondary" disabled={busy} onClick={()=>void refreshList()}><RefreshCw size={14}/>Refresh saved version list</button>
  {list?.versions.length?<><div className="revision-controls">{(['before','after'] as const).map(which=><label key={which}>{which==='before'?'Before':'After'}<select disabled={busy} aria-label={`Map version ${which}`} value={which==='before'?before:after} onChange={e=>{(which==='before'?setBefore:setAfter)(e.target.value);setComparison(null)}}>{list.versions.map(v=><option key={v.source_sha256} value={v.source_sha256}>{display.date(v.downloaded_at)} · {v.geometry_count} objects · {v.source_sha256.slice(0,8)}</option>)}</select></label>)}<button className="button secondary" disabled={busy||!before||!after} onClick={()=>void compare()}>{busy?<RefreshCw size={15} className="spin"/>:<GitCompareArrows size={15}/>}Compare saved maps</button></div>
  <p className="small-note">{list.versions.length} distinct saved export{list.versions.length===1?'':'s'} from the most recent 50 downloads, up to 32 MiB.{list.truncated?' Older downloads are outside this bounded view.':''}{list.invalid_downloads?` ${list.invalid_downloads} unreadable download(s) skipped.`:''}</p></>:<p>{list?'No saved raw map exports are available. Use Refresh map above.':'Reading saved map versions…'}</p>}
  {comparison&&view&&<div className="map-comparison" aria-label="Saved map comparison"><div className="comparison-counts" role="status">{Object.entries(comparison.counts).map(([key,count])=><span key={key}>{count} {key}</span>)}<span>{comparison.direct_route_changes} directly changed route objects</span></div>
   {comparison.frame_alignment!=='same_export'&&<div className="notice">Coordinate-frame alignment between exports is unverified. An origin change can move every object; no realignment or route-validity check is performed.</div>}
   <div className="revision-legend"><span className="old-version">Before / removed</span><span className="new-version">After / added</span><label><input type="checkbox" checked={showUnchanged} onChange={e=>setShowUnchanged(e.target.checked)}/>Show unchanged objects</label></div>
   <svg className="revision-canvas" role="img" aria-label="Map revision comparison" viewBox={`${view.x} ${view.y} ${view.width} ${view.height}`}>{drawing.map(({key,kind,feature:f})=>{const props={points:f.points.map(p=>p.join(',')).join(' '),className:`revision-${kind}`,'data-revision-change':kind,vectorEffect:'non-scaling-stroke' as const};return f.shape==='polygon'?<polygon key={key} {...props}><title>{f.label||f.kind}</title></polygon>:<polyline key={key} {...props}><title>{f.label||f.kind}</title></polyline>})}</svg>
   <details><summary>Changed objects</summary><ul className="revision-object-list">{comparison.changes.filter(c=>c.change!=='unchanged').map((c,i)=><li key={i}><strong>{c.change}: {c.after?.label||c.before?.label||c.after?.kind||c.before?.kind}</strong>{c.geometry_changed&&' · geometry'}{c.label_changed&&' · name'}{c.kind_changed&&' · type'}</li>)}</ul>{!comparison.changes.some(c=>c.change!=='unchanged')&&<p>The exported objects are unchanged.</p>}</details>
   <p className="small-note">{comparison.note} Unnamed objects with changed geometry and no stable ID are shown as removed and added, rather than guessed matches.</p>
  </div>}
 </div>
}
export function MapRevisions({mowerId}:{mowerId:string}){const [open,setOpen]=useState(false);return <details className="panel map-revision-panel" onToggle={e=>setOpen(e.currentTarget.open)}><summary><GitCompareArrows size={19}/>Saved map versions & comparison</summary>{open&&<Contents mowerId={mowerId}/>}</details>}
