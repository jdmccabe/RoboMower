import {useEffect, useMemo, useRef, useState} from 'react'
import type {FormEvent} from 'react'
import type {ContourPreview} from './contourPreview'
import type {ContourReply, ContourRequest} from './contourPreviewWorker'
import type {RouteMotion} from './routeMotion'
import type {ReadyComparison,ReadyResumeComparison,ResumeStats,ResumeTravelBudget} from './patternComparison'
import type {ResumePriority} from './resumePriority'
import type {MapFeature} from './SiteMapView'

export type PatternOverlay = 'contours'|'stripes'|'contours-ranked'|'stripes-ranked'|'contours-budget'|'stripes-budget'

function point({x,y}:RouteMotion['a']) {
  return `${x.toFixed(3)},${y.toFixed(3)}`
}

function draw(segment:RouteMotion) {
  if (segment.kind==='link') return `C${point(segment.control1)} ${point(segment.control2)} ${point(segment.b)}`
  if (segment.kind==='arc') return `A${segment.radiusMm},${segment.radiusMm} 0 0 ${segment.angle>0?1:0} ${point(segment.b)}`
  return `L${point(segment.b)}`
}

export function ContourLayer({preview,overlay,budgetCut}: {preview:ContourPreview; overlay:PatternOverlay; budgetCut?:ResumeStats}) {
  const path = useMemo(() => preview.loops.map(loop => `M${loop.map(p => p.join(',')).join(' ')}Z`).join(' '), [preview])
  const forward=preview.forward
  const comparison=preview.comparison?.status==='ready'?preview.comparison:null
  const stripes=overlay.startsWith('stripes') && comparison!==null
  const pattern=stripes?'stripes':'contours'
  const resume=comparison?.resume?.status==='ready'?comparison.resume:null
  const sample=budgetCut??(overlay.endsWith('-ranked') && resume?.ranking?.status==='ready'?resume.ranking[pattern].best:resume?.[pattern])
  const paths=useMemo(()=>{
    const motion=stripes?comparison.stripeMotion:forward?.runs.map(run=>run.motion)??[]
    const linkKind=stripes?'arc':'link'
    const passes=motion.map(run=>`M${point(run[0].a)}${run.map(draw).join('')}`).join(' ')
    const links=motion.flatMap(run=>run.filter(segment=>segment.kind===linkKind)
      .map(segment=>`M${point(segment.a)}${draw(segment)}`)).join(' ')
    const swath=(comparison?.resume?sample?.swath:comparison?.[pattern].swath)??[]
    return {passes,links,swath:swath.map(ring=>`M${ring.map(p=>`${p.x},${p.y}`).join(' ')}Z`).join(' ')}
  },[forward,comparison,pattern,sample,stripes])
  return <g pointerEvents="none">
    {!stripes && path && <path d={path} className={`contour-preview-layer${paths.passes?' has-forward':''}`}
      aria-label="Concentric contour preview" vectorEffect="non-scaling-stroke"/>}
    {forward && paths.passes && <g transform={`translate(${forward.origin.x} ${forward.origin.y})`}>
      {paths.swath && <path d={paths.swath} className="pattern-cut-swath" fillRule="evenodd"
        data-resume-budget-cut={budgetCut?pattern:undefined}
        aria-label={`Modeled ${resume?'early ':''}${stripes?'stripe':'contour'} cut swath`}/>}
      <path d={paths.passes} className={stripes?'stripe-forward-layer':'contour-forward-layer'}
        aria-label={stripes?'Forward stripe runs':'Forward contour runs'} vectorEffect="non-scaling-stroke"/>
      {paths.links && <path d={paths.links} className="contour-forward-link"
        aria-label={stripes?'Stripe U-turns':'Forward links between passes'} vectorEffect="non-scaling-stroke"/>}
      {sample?.start && <circle className="resume-pattern-start" cx={sample.start.point.x} cy={sample.start.point.y} r={150}
        aria-label={stripes?'Stripe resume start':'Contour resume start'} vectorEffect="non-scaling-stroke"
        data-resume-run={sample.start.run} data-resume-pass={sample.start.pass}>
        <title>Run {sample.start.run}, pass {sample.start.pass}</title>
      </circle>}
    </g>}
  </g>
}

const numberText=(value:number)=>value.toLocaleString(undefined,{maximumFractionDigits:1})
const squareMetres=(mm2:number)=>`${numberText(mm2/1_000_000)} m²`

function PatternTable({comparison,unfittedLoops,limited}: {comparison:ReadyComparison; unfittedLoops:number; limited:boolean}) {
  const {targetMm2,contours,stripes,outsideLevelLoops,stripeStride,unfittedStripeSpans}=comparison
  const cutText=(cutMm2:number)=>targetMm2?`${squareMetres(cutMm2)} (${numberText(100*cutMm2/targetMm2)}%)`:squareMetres(cutMm2)
  const rows=[
    ['Modeled cut',cutText(contours.cutMm2),cutText(stripes.cutMm2)],
    ['Repeated area across passes',squareMetres(contours.repeatMm2),squareMetres(stripes.repeatMm2)],
    ['Planned travel',`${numberText(contours.travelMm/1000)} m`,`${numberText(stripes.travelMm/1000)} m`],
    ['Cutting passes',contours.passes,stripes.passes],
    ['Pass links',contours.links,stripes.links],
    ['Separate runs',contours.runs,stripes.runs],
    ['Minimum unplanned moves between runs',Math.max(0,contours.runs-1),Math.max(0,stripes.runs-1)],
  ]
  return <>
    <p>Same target for both patterns after exclusions · {squareMetres(targetMm2)}.</p>
    <div className="table-scroll pattern-comparison-table"><table aria-label="Modeled contour and stripe comparison">
      <thead><tr><th scope="col">Measure</th><th scope="col">Contours</th><th scope="col">Stripes</th></tr></thead>
      <tbody>{rows.map(([label,contour,stripe])=><tr key={label}><th scope="row">{label}</th><td>{contour}</td><td>{stripe}</td></tr>)}</tbody>
    </table></div>
    <p>Loops outside the selected contour levels {outsideLevelLoops} · Unfitted loops in the selection {unfittedLoops}.
      {limited && ' The closed-loop preview reached its display limit.'}</p>
    <p>Stripe links use U-turns with a stride of {stripeStride} rows · Unfitted stripe spans {unfittedStripeSpans}.</p>
    <p className="contour-preview-note">Swath assumes a centred cutter on cutting passes. Travel includes fitted links. Moves between runs still need routing.</p>
  </>
}

function ResumePatternTable({comparison:c}:{comparison:ReadyResumeComparison}) {
  const area=(mm2:number)=>mm2>0 && mm2<10_000?'<0.01 m²':`${(mm2/1_000_000).toLocaleString(undefined,{maximumFractionDigits:2})} m²`
  const travel=(mm:number)=>mm===0?'No fitted run':`${numberText(mm/1000)} m${mm<c.budgetMm?' (run ends)':''}`
  const older=(mm2:number)=>`${area(mm2)} (${numberText(100*mm2/c.olderTargetMm2)}%)`
  const unknown=(mm2:number|null)=>mm2===null?'Excluded':area(mm2)
  const rows=[
    ['First-run travel',travel(c.contours.travelMm),travel(c.stripes.travelMm)],
    ['Older recorded ground reached',older(c.contours.olderMm2),older(c.stripes.olderMm2)],
    ['Ground with no saved record reached',unknown(c.contours.unknownMm2),unknown(c.stripes.unknownMm2)],
  ]
  if (c.ranking?.status==='ready') {
    const {contours,stripes}=c.ranking
    const checked=(rank:typeof contours)=>`${rank.checked} of ${rank.available}`
    const entry=(rank:typeof contours)=>rank.best.start?`Run ${rank.best.start.run}, pass ${rank.best.start.pass}`:'No fitted run'
    rows.push(
      ['Fitted starts checked',checked(contours),checked(stripes)],
      ['Highest-scoring start',entry(contours),entry(stripes)],
      ['Travel from highest-scoring start',travel(contours.best.travelMm),travel(stripes.best.travelMm)],
      ['Older ground from highest-scoring start',older(contours.best.olderMm2),older(stripes.best.olderMm2)],
      ['Ground with no saved record from that start',unknown(contours.best.unknownMm2),unknown(stripes.best.unknownMm2)],
    )
  }
  return <>
    <p>Each start gets up to {numberText(c.budgetMm/1000)} m of travel within its fitted run, including turns and links.</p>
    <div className="table-scroll pattern-comparison-table resume-pattern-table"><table aria-label="Modeled resume pattern comparison">
      <thead><tr><th scope="col">Measure</th><th scope="col">Contours</th><th scope="col">Stripes</th></tr></thead>
      <tbody>{rows.map(([label,contours,stripes])=><tr key={label}><th scope="row">{label}</th><td>{contours}</td><td>{stripes}</td></tr>)}</tbody>
    </table></div>
    {c.ranking?.status==='ready' && <p className="contour-preview-note">Starts are scored by older ground reached. Ties keep the earlier entry in the check order.</p>}
    {c.ranking?.status==='limited' && <p role="status">The alternative start comparison reached its limit. {c.ranking.reason}</p>}
    <p className="contour-preview-note">Shading shows the modeled early cut from the marked start. Route lines show all fitted runs. Compare travel to the start in the approach preview below.</p>
  </>
}

export function ContourPreviewPanel({area, features, preview, overlay, onPreview, onOverlay, resume, budget}: {
  area: MapFeature; features: MapFeature[]; preview: ContourPreview | null;
  resume?:ResumePriority;
  budget?:ResumeTravelBudget|null;
  overlay:PatternOverlay; onOverlay:(overlay:PatternOverlay)=>void;
  onPreview: (preview: ContourPreview | null) => void;
}) {
  const [inset, setInset] = useState('0.50')
  const [spacing, setSpacing] = useState('0.20')
  const [connect,setConnect]=useState(false)
  const [turnRadius,setTurnRadius]=useState('0.40')
  const [clearance,setClearance]=useState('0.45')
  const [firstLevel,setFirstLevel]=useState('1')
  const [levelCount,setLevelCount]=useState('4')
  const [compare,setCompare]=useState(false)
  const [cutWidth,setCutWidth]=useState('0.24')
  const [bearing,setBearing]=useState('90')
  const [distance,setDistance]=useState('10')
  const [rankStarts,setRankStarts]=useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const forwardEnabled=!!resume||connect
  const comparisonEnabled=!!resume||compare
  const job = useRef<{worker: Worker; timeout: number} | null>(null)
  useEffect(() => () => {
    if (job.current) {
      window.clearTimeout(job.current.timeout)
      job.current.worker.terminate()
      job.current = null
    }
  }, [])

  function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (job.current) return
    setError('')
    onPreview(null)
    setBusy(true)
    try {
      const worker = new Worker(new URL('./contourPreviewWorker.ts', import.meta.url), {type:'module'})
      function finish(reply: ContourReply) {
        if (job.current?.worker !== worker) return
        window.clearTimeout(job.current.timeout)
        worker.terminate()
        job.current = null
        setBusy(false)
        if ('preview' in reply) onPreview(reply.preview)
        else setError(reply.error)
      }
      job.current = {worker, timeout:window.setTimeout(() => finish({error:'The contour preview exceeded its calculation time limit.'}), 5_000)}
      worker.onmessage = ({data}: MessageEvent<ContourReply>) => finish(data)
      worker.onerror = () => finish({error:'Contour calculation could not run.'})
      const turns=forwardEnabled?{turnRadiusMm:Math.round(Number(turnRadius)*1000),clearanceMm:Math.round(Number(clearance)*1000),
        firstLevel:Number(firstLevel),levelCount:Number(levelCount),
        compare:comparisonEnabled?{cutWidthMm:Math.round(Number(cutWidth)*1000),stripeBearingDeg:Number(bearing),
          resume:resume?{plan:resume,budgetMm:Number(distance)*1000,rankStarts}:undefined}:undefined}:undefined
      const request: ContourRequest = [area, features, Math.round(Number(inset) * 1000), Math.round(Number(spacing) * 1000), turns]
      worker.postMessage(request)
    } catch {
      if (job.current) {
        window.clearTimeout(job.current.timeout)
        job.current.worker.terminate()
        job.current = null
      }
      setError('Contour calculation could not start.')
      setBusy(false)
    }
  }

  const forward=preview?.forward
  const comparison=preview?.comparison
  const ranking=comparison?.status==='ready' && comparison.resume?.status==='ready' ? comparison.resume.ranking : undefined
  const routedLoops=forward?forward.runs.reduce((count,run)=>count+run.loops,0):0
  return <>
    <p>Preview for <strong>{area.label || 'Selected work area'}</strong>. Split sections and exclusions can create separate loops.</p>
    <form className="editor-fields contour-preview-fields" onSubmit={generate}>
      <label>First loop inset (m)<input type="number" min="0.05" max="10" step="0.01" required value={inset} disabled={busy}
        onChange={event => {setInset(event.target.value); onPreview(null)}}/></label>
      <label>Loop spacing (m)<input type="number" min="0.05" max="2" step="0.01" required value={spacing} disabled={busy}
        onChange={event => {setSpacing(event.target.value); onPreview(null)}}/></label>
      {!resume && <label className="contour-connect"><input type="checkbox" checked={connect} disabled={busy}
        onChange={event=>{setConnect(event.target.checked);onPreview(null)}}/> Connect passes with forward turns</label>}
      {forwardEnabled && <>
        <label>Minimum turn radius (m)<input type="number" min="0.05" max="3" step="0.01" required value={turnRadius}
          disabled={busy} onChange={event=>{setTurnRadius(event.target.value);onPreview(null)}}/></label>
        <label>Footprint clearance (m)<input type="number" min="0.05" max="3" step="0.01" required value={clearance}
          disabled={busy} onChange={event=>{setClearance(event.target.value);onPreview(null)}}/></label>
        <label>First route level<input type="number" min="1" max="256" step="1" required value={firstLevel}
          disabled={busy} onChange={event=>{setFirstLevel(event.target.value);onPreview(null)}}/></label>
        <label>Levels to route<input type="number" min="1" max="12" step="1" required value={levelCount}
          disabled={busy} onChange={event=>{setLevelCount(event.target.value);onPreview(null)}}/></label>
        {!resume && <label className="contour-connect"><input type="checkbox" checked={compare} disabled={busy}
          onChange={event=>{setCompare(event.target.checked);onPreview(null)}}/> Compare with stripes</label>}
        {comparisonEnabled && <>
          <label>Cutter width (m)<input type="number" min="0.05" max="1" step="0.01" required value={cutWidth}
            disabled={busy} onChange={event=>{setCutWidth(event.target.value);onPreview(null)}}/></label>
          <label>Stripe bearing (° from north)<input type="number" min="0" max="359" step="1" required value={bearing}
            disabled={busy} onChange={event=>{setBearing(event.target.value);onPreview(null)}}/></label>
        </>}
      </>}
      {resume && <>
        <label>Travel limit per start (m)<input type="number" min="1" max="500" step="1" required value={distance}
          disabled={busy} onChange={event=>{setDistance(event.target.value);onPreview(null)}}/></label>
        <label className="contour-connect"><input type="checkbox" checked={rankStarts} disabled={busy}
          onChange={event=>{setRankStarts(event.target.checked);onPreview(null)}}/> Compare alternative starts</label>
      </>}
      <button className="button secondary" disabled={busy}>{busy ? 'Calculating…' : resume?'Preview resume patterns':'Preview contours'}</button>
      {preview && <button className="button secondary" type="button" onClick={() => onPreview(null)}>Clear preview</button>}
    </form>
    {error && <p className="notice error" role="alert">{error}</p>}
    {preview && <p role="status">{preview.loops.length
      ? `${preview.loops.length.toLocaleString()} closed loops · ${(preview.lengthMm / 1000).toLocaleString(undefined, {maximumFractionDigits:1})} m of contour lines.`
      : preview.limited ? 'The first contour level exceeds the display limit.' : 'No closed loop fits the selected inset.'}
      {preview.limited && preview.loops.length > 0 && ' The preview reached its display limit.'}</p>}
    {forward && <p role="status">{`Route levels ${forward.firstLevel}–${forward.lastLevel}. `}
      {forward.limited?'The route exceeded its calculation limit. Try fewer levels.'
        : `Rounded passes ${routedLoops} · Forward runs ${forward.runs.length} · Links ${routedLoops-forward.runs.length} · Unfitted loops ${forward.unroutedLoops}`}</p>}
    {preview?.comparison?.status==='ready' && <>
      {preview.comparison.resume?.status==='ready' ? <ResumePatternTable comparison={preview.comparison.resume}/> :
        preview.comparison.resume?.status==='limited' ? <p role="status">{preview.comparison.resume.reason}</p> :
          <PatternTable comparison={preview.comparison} unfittedLoops={forward?.unroutedLoops??0} limited={preview.limited}/>}
      <label>Pattern map overlay<select value={overlay} onChange={event=>onOverlay(event.target.value as PatternOverlay)}>
        <option value="contours">Contour routes and cut swath</option><option value="stripes">Stripe routes and cut swath</option>
        {ranking?.status==='ready' && <>
          <option value="contours-ranked">Contour cut from highest-scoring start</option>
          <option value="stripes-ranked">Stripe cut from highest-scoring start</option>
        </>}
        {budget?.contours.best && <option value="contours-budget">Contour cut within total travel</option>}
        {budget?.stripes.best && <option value="stripes-budget">Stripe cut within total travel</option>}
      </select></label>
    </>}
    {preview?.comparison?.status==='limited' && <p role="status">{preview.comparison.reason}</p>}
    {forwardEnabled && <p className="contour-preview-note">Level 1 is the outermost inset. Blue shows rounded passes. Orange shows links. Clearance is the radius around the route center. The defaults are planning assumptions.</p>}
    <p className="contour-preview-note">Physical turn radius, cutter coverage and travel between separate runs need field checks.</p>
  </>
}
