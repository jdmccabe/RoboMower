import {useEffect,useId,useMemo,useRef,useState} from 'react'
import type {FormEvent} from 'react'
import {api} from './api'
import type {CoverageView} from './CuttingCoverage'
import type {CutComparison} from './coverageComparison'
import type {ComparisonReply,ComparisonRequest} from './coverageComparisonWorker'
import {useDisplay} from './preferenceContext'
import type {MapFeature,SiteMapData} from './SiteMapView'

type Window = {map_sha256:string;from_day:string;through_day:string}
type WindowData = Window & {cells:CoverageView['cells']}
type Scope = {mower_id:string;map_sha256:string;earlier_map_sha256:string;registration_read_at:string|null}
type ComparisonStatus = 'needs_registration'|'needs_calibration'|'unverified_revision'|'archive_limit'|'grid_limit'
type Reply = (Scope & {status:'ready';calibration_revision:string;cell_size_mm:number;subcell_size_mm:number;
  windows:{a:WindowData;b:WindowData};earlier_features:MapFeature[]|null}) | (Scope & {status:ComparisonStatus})
type SavedVersion = {source_sha256:string;downloaded_at:string}
type SavedVersions = {mower_id:string;current_sha256:string;versions:SavedVersion[]}
type Evidence = {calibration_revision:string;subcell_size_mm:number;window_a_squares:number;window_b_squares:number}
export type PublishedCutComparison = {windows:{a:Window;b:Window};evidence:Evidence;comparison:CutComparison}

const day=86_400_000
const layerStyle={earlier:{label:'Window A only',color:'#426cab'},both:{label:'Both windows',color:'#217660'},later:{label:'Window B only',color:'#bd7131'}}
const unavailable:Record<ComparisonStatus,string>={
  needs_registration:'Read nearby positions to register this map before comparing.',
  needs_calibration:'Save a measured cut calibration before comparing.',
  unverified_revision:'The saved revision has no unambiguous match to the current EPOS frame.',
  archive_limit:'The saved capture archive exceeds the comparison read limit.',
  grid_limit:'The comparison grid is too large. Choose shorter date windows.',
}

export function CutComparisonLayer({data}:{data:PublishedCutComparison}) {
  const shapes=useMemo(()=>data.comparison.layers.map(layer=>({kind:layer.kind,
    path:layer.paths.map(ring=>`M${ring.map(point=>point.join(',')).join(' ')}Z`).join(' ')})),[data])
  return <g aria-label="Cut history comparison" pointerEvents="none">
    {shapes.map(layer=>layer.path && <path key={layer.kind} data-cut-comparison={layer.kind}
      d={layer.path} fill={layerStyle[layer.kind].color}
      fillOpacity=".78" fillRule="evenodd"/>)}
  </g>
}

function comparisonDownload(data:PublishedCutComparison) {
  const content={format:'robomower-cut-comparison-v1',coordinate_frame:'epos_east_north_mm',
    evidence:'sampled_cutting_footprints',qualification:data.evidence,windows:data.windows,...data.comparison}
  const url=URL.createObjectURL(new Blob([JSON.stringify(content)+'\n'],{type:'application/json'}))
  const link=document.createElement('a')
  link.href=url
  link.download='robomower-cut-comparison.json'
  link.click()
  window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}

function dates() {
  const now=Date.now(),ago=(days:number)=>new Date(now-days*day).toISOString().slice(0,10)
  return {a_from:ago(13),a_through:ago(7),b_from:ago(6),b_through:ago(0)}
}

function validWindow(from:string,through:string) {
  const days=(Date.parse(through)-Date.parse(from))/day
  return Number.isInteger(days) && days>=0 && days<366
}

type ControlsProps = {history:CoverageView;map:SiteMapData;data:PublishedCutComparison|null;shown:boolean;
  onResult:(value:PublishedCutComparison|null)=>void;onShown:(shown:boolean)=>void}

function ComparisonControls({history,map,data,shown,onResult,onShown}:ControlsProps) {
  const id=useId(),display=useDisplay()
  const [range,setRange]=useState(dates),[aMap,setAMap]=useState(map.source_sha256)
  const [versions,setVersions]=useState<SavedVersion[]>([]),[versionMessage,setVersionMessage]=useState('')
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const generation=useRef(0)
  const task=useRef<{worker:Worker;timer:number}|null>(null)
  const valid=validWindow(range.a_from,range.a_through)&&validWindow(range.b_from,range.b_through)
  useEffect(()=>{
    let active=true
    void api<SavedVersions>('site-map/revisions').then(result=>{
      if (!active) return
      if (result.mower_id!==history.mower_id || result.current_sha256!==map.source_sha256) {
        throw new Error('The saved map changed. Refresh the map before choosing a revision.')
      }
      setVersions(result.versions.filter(version=>version.source_sha256!==map.source_sha256))
    }).catch(cause=>{if (active) setVersionMessage(cause instanceof Error?cause.message:'Saved revisions are unavailable.')})
    return ()=>{active=false}
  },[history.mower_id,map.source_sha256])
  useEffect(()=>()=>{
    generation.current++
    if (task.current) {
      window.clearTimeout(task.current.timer)
      task.current.worker.terminate()
      task.current=null
    }
  },[])

  async function compare(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy||!valid) return
    const version=++generation.current
    setBusy(true);setError('');onResult(null)
    const query=new URLSearchParams({...range,expected_mower_id:history.mower_id,expected_map_sha256:map.source_sha256,a_map_sha256:aMap})
    try {
      const reply=await api<Reply>(`coverage/comparison?${query}`)
      if (generation.current!==version) return
      if (reply.mower_id!==history.mower_id || reply.map_sha256!==map.source_sha256 || reply.earlier_map_sha256!==aMap) {
        throw new Error('The comparison target changed. Refresh the map and try again.')
      }
      if (reply.status!=='ready') throw new Error(unavailable[reply.status])
      const {a,b}=reply.windows
      const {calibration_revision,cell_size_mm,subcell_size_mm}=reply
      if (reply.registration_read_at!==history.registration_read_at || calibration_revision!==history.calibration?.revision ||
          a.map_sha256!==aMap || b.map_sha256!==map.source_sha256 || a.from_day!==range.a_from || a.through_day!==range.a_through ||
          b.from_day!==range.b_from || b.through_day!==range.b_through || (aMap!==map.source_sha256 && !reply.earlier_features)) {
        throw new Error('The comparison no longer matches these dates, map or calibration. Refresh the last-cut map.')
      }
      const worker=new Worker(new URL('./coverageComparisonWorker.ts',import.meta.url),{type:'module'})
      function finish(response:ComparisonReply) {
        if (task.current?.worker!==worker || generation.current!==version) return
        window.clearTimeout(task.current.timer)
        worker.terminate()
        task.current=null
        setBusy(false)
        if ('error' in response) setError(response.error)
        else {
          const provenance=({map_sha256,from_day,through_day}:Window):Window=>({map_sha256,from_day,through_day})
          const squares=(data:WindowData)=>data.cells.reduce((sum,cell)=>sum+cell.subcells.length,0)
          onResult({windows:{a:provenance(a),b:provenance(b)},comparison:response.result,evidence:{
            calibration_revision,subcell_size_mm,
            window_a_squares:squares(a),window_b_squares:squares(b),
          }})
        }
      }
      task.current={worker,timer:window.setTimeout(()=>finish({error:'The comparison reached its calculation time limit.'}),5000)}
      worker.onmessage=({data}:MessageEvent<ComparisonReply>)=>finish(data)
      worker.onerror=()=>finish({error:'The comparison could not run.'})
      const grid=(windowData:WindowData)=>({cell_size_mm,subcell_size_mm,cells:windowData.cells})
      worker.postMessage([grid(a),reply.earlier_features??map.features,grid(b),map.features] satisfies ComparisonRequest)
    } catch (cause) {
      if (generation.current!==version) return
      if (task.current) {
        window.clearTimeout(task.current.timer)
        task.current.worker.terminate()
        task.current=null
      }
      setError(cause instanceof Error?cause.message:'Could not compare saved cuts.');setBusy(false)
    }
  }

  const labels={a_from:'Window A start',a_through:'Window A end',b_from:'Window B start',b_through:'Window B end'}
  const amounts=data?.comparison.areas
  const rows=amounts?[
    ['Window A recorded cut',amounts.earlierMm2],['Window B recorded cut',amounts.laterMm2],
    ['Window A cut inside current mowing ground',amounts.retainedMm2],['Window A cut outside current mowing ground',amounts.outsideMm2],
    ['Current ground with no saved evidence in either window',amounts.unknownMm2],
  ] as const:[]
  const squareMetres=(mm2:number)=>mm2>0&&mm2<1000?'<0.001':(mm2/1e6).toFixed(3)
  return <>
    <p>Each window includes both dates in UTC. Window B uses the current boundaries.</p>
    <form className="editor-fields contour-preview-fields" onSubmit={event=>void compare(event)}>
      {(Object.keys(labels) as (keyof typeof labels)[]).map(key=><label key={key}>{labels[key]}<input type="date" value={range[key]}
        required disabled={busy} onChange={event=>{setRange({...range,[key]:event.target.value});onResult(null);setError('')}}/></label>)}
      <div><label htmlFor={id+'map'}>Window A boundaries</label>
        <select id={id+'map'} value={aMap} disabled={busy} onChange={event=>{setAMap(event.target.value);onResult(null);setError('')}}>
          <option value={map.source_sha256}>Current boundaries</option>
          {versions.map(version=><option key={version.source_sha256} value={version.source_sha256}>
            {display.date(version.downloaded_at)} · {version.source_sha256.slice(0,8)}
          </option>)}
        </select>
      </div>
      <button className="button secondary" type="submit" disabled={busy||!valid}>{busy?'Comparing…':'Compare saved cuts'}</button>
    </form>
    {!valid && <p>Choose dates in order and up to 366 days per window.</p>}
    {versionMessage && <p>{versionMessage}</p>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {data && <>
      <label><input type="checkbox" checked={shown} onChange={event=>onShown(event.target.checked)}/>Show cut comparison on map</label>
      <div className="coverage-age-legend" aria-label="Cut comparison legend">
        {data.comparison.layers.map(layer=><span key={layer.kind}><i style={{backgroundColor:layerStyle[layer.kind].color}}/>
          {layerStyle[layer.kind].label} · {squareMetres(layer.areaMm2)} m²</span>)}
      </div>
      <div className="table-scroll pattern-comparison-table resume-pattern-table"><table aria-label="Cut history comparison totals">
        <thead><tr><th scope="col">Measure</th><th scope="col">Area (m²)</th></tr></thead>
        <tbody>{rows.map(([label,value])=><tr key={label}><th scope="row">{label}</th><td>{squareMetres(value)}</td></tr>)}</tbody>
      </table></div>
      <p>Blank ground has no saved cut evidence in these windows. The comparison uses sampled footprints.</p>
      <details><summary>Inspect coverage evidence</summary>
        <p>Footprints require measured blade feedback, verified positions and the saved calibration for each capture.</p>
        <p>Before boundary clipping, window A has {data.evidence.window_a_squares.toLocaleString()} qualified squares and
          window B has {data.evidence.window_b_squares.toLocaleString()}. Each square is {data.evidence.subcell_size_mm} mm wide.</p>
        <p>Calibration history through revision {data.evidence.calibration_revision.slice(0,8)}.</p>
      </details>
      <button className="button secondary" type="button" onClick={()=>comparisonDownload(data)}>Download cut comparison</button>
    </>}
  </>
}

export function CuttingCoverageComparison({history,map,data,shown,onResult,onShown}:Omit<ControlsProps,'history'> & {history:CoverageView|null}) {
  const [open,setOpen]=useState(false)
  return <section className="native-sensor-panel" aria-label="Cut coverage comparison">
    <details onToggle={event=>{
      setOpen(event.currentTarget.open)
      if (!event.currentTarget.open) onResult(null)
    }}>
      <summary>Compare saved cut coverage</summary>
      {open && (history ? <ComparisonControls key={`${history.registration_read_at}:${history.calibration?.revision}`} history={history}
        map={map} data={data} shown={shown} onResult={onResult} onShown={onShown}/> :
        <p>Register the current map and save a measured cut calibration to compare.</p>)}
    </details>
  </section>
}
