import {useEffect,useId,useRef,useState} from 'react'
import type {FormEvent} from 'react'
import type {DetourGridInput,DetourPreview,DetourTerrainInput} from './detourPreview'
import type {DetourReply,DetourRequest} from './detourPreviewWorker'
import {MAX_DETOUR_CELLS_PER_SOURCE} from './faultReports'
import type {Camera} from './mapGeometry'
import type {MapFeature} from './SiteMapView'

type Point = [number,number]
export type DetourEndpoint = 'start'|'finish'
export type DetourEndpoints = Record<DetourEndpoint,Point|null>
type TerrainSource = Omit<DetourTerrainInput,'limitDeg'>

export function DetourPreviewLayer({preview,endpoints,camera}:{preview:DetourPreview|null;endpoints:DetourEndpoints;camera:Camera}) {
  const radius = Math.min(camera.width,camera.height)/120
  const terrain=preview?.terrain
  const faults=preview?.faults
  const episodes=preview?.episodes
  return <g pointerEvents="none" aria-label="Route comparison on the map">
    {faults?.origins.map(([x,y])=><rect key={`${x},${y}`} x={x} y={y} width={faults.cellSizeMm} height={faults.cellSizeMm}
      className="detour-report-cell" data-detour-report={`${x},${y}`} vectorEffect="non-scaling-stroke">
      <title>Selected trapped or chassis collision report cell</title>
    </rect>)}
    {episodes?.origins.map(([x,y])=><rect key={`episode:${x},${y}`} x={x} y={y} width={episodes.cellSizeMm} height={episodes.cellSizeMm}
      className="detour-episode-cell" data-detour-episode={`${x},${y}`} vectorEffect="non-scaling-stroke">
      <title>Selected stationary fault episode cell</title>
    </rect>)}
    {terrain?.steepOrigins.map(([x,y])=><rect key={`${x},${y}`} x={x} y={y} width={terrain.cellSizeMm} height={terrain.cellSizeMm}
      className="detour-steep-cell" data-detour-steep={`${x},${y}`} vectorEffect="non-scaling-stroke">
      <title>Measured slope above the selected limit with the planning margin</title>
    </rect>)}
    {preview?.baseline && <polyline data-detour-route="baseline" aria-label="Shortest preview" className="detour-route baseline"
      points={preview.baseline.points.map(point=>point.join(',')).join(' ')} vectorEffect="non-scaling-stroke"/>}
    {preview?.detour && <polyline data-detour-route="alternative" aria-label="Detour" className="detour-route alternative"
      points={preview.detour.points.map(point=>point.join(',')).join(' ')} vectorEffect="non-scaling-stroke"/>}
    {endpoints.start && <circle data-detour-endpoint="start" cx={endpoints.start[0]} cy={endpoints.start[1]} r={radius}
      fill="#284c75" stroke="white" vectorEffect="non-scaling-stroke"/>}
    {endpoints.finish && <circle data-detour-endpoint="finish" cx={endpoints.finish[0]} cy={endpoints.finish[1]} r={radius}
      fill="#7b3e8a" stroke="white" vectorEffect="non-scaling-stroke"/>}
  </g>
}

const outcome = {
  baseline_blocked:'No route was found within the work area at the selected clearance.',
  endpoint_clearance:'Choose endpoints inside the work area with enough clearance from boundaries and stay-out zones.',
  search_limit:'The route search reached its complexity limit.',
}
const distance = (mm:number)=>`${(mm/1000).toFixed(2)} m`
const angle = (degrees:number|null)=>degrees===null?'—':`${degrees.toFixed(1)}°`

function previewMessage(preview:DetourPreview) {
  const labels=['search']
  if (preview.faults) labels.push('report')
  if (preview.episodes) labels.push('observed episode')
  if (preview.terrain) labels.push('steep terrain')
  const cells=`${new Intl.ListFormat('en',{type:'conjunction'}).format(labels)} cells`
  if (preview.status==='baseline_clear') {
    if (!preview.flaggedCells && !preview.faults && !preview.episodes && !preview.terrain) {
      return 'The shortest preview fits. This area has no mapped search cells for the selected dates.'
    }
    return `The shortest preview clears the selected ${cells}.`
  }
  if (preview.status==='detour_found') return `A detour clears the selected ${cells}.`
  if (preview.status==='detour_blocked') return `No route clearing the selected ${cells} was found. The shortest preview is still available.`
  return outcome[preview.status]
}

export function DetourPreviewPanel({area,areas,features,registered,evidenceReady,truncated,flags,cellSizeMm,terrain,terrainMessage,
  faults,faultMessage,faultTruncated,episodes,episodeMessage,episodeTruncated,
  endpoints,pick,preview,onArea,onPick,onPreview}:{
  area:MapFeature|null;areas:MapFeature[];features:MapFeature[];registered:boolean;evidenceReady:boolean;truncated:boolean;
  terrain:TerrainSource|null;terrainMessage:string;
  faults:DetourGridInput|null;faultMessage:string;faultTruncated:boolean;
  episodes:DetourGridInput|null;episodeMessage:string;episodeTruncated:boolean;
  flags:Point[];cellSizeMm:number;endpoints:DetourEndpoints;pick:DetourEndpoint|null;preview:DetourPreview|null;
  onArea:(id:string)=>void;onPick:(endpoint:DetourEndpoint|null)=>void;onPreview:(preview:DetourPreview|null)=>void;
}) {
  const id=useId()
  const [clearance,setClearance]=useState('0.50')
  const [avoidSlope,setAvoidSlope]=useState(false),[limit,setLimit]=useState('')
  const [avoidFaults,setAvoidFaults]=useState(false)
  const [avoidEpisodes,setAvoidEpisodes]=useState(false)
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const slopeLimit=Number(limit)
  const slopeReady=terrain && Number.isFinite(slopeLimit) && slopeLimit>=.1 && slopeLimit<=terrain.referenceDeg
  const faultReady=faults && faults.origins.length<=MAX_DETOUR_CELLS_PER_SOURCE
  const episodeReady=episodes && episodes.origins.length<=MAX_DETOUR_CELLS_PER_SOURCE
  const sourcesReady=evidenceReady && (!avoidSlope||slopeReady) && (!avoidFaults||faultReady) && (!avoidEpisodes||episodeReady)
  const routes=[['Shortest preview',preview?.baseline],['Detour',preview?.detour]] as const
  const job=useRef<{worker:Worker;timeout:number}|null>(null)
  useEffect(()=>()=>{
    if (job.current) {
      window.clearTimeout(job.current.timeout)
      job.current.worker.terminate()
      job.current=null
    }
  },[])

  function clear() {onPreview(null);setError('')}

  function generate(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!area || !sourcesReady || !endpoints.start || !endpoints.finish || pick || job.current) return
    setBusy(true)
    clear()
    try {
      const worker=new Worker(new URL('./detourPreviewWorker.ts',import.meta.url),{type:'module'})
      function finish(reply:DetourReply) {
        if (job.current?.worker!==worker) return
        window.clearTimeout(job.current.timeout)
        worker.terminate()
        job.current=null
        setBusy(false)
        if ('preview' in reply) onPreview(reply.preview)
        else setError(reply.error)
      }
      job.current={worker,timeout:window.setTimeout(()=>finish({error:'The detour exceeded its calculation time limit.'}),5000)}
      worker.onmessage=({data}:MessageEvent<DetourReply>)=>finish(data)
      worker.onerror=()=>finish({error:'The route calculation could not run.'})
      const request:DetourRequest=[area,features,endpoints.start,endpoints.finish,Math.round(Number(clearance)*1000),flags,cellSizeMm,
        avoidSlope && terrain ? {...terrain,limitDeg:slopeLimit} : undefined,avoidFaults?faults??undefined:undefined,
        avoidEpisodes?episodes??undefined:undefined]
      worker.postMessage(request)
    } catch {
      if (job.current) {
        window.clearTimeout(job.current.timeout)
        job.current.worker.terminate()
        job.current=null
      }
      setBusy(false)
      setError('The route calculation could not start.')
    }
  }

  return <section className="contour-preview-panel detour-preview-panel" aria-label="Detour preview">
    <h4>Detour preview</h4>
    <p>Compare a route within one work area with a detour around mapped searches, selected fault reports, observed episodes and measured steep terrain.</p>
    {!registered ? <p>Read nearby installation positions to register this EPOS map.</p> : <>
      <label htmlFor={id+'area'}>Work area for detour</label>
      <select id={id+'area'} value={area?.id??''} onChange={event=>onArea(event.target.value)}>
        <option value="">Select a work area</option>
        {areas.map(feature=><option key={feature.id} value={feature.id}>{feature.label||feature.id}</option>)}
      </select>
      {!evidenceReady && <p>Wait for the saved satellite searches for these dates, or refresh them below.</p>}
      {truncated && <p>The comparison uses the available records from the latest 200 saved searches.</p>}
      {area && <>
        <div className="detour-pick-controls">
          <button className="button secondary" type="button" disabled={busy} onClick={()=>{setError('');onPick('start')}}>Choose route start</button>
          <button className="button secondary" type="button" disabled={busy} onClick={()=>{setError('');onPick('finish')}}>Choose route finish</button>
          {pick && <button className="button secondary" type="button" onClick={()=>onPick(null)}>Cancel point selection</button>}
        </div>
        <p>{pick ? `Select the ${pick} on the map.` : `${endpoints.start?'Start set':'Choose a start'} · ${endpoints.finish?'Finish set':'Choose a finish'}`}</p>
        <form className="editor-fields contour-preview-fields" onSubmit={generate}>
          <label>Route clearance (m)<input type="number" min="0.05" max="10" step="0.01" required value={clearance} disabled={busy}
            onChange={event=>{setClearance(event.target.value);clear()}}/></label>
          <label className="detour-slope-toggle"><input type="checkbox" checked={avoidFaults} disabled={busy}
            onChange={event=>{setAvoidFaults(event.target.checked);clear()}}/>Avoid selected trapped and collision report cells</label>
          <label className="detour-slope-toggle"><input type="checkbox" checked={avoidEpisodes} disabled={busy}
            onChange={event=>{setAvoidEpisodes(event.target.checked);clear()}}/>Avoid selected observed episode cells</label>
          <label className="detour-slope-toggle"><input type="checkbox" checked={avoidSlope} disabled={busy}
            onChange={event=>{setAvoidSlope(event.target.checked);clear()}}/>Avoid steep measured cells</label>
          {avoidSlope && terrain && <label>Slope limit (°)<input type="number" min="0.1" max={terrain.referenceDeg} step="0.1" required
            value={limit} disabled={busy} onChange={event=>{setLimit(event.target.value);clear()}}/></label>}
          <button className="button secondary" disabled={busy||!!pick||!sourcesReady||!endpoints.start||!endpoints.finish}>
            {busy?'Calculating…':'Compare routes'}
          </button>
          {preview && <button className="button secondary" type="button" onClick={()=>onPreview(null)}>Clear route preview</button>}
        </form>
        {avoidFaults && <>
          {faults ? <p>{faults.origins.length} selected report cells from the fault-report heat map. The reported GPS fix age and accuracy are unknown.</p>
            : <p>{faultMessage}</p>}
          {faults && !faultReady && <p>Narrow the fault filters to at most {MAX_DETOUR_CELLS_PER_SOURCE} report cells.</p>}
          {faultTruncated && <p>Report filters apply to the latest 2,000 saved reports.</p>}
        </>}
        {avoidEpisodes && <>
          {episodes ? <p>{episodes.origins.length} selected stationary {episodes.origins.length===1?'cell':'cells'} from Observed fault episodes. The episode type and UTC dates apply.</p>
            : <p>{episodeMessage}</p>}
          {episodes && !episodeReady && <p>Narrow the episode filters to at most {MAX_DETOUR_CELLS_PER_SOURCE} cells.</p>}
          {episodeTruncated && <p>Episode filters apply to the latest 200 saved episodes.</p>}
        </>}
        {avoidSlope && (terrain ? <p>Use a limit within the {terrain.referenceDeg}° calibration reference. The planner adds the cell spread, calibration check error, and 0.1° for rounding.</p>
          : <p>{terrainMessage}</p>)}
        {avoidSlope && terrain && !terrain.directionReady && <p>A current downhill calibration adds climb, descent, and side-slope estimates.</p>}
      </>}
    </>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {preview && <>
      <p role="status">{previewMessage(preview)}</p>
      {preview.faults && <p>{preview.faults.origins.length} report cells near this work area · {preview.faults.cellSizeMm/1000} m cells.</p>}
      {preview.episodes && <p>{preview.episodes.origins.length} episode {preview.episodes.origins.length===1?'cell':'cells'} near this work area · {preview.episodes.cellSizeMm/1000} m grid.</p>}
      {preview.terrain && <p>{preview.terrain.repeatCells} repeat-supported terrain cells near this area · {preview.terrain.steepOrigins.length} above the {preview.terrain.limitDeg}° limit with the planning margin.</p>}
      {preview.baseline && <div className="table-scroll" role="region" aria-label="Route comparison results" tabIndex={0}><table>
        <caption>Cell counts within the selected clearance</caption>
        <thead><tr><th>Route</th><th>Length</th><th aria-label="Search cells within clearance">Search</th>
          {preview.faults && <th aria-label="Report cells within clearance">Reports</th>}
          {preview.episodes && <th aria-label="Episode cells within clearance">Episodes</th>}{preview.terrain && <>
          <th aria-label="Steep cells within clearance">Steep</th><th>Inside repeat-surveyed cells</th><th>Unknown terrain</th></>}</tr></thead>
        <tbody>{routes.map(([label,route])=>route &&
          <tr key={label}><td>{label}</td><td>{distance(route.lengthMm)}</td><td>{route.nearbyCells}</td>
            {preview.faults && <td>{route.nearbyFaultCells}</td>}{preview.episodes && <td>{route.nearbyEpisodeCells}</td>}{route.terrain && <>
            <td>{route.terrain.nearbySteepCells}</td><td>{distance(route.terrain.measuredMm)}</td>
            <td>{distance(route.terrain.unknownMm)}</td></>}</tr>)}</tbody>
      </table></div>}
      {preview.baseline?.terrain?.direction && <>
        <div className="table-scroll" role="region" aria-label="Directional slope estimates" tabIndex={0}>
          <table><caption>Peak estimated slopes along each route</caption>
            <thead><tr><th>Route</th><th>Climb</th><th>Descent</th><th>Side slope</th>
              <th aria-label="Distance with a downhill bearing">With bearing</th>
              <th aria-label="Distance with unknown downhill direction">Unknown</th></tr></thead>
            <tbody>{routes.map(([label,route])=>{
              const direction=route?.terrain?.direction
              return direction && <tr key={label}><td>{label}</td>
                <td>{angle(direction.maxClimbDeg)}</td><td>{angle(direction.maxDescentDeg)}</td>
                <td>{angle(direction.maxSideSlopeDeg)}</td>
                <td>{distance(direction.measuredMm)}</td><td>{distance(direction.unknownMm)}</td></tr>
            })}</tbody>
          </table>
        </div>
        <p className="small-note">Angles use the portions with agreeing downhill readings. Unknown distance includes cells with steepness alone.</p>
      </>}
    </>}
    <p className="contour-preview-note">Map comparison only. Unknown terrain, approach direction, turns, and return to charge need field verification.</p>
  </section>
}
