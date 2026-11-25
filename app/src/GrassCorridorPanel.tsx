import {useEffect,useId,useMemo,useRef,useState} from 'react'
import type {FormEvent} from 'react'
import {makeCorridorDraft,transportLengthMm} from './grassCorridor'
import type {CorridorCut,CorridorOverlay,GrassCorridor} from './grassCorridor'
import type {ApproachRoute} from './detourPreview'
import type {CorridorEnd,CorridorVisit,CorridorVisitPlan} from './corridorVisit'
import type {CorridorReply,CorridorRequest} from './grassCorridorWorker'
import type {Camera} from './mapGeometry'
import type {MapFeature} from './SiteMapView'

type Point = [number,number]
const ring=(points:Point[])=>`M${points.map(point=>point.join(',')).join(' ')}Z`
const issueText = {
  stay_out:'The proposed corridor overlaps or touches a stay-out zone. Shorten it or reduce the width.',
  unclassified_boundary:'An unclassified boundary overlaps the draft’s extent.',
  installation_point:'The proposed boundary covers a saved station point.',
  waypoint_budget:'The draft alone exceeds the 800-waypoint budget for a work area and its related objects.',
}
const fitText={
  conflict:'Draft conflicts prevent the forward check.',
  width:'The corridor is narrower than the selected footprint.',
  length:'The corridor is too short for clearance at both ends.',
  turn_room:'There is too little room between bends for the selected turn radius.',
  clearance:'The modeled pass lacks clearance at the boundary.',
  limit:'The forward check reached its calculation limit.',
}
const coverageText={
  conflict:'Resolve the draft conflicts to compare cut coverage.',
  cutter_width:'Use a cutter width of 0.05–1 m within the footprint clearance diameter.',
  bearing:'Use a stripe bearing from 0° to less than 360°.',
  limit:'The cutter swath reached its calculation limit.',
}
const approachFailure={
  origin_clearance:'Entry lacks clearance',endpoint_clearance:'Run start lacks clearance',blocked:'No connected route found',
  search_limit:'Calculation limit reached',no_start:'No fitted start',over_budget:'Over travel limit',
}
const approachFit=(route:ApproachRoute|null)=>route?.status==='clear' && route.fit?.status==='fitted'?route.fit:null

export function GrassCorridorLayer({path,draft,camera,overlay}:{path:MapFeature;draft:GrassCorridor|null;camera:Camera;overlay:CorridorOverlay}) {
  const radius=Math.min(camera.width,camera.height)/115
  const [x,y]=path.points[0]
  const coverage=draft?.coverage?.status==='ready'?draft.coverage:null
  const visit=coverage?.visit?.status==='ready'?coverage.visit:null
  const exit=overlay==='visit-exit' && visit?.exit?.status==='ready'?visit.exit:null
  const exitPoint=exit?.transfer.points.at(-1)
  const shownVisit=overlay==='visit'?visit:exit?.plan
  const cut=overlay==='forward'||overlay==='stripes'?coverage?.[overlay]:shownVisit
  const approach=coverage?.approach?.status==='ready'?coverage.approach:null
  const approaches=approach && (overlay==='forward'||overlay==='stripes')?(overlay==='forward'?[approach.forward]:approach.stripes):[]
  return <g pointerEvents="none" aria-label="Grass corridor on the map">
    {draft && <>
      <path d={ring(draft.boundary)} className="grass-corridor-boundary" data-grass-corridor="boundary" vectorEffect="non-scaling-stroke"/>
      {cut && <path d={cut.swath.map(ring).join(' ')} className="grass-corridor-cut" data-grass-corridor="cut-swath"
        fillRule="evenodd" aria-label="Modeled cut area"/>}
      {draft.stayOutOverlap.length>0 && <path d={draft.stayOutOverlap.map(ring).join(' ')} className="grass-corridor-conflict"
        data-grass-corridor="stay-out-conflict" vectorEffect="non-scaling-stroke"/>}
      <polyline points={draft.centerline.map(point=>point.join(',')).join(' ')} data-grass-corridor="section"
        className="grass-corridor-section" vectorEffect="non-scaling-stroke"/>
      {overlay==='forward' && draft.forward?.status==='fitted' && <polyline points={draft.forward.points.map(point=>point.join(',')).join(' ')}
        data-grass-corridor="forward-fit" aria-label="Modeled forward pass" className="grass-corridor-forward"
        vectorEffect="non-scaling-stroke"/>}
      {overlay==='stripes' && coverage?.stripes?.starts.map(([x,y],index)=><circle key={index} cx={x} cy={y} r={radius}
        className="resume-pattern-start" data-grass-corridor="stripe-start" vectorEffect="non-scaling-stroke">
        <title>Start of stripe run {index+1}</title>
      </circle>)}
      {approaches.map((route,index)=>{
        const fit=approachFit(route)
        if (!fit?.lengthMm) return null
        return <polyline key={index} points={fit.points.map(point=>point.join(',')).join(' ')} className="resume-approach-fit"
          data-grass-corridor="approach" aria-label={overlay==='forward'?'Centerline approach':`Approach to stripe run ${index+1}`}
          vectorEffect="non-scaling-stroke"/>
      })}
      {shownVisit?.transfers.map((transfer,index)=>{
        const run=shownVisit.order[index]
        const [x,y]=transfer.points[transfer.points.length-1]
        return <g key={run}>
          {transfer.lengthMm>0 && <polyline points={transfer.points.map(point=>point.join(',')).join(' ')} className="resume-approach-route"
            data-grass-corridor="visit-transfer" aria-label={`Cutter-off travel to stripe run ${run}`} vectorEffect="non-scaling-stroke"/>}
          <circle cx={x} cy={y} r={radius} className="resume-pattern-start" data-grass-corridor="visit-start" vectorEffect="non-scaling-stroke">
            <title>Visit step {index+1}, stripe run {run}</title>
          </circle>
        </g>
      })}
      {exit && exit.transfer.lengthMm>0 && <polyline points={exit.transfer.points.map(point=>point.join(',')).join(' ')}
        className="resume-approach-fit" data-grass-corridor="visit-exit" aria-label="Cutter-off exit to transport path"
        vectorEffect="non-scaling-stroke"/>}
      {exitPoint && <rect x={exitPoint[0]-radius} y={exitPoint[1]-radius} width={2*radius} height={2*radius}
        className="resume-approach-origin" aria-label="Transport path exit" vectorEffect="non-scaling-stroke"/>}
      {approach && <circle cx={approach.origin[0]} cy={approach.origin[1]} r={radius} className="resume-approach-origin"
        aria-label="Corridor approach entry" data-grass-corridor="approach-origin" vectorEffect="non-scaling-stroke"/>}
      <circle cx={draft.boundary[0][0]} cy={draft.boundary[0][1]} r={radius} fill="#277160" stroke="white" vectorEffect="non-scaling-stroke">
        <title>First clockwise draft waypoint</title>
      </circle>
    </>}
    <circle cx={x} cy={y} r={radius} fill="#284c75" stroke="white" vectorEffect="non-scaling-stroke"><title>Start of the exported path</title></circle>
  </g>
}

function CorridorCutRow({name,cut,empty}:{name:string;cut:CorridorCut|null;empty:string}) {
  return <tr><th scope="row">{name}</th>{cut ? <>
    <td>{(cut.cutMm2/1e6).toFixed(2)}</td><td>{(cut.remainingMm2/1e6).toFixed(2)}</td><td>{cut.passes}</td><td>{cut.runs}</td>
  </> : <td colSpan={4}>{empty}</td>}</tr>
}

function CorridorApproachRow({name,route}:{name:string;route:ApproachRoute}) {
  const fit=approachFit(route)
  const status=fit?(fit.lengthMm?'Forward approach fits':'Already aligned'):
    route.status!=='clear'?approachFailure[route.status]:route.fit?.status==='search_limit'?'Calculation limit reached':
    route.fit?.status==='heading_needed'?'Heading unavailable':'No forward approach found'
  const travel=fit?fit.lengthMm>0 && fit.lengthMm<1?'<0.001':(fit.lengthMm/1000).toFixed(3):'—'
  return <tr><th scope="row">{name}</th><td>{status}</td><td>{travel}</td></tr>
}

function CorridorVisitResults({visit}:{visit:CorridorVisit}) {
  if (visit.status!=='ready') return <p role="status">{visit.status==='search_limit'?
    'The visit calculation reached its limit before finding a route.':'No stripe cut was found from this entry.'}</p>
  const exit=visit.exit?.status==='ready'?visit.exit:null
  const end=visit.exit?.end==='start'?'section start':'section end'
  const rows:[string,(plan:CorridorVisitPlan)=>string][]=[
    ['Run order',plan=>plan.order.join(' → ')],
    ['Modeled cut (m²)',plan=>(plan.cutMm2/1e6).toFixed(2)],
    ['Remaining (m²)',plan=>(plan.remainingMm2/1e6).toFixed(2)],
    ['Entry and between-run travel (m)',plan=>(plan.transferMm/1000).toFixed(2)],
    ['Total travel inside draft (m)',plan=>(plan.travelMm/1000).toFixed(2)],
  ]
  return <>
    <div className="table-scroll pattern-comparison-table resume-pattern-table">
      <table aria-label="Stripe coverage in one visit">
        {exit && <thead><tr><th scope="col">Measure</th><th scope="col">End after cutting</th><th scope="col">Exit at {end}</th></tr></thead>}
        <tbody>
          {rows.map(([label,read])=><tr key={label}><th scope="row">{label}</th><td>{read(visit)}</td>
            {exit && <td>{read(exit.plan)}</td>}</tr>)}
          {exit && <tr><th scope="row">Exit travel (m)</th><td>—</td><td>{(exit.transfer.lengthMm/1000).toFixed(3)}</td></tr>}
        </tbody>
      </table>
    </div>
    {exit && <p className="contour-preview-note">The exit reaches an inset point facing toward the {end} along the transport path.</p>}
    {visit.exit?.status==='no_fit' && <p role="status">No forward exit was found to the {end}.</p>}
    {visit.exit?.status==='exit_clearance' && <p role="status">The selected exit lacks clearance inside the draft.</p>}
    {visit.exit?.status==='search_limit' && <p role="status">The exit calculation reached its limit before finding a route.</p>}
    {(visit.reservedEnds || exit?.plan.reservedEnds) && <p className="contour-preview-note">Shortened runs leave room to turn at their ends.</p>}
    {(visit.limited || exit?.plan.limited) && <p role="status">The calculation limit was reached. The table shows the best visits found so far.</p>}
  </>
}

export function GrassCorridorPanel({path,paths,features,mapSha,registeredAt,installationPoints,draft,overlay,onPath,onDraft,onOverlay}:{
  path:MapFeature|null;paths:MapFeature[];features:MapFeature[];mapSha:string;registeredAt:string|null;
  installationPoints:Point[];draft:GrassCorridor|null;onPath:(id:string)=>void;onDraft:(value:GrassCorridor|null)=>void;
  overlay:CorridorOverlay;onOverlay:(overlay:CorridorOverlay)=>void;
}) {
  const id=useId()
  const length=useMemo(()=>path?transportLengthMm(path)/1000:0,[path])
  const [from,setFrom]=useState('0'),[through,setThrough]=useState(''),[width,setWidth]=useState('2.00')
  const [radius,setRadius]=useState('0.40'),[clearance,setClearance]=useState('0.45')
  const [compare,setCompare]=useState(false),[cutter,setCutter]=useState('0.24'),[bearing,setBearing]=useState('')
  const [entry,setEntry]=useState<CorridorEnd|''>('')
  const [estimateVisit,setEstimateVisit]=useState(false)
  const [finishAt,setFinishAt]=useState<CorridorEnd|''>('')
  const [confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const coverage=draft?.coverage
  const approach=coverage?.status==='ready'?coverage.approach:null
  const job=useRef<{worker:Worker;timeout:number}|null>(null)
  useEffect(()=>()=>{
    if (job.current) {
      window.clearTimeout(job.current.timeout)
      job.current.worker.terminate()
      job.current=null
    }
  },[])

  function clear() {onDraft(null);setConfirmed(false);setError('')}

  function generate(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!path || !registeredAt || job.current) return
    clear()
    setBusy(true)
    try {
      const worker=new Worker(new URL('./grassCorridorWorker.ts',import.meta.url),{type:'module'})
      function finish(reply:CorridorReply) {
        if (job.current?.worker!==worker) return
        window.clearTimeout(job.current.timeout)
        worker.terminate()
        job.current=null
        setBusy(false)
        if ('draft' in reply) onDraft(reply.draft)
        else setError(reply.error)
      }
      job.current={worker,timeout:window.setTimeout(()=>finish({error:'The corridor exceeded its calculation time limit.'}),5000)}
      worker.onmessage=({data}:MessageEvent<CorridorReply>)=>finish(data)
      worker.onerror=()=>finish({error:'The corridor calculation could not run.'})
      const request:CorridorRequest=[path,features,Math.round(Number(from)*1000),Math.round(Number(through)*1000),
        Math.round(Number(width)*1000),installationPoints,
        {turnRadiusMm:Math.round(Number(radius)*1000),clearanceMm:Math.round(Number(clearance)*1000),
          coverage:compare?{cutWidthMm:Math.round(Number(cutter)*1000),stripeBearingDeg:bearing===''?undefined:Number(bearing),
            approachFrom:entry||undefined,estimateVisit,finishAt:finishAt||undefined}:undefined}]
      worker.postMessage(request)
    } catch {
      if (job.current) {
        window.clearTimeout(job.current.timeout)
        job.current.worker.terminate()
        job.current=null
      }
      setBusy(false)
      setError('The corridor calculation could not start.')
    }
  }

  function download() {
    if (!draft || !path || !registeredAt) return
    try {
      const documentData=makeCorridorDraft(draft,path,mapSha,registeredAt,confirmed)
      const url=URL.createObjectURL(new Blob([JSON.stringify(documentData,null,2)+'\n'],{type:'application/json'}))
      const link=document.createElement('a')
      link.href=url
      link.download='robomower-grass-corridor-draft.json'
      link.click()
      window.setTimeout(()=>URL.revokeObjectURL(url),1000)
    } catch (cause) {
      setError(cause instanceof Error?cause.message:'The draft could not be downloaded.')
    }
  }

  return <section className="contour-preview-panel grass-corridor-panel" aria-label="Grass corridor draft">
    <h4>Grass corridor draft</h4>
    <p>Choose the grass section of a transport path and review it as a separate mowing work area.</p>
    {!registeredAt ? <p>Read nearby installation positions to register this EPOS map.</p> : !paths.length
      ? <p>This export has no recognized transport paths.</p> : <>
      <label htmlFor={id+'path'}>Transport path for grass corridor</label>
      <select id={id+'path'} value={path?.id??''} onChange={event=>onPath(event.target.value)}>
        <option value="">Select a transport path</option>
        {paths.map((item,index)=><option key={item.id} value={item.id}>{item.label||`Transport path ${index+1}`}</option>)}
      </select>
      {path && <>
        <p>{length.toFixed(3)} m along the exported path. The blue marker shows where distances start.</p>
        <form className="editor-fields contour-preview-fields" onSubmit={generate}>
          <label>From path start (m)<input type="number" min="0" max={length} step="0.001" required value={from} disabled={busy}
            onChange={event=>{setFrom(event.target.value);clear()}}/></label>
          <label>Through distance (m)<input type="number" min="0.5" max={length} step="0.001" required value={through} disabled={busy}
            onChange={event=>{setThrough(event.target.value);clear()}}/></label>
          <label>Corridor width (m)<input type="number" min="0.5" max="10" step="0.001" required value={width} disabled={busy}
            onChange={event=>{setWidth(event.target.value);clear()}}/></label>
          <label>Minimum turn radius (m)<input type="number" min="0.05" max="3" step="0.01" required value={radius} disabled={busy}
            onChange={event=>{setRadius(event.target.value);clear()}}/></label>
          <label>Footprint clearance (m)<input type="number" min="0.05" max="3" step="0.01" required value={clearance} disabled={busy}
            onChange={event=>{setClearance(event.target.value);clear()}}/></label>
          <label className="contour-connect"><input type="checkbox" checked={compare} disabled={busy}
            onChange={event=>{setCompare(event.target.checked);clear()}}/>Compare cut coverage</label>
          {compare && <>
            <label>Cutter width (m)<input type="number" min="0.05" max="1" step="0.001" required value={cutter} disabled={busy}
              onChange={event=>{setCutter(event.target.value);clear()}}/></label>
            <label>Stripe bearing (°)<input type="number" min="0" max="359.9" step="0.1" placeholder="Auto" value={bearing} disabled={busy}
              onChange={event=>{setBearing(event.target.value);clear()}}/></label>
            <label>Check approaches from<select value={entry} disabled={busy} onChange={event=>{setEntry(event.target.value as CorridorEnd|'');clear()}}>
              <option value="">Skip approach check</option><option value="start">Section start</option><option value="end">Section end</option>
            </select></label>
            {entry && <label className="contour-connect"><input type="checkbox" checked={estimateVisit} disabled={busy}
              onChange={event=>{setEstimateVisit(event.target.checked);clear()}}/>Estimate one visit</label>}
            {entry && estimateVisit && <label>Finish visit at<select value={finishAt} disabled={busy}
              onChange={event=>{setFinishAt(event.target.value as CorridorEnd|'');clear()}}>
              <option value="">Last cutting run</option><option value="start">Section start</option><option value="end">Section end</option>
            </select></label>}
          </>}
          <button className="button secondary" type="button" disabled={busy} onClick={()=>{setThrough(String(length));clear()}}>Use path end</button>
          <button className="button secondary" disabled={busy||!through}>{busy?'Calculating…':'Preview grass corridor'}</button>
        </form>
      </>}
    </>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {draft && <>
      <p role="status">{(draft.lengthMm/1000).toFixed(2)} m of path · {(draft.areaMm2/1e6).toFixed(2)} m² proposed area · {(draft.outsideWorkAreasMm2/1e6).toFixed(2)} m² outside existing work areas.</p>
      {draft.forward?.status==='fitted' ? <>
        <p role="status">Forward pass fits · {(draft.forward.lengthMm/1000).toFixed(2)} m · {draft.forward.turns} {draft.forward.turns===1?'turn':'turns'}.</p>
        <p className="contour-preview-note">The model insets each end by {draft.forward.insetMm} mm along the centerline.</p>
      </> : draft.forward && <p role="status">{fitText[draft.forward.status]}</p>}
      {coverage?.status==='ready' ? <>
        <div className="table-scroll pattern-comparison-table resume-pattern-table">
          <table aria-label="Modeled corridor cut coverage"><thead><tr><th>Pattern</th><th>Cut (m²)</th><th>Remaining (m²)</th>
            <th>Passes</th><th>Run starts</th></tr></thead><tbody>
            <CorridorCutRow name="Centerline" cut={coverage.forward} empty="No fitted pass"/>
            <CorridorCutRow name="Stripes" cut={coverage.stripes} empty={coverage.stripeLimited?'Calculation limit':'No fitted passes'}/>
          </tbody></table>
        </div>
        <p className="contour-preview-note">Stripes are spaced one cutter width apart at {coverage.bearingDeg.toFixed(1)}° from north.
          Separate runs need their own starts.</p>
        {!!coverage.stripes?.unfittedSpans && <p>{coverage.stripes.unfittedSpans} stripe spans lacked clearance.</p>}
        {(coverage.forward||coverage.stripes) && <>
          <label htmlFor={id+'overlay'}>Corridor coverage overlay</label>
          <select id={id+'overlay'} value={overlay} onChange={event=>onOverlay(event.target.value as CorridorOverlay)}>
            <option value="forward" disabled={!coverage.forward}>Centerline</option>
            <option value="stripes" disabled={!coverage.stripes}>Stripes</option>
            {coverage.visit?.status==='ready' && <option value="visit">One visit</option>}
            {coverage.visit?.status==='ready' && coverage.visit.exit?.status==='ready' && <option value="visit-exit">One visit with exit</option>}
          </select>
          <p className="contour-preview-note">Dark shading shows modeled cut. The rest of the draft remains uncut in this preview.</p>
          {overlay==='stripes' && coverage.stripes && coverage.stripes.runs>coverage.stripes.starts.length &&
            <p>Showing the first {coverage.stripes.starts.length} of {coverage.stripes.runs} stripe starts.</p>}
        </>}
        {approach?.status==='ready' ? <>
          <div className="table-scroll pattern-comparison-table resume-pattern-table">
            <table aria-label="Corridor approach results"><thead><tr><th>Run start</th><th>Approach</th><th>Travel (m)</th></tr></thead>
              <tbody>
                {approach.forward && <CorridorApproachRow name="Centerline" route={approach.forward}/>}
                {approach.stripes.map((route,index)=><CorridorApproachRow key={index} name={`Stripe run ${index+1}`} route={route}/>)}
              </tbody>
            </table>
          </div>
          {!!coverage.stripes && coverage.stripes.runs>approach.stripes.length &&
            <p>Checked the first {approach.stripes.length} of {coverage.stripes.runs} stripe starts.</p>}
          <p className="contour-preview-note">The model starts inside the draft facing along the transport path. Purple marks the fitted approaches for the selected overlay.</p>
          <p className="contour-preview-note">Travel outside the draft needs a separate check.</p>
        </> : approach && <p role="status">The selected entry lacks clearance inside the draft.</p>}
        {coverage.visit && <CorridorVisitResults visit={coverage.visit}/>}
        {(overlay==='visit'||overlay==='visit-exit') && <p className="contour-preview-note">Dashed lines show cutter-off travel before and between runs.
          {overlay==='visit-exit' && ' The solid purple line leads to the exit marker.'}</p>}
      </> : coverage && <p role="status">{coverageText[coverage.status]}</p>}
      {draft.issues.length>0 && <ul className="grass-corridor-issues">{draft.issues.map(issue=><li key={issue}>{issueText[issue]}</li>)}</ul>}
      <details className="fault-report-table"><summary>Review clockwise waypoints ({draft.boundary.length})</summary>
        <div className="table-scroll"><table><thead><tr><th>Waypoint</th><th>East (mm)</th><th>North (mm)</th></tr></thead>
          <tbody>{draft.boundary.slice(0,100).map(([x,y],index)=><tr key={index}><td>{index+1}</td><td>{x}</td><td>{y}</td></tr>)}</tbody>
        </table></div>
        {draft.boundary.length>100 && <p>The downloaded draft contains the complete boundary.</p>}
      </details>
      {draft.shortEdges>0 && <p>{draft.shortEdges} edges are shorter than the manual’s recommended 30 cm waypoint spacing. Review those bends in appDrive.</p>}
      {draft.issues.length===0 && <label className="grass-confirm"><input type="checkbox" checked={confirmed}
        onChange={event=>setConfirmed(event.target.checked)}/>I checked that the whole proposed area is grass.</label>}
      <button className="button secondary" type="button" disabled={!confirmed||draft.issues.length>0} onClick={download}>Download work-area draft</button>
    </>}
    <p className="contour-preview-note">The draft is a reference for creating an EPOS work area in appDrive. Check actual grass, turns, and charging access during installation.</p>
  </section>
}
