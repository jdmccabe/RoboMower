import {useEffect,useRef,useState} from 'react'
import type {Point64} from 'clipper2-ts'
import type {ApproachRoute} from './detourPreview'
import type {ApproachReply,ApproachRequest,BudgetReply,BudgetRequest} from './detourPreviewWorker'
import type {PatternOverlay} from './ContourPreviewPanel'
import type {ReadyResumeComparison,ResumePatternRuns,ResumeTravelBudget} from './patternComparison'
import type {ResumePriority} from './resumePriority'
import type {Camera} from './mapGeometry'
import type {MapFeature} from './SiteMapView'

type Point = [number,number]
export type ResumeApproaches = Partial<Record<PatternOverlay,ApproachRoute>>

const distance = (mm:number)=>`${(mm/1000).toLocaleString(undefined,{maximumFractionDigits:1})} m`
const unavailable = {
  origin_clearance:'Origin lacks clearance',endpoint_clearance:'Fitted start lacks clearance',
  blocked:'No connected route found',search_limit:'Search limit reached',no_start:'No fitted start',over_budget:'Over limit',
}
const fitUnavailable={heading_needed:'Heading needed',no_fit:'No turn fit found',search_limit:'Turn fit limit reached'}

export function ResumeApproachLayer({origin,route,overlay,camera}:{
  origin:Point; route:ApproachRoute|undefined; overlay:PatternOverlay; camera:Camera;
}) {
  const fit=route?.status==='clear' && route.fit?.status==='fitted'?route.fit:null
  return <g pointerEvents="none" aria-label="Resume approach on the map">
    {route?.status==='clear' && route.points.length>1 && <polyline className="resume-approach-route"
      data-resume-approach={overlay} aria-label="Modeled approach route"
      points={route.points.map(point=>point.join(',')).join(' ')} vectorEffect="non-scaling-stroke"/>}
    {fit && <polyline className="resume-approach-fit" data-resume-fit={overlay} aria-label="Fitted forward approach"
      points={fit.points.map(point=>point.join(',')).join(' ')} vectorEffect="non-scaling-stroke"/>}
    <circle className="resume-approach-origin" aria-label="Approach origin" cx={origin[0]} cy={origin[1]}
      r={Math.min(camera.width,camera.height)/120} vectorEffect="non-scaling-stroke"/>
  </g>
}

function TravelBudgetTable({budget}:{budget:ResumeTravelBudget}) {
  const {contours,stripes}=budget
  const start=(pattern:typeof contours)=>{
    const entry=pattern.best?.cut.start
    return entry?`Run ${entry.run}, pass ${entry.pass}`:'None within limit'
  }
  const area=(mm2:number)=>mm2>0 && mm2<10_000?'<0.01 m²':`${(mm2/1_000_000).toLocaleString(undefined,{maximumFractionDigits:2})} m²`
  const older=(pattern:typeof contours)=>{
    if (!pattern.best) return '—'
    const mm2=pattern.best.cut.olderMm2
    const share=budget.olderTargetMm2?` (${(100*mm2/budget.olderTargetMm2).toLocaleString(undefined,{maximumFractionDigits:1})}%)`:''
    return area(mm2)+share
  }
  const unknown=(pattern:typeof contours)=>!pattern.best?'—':pattern.best.cut.unknownMm2===null?'Excluded':area(pattern.best.cut.unknownMm2)
  const distances=(read:(best:NonNullable<typeof contours.best>)=>number)=>
    [contours,stripes].map(pattern=>pattern.best?distance(read(pattern.best)):'—')
  const rows=[
    ['Top checked start',start(contours),start(stripes)],
    ['Fitted approach',...distances(best=>best.approachMm)],
    ['Run travel',...distances(best=>best.cut.travelMm)],
    ['Total travel',...distances(best=>best.approachMm+best.cut.travelMm)],
    ['Older ground reached',older(contours),older(stripes)],
    ['Ground with no saved record reached',unknown(contours),unknown(stripes)],
    ['Checked starts',contours.checked,stripes.checked],
    ['No forward fit',contours.noFit,stripes.noFit],
    ['Over limit',contours.overBudget,stripes.overBudget],
    ['Calculation limit',contours.limited,stripes.limited],
  ]
  return <>
    <p>Up to {distance(budget.limitMm)} of total modeled travel per start. Starts are ranked by older ground reached after the approach.</p>
    <div className="table-scroll pattern-comparison-table resume-pattern-table"><table aria-label="Total travel budget comparison">
      <thead><tr><th scope="col">Measure</th><th scope="col">Contours</th><th scope="col">Stripes</th></tr></thead>
      <tbody>{rows.map(([label,contour,stripe])=><tr key={label}><th scope="row">{label}</th><td>{contour}</td><td>{stripe}</td></tr>)}</tbody>
    </table></div>
  </>
}

export function ResumeApproachPanel({area,features,offset,comparison,plan,runs,origin,picking,approaches,budget,onPick,onClear,onResult,onBudget}:{
  area:MapFeature; features:MapFeature[]; offset:Point64; comparison:ReadyResumeComparison;
  plan:ResumePriority; runs:ResumePatternRuns; origin:Point|null; picking:boolean; approaches:ResumeApproaches|null; budget:ResumeTravelBudget|null;
  onPick:(active:boolean)=>void; onClear:()=>void; onResult:(routes:ResumeApproaches|null)=>void;
  onBudget:(budget:ResumeTravelBudget|null)=>void;
}) {
  const [busy,setBusy]=useState<'approach'|'budget'|null>(null),[error,setError]=useState('')
  const [limit,setLimit]=useState(String(comparison.budgetMm/1000))
  const metres=Number(limit)
  const validLimit=Number.isInteger(metres) && metres>=1 && metres<=500
  const job=useRef<{worker:Worker;timeout:number}|null>(null)
  useEffect(()=>()=>{
    if (job.current) {
      window.clearTimeout(job.current.timeout)
      job.current.worker.terminate()
      job.current=null
    }
  },[])

  const targets:{key:PatternOverlay;label:string;run:ReadyResumeComparison['contours']}[]=[
    {key:'contours',label:'Contour first start',run:comparison.contours},
    {key:'stripes',label:'Stripe first start',run:comparison.stripes},
  ]
  if (comparison.ranking?.status==='ready') targets.push(
    {key:'contours-ranked',label:'Contour highest-scoring start',run:comparison.ranking.contours.best},
    {key:'stripes-ranked',label:'Stripe highest-scoring start',run:comparison.ranking.stripes.best},
  )

  function build(mode:'approach'|'budget') {
    if (!origin || picking || job.current || mode==='budget' && !validLimit) return
    setError('')
    setBusy(mode)
    if (mode==='approach') onResult(null)
    else onBudget(null)
    try {
      const worker=new Worker(new URL('./detourPreviewWorker.ts',import.meta.url),{type:'module'})
      function finish(reply:ApproachReply|BudgetReply) {
        if (job.current?.worker!==worker) return
        window.clearTimeout(job.current.timeout)
        worker.terminate()
        job.current=null
        setBusy(null)
        if ('error' in reply) setError(reply.error)
        else if ('budget' in reply) onBudget(reply.budget)
        else onResult(Object.fromEntries(targets.map(({key},index)=>[key,reply.approaches[index]])))
      }
      job.current={worker,timeout:window.setTimeout(()=>finish({error:'The travel preview reached its calculation time limit.'}),5000)}
      worker.onmessage=({data}:MessageEvent<ApproachReply|BudgetReply>)=>finish(data)
      worker.onerror=()=>finish({error:'The travel calculation could not run.'})
      const {clearanceMm,turnRadiusMm,cutWidthMm,ranking}=comparison
      if (mode==='approach') {
        const finishes=targets.map(({run}):Point|null=>run.start ?
          [run.start.point.x+offset.x,run.start.point.y+offset.y] : null)
        worker.postMessage({approach:[area,features,origin,finishes,clearanceMm,
          {turnRadiusMm,headings:targets.map(({run})=>run.start?.heading??null)}]} satisfies ApproachRequest)
      } else {
        const starts=ranking?.status==='ready'?{contours:ranking.contours.starts,stripes:ranking.stripes.starts}:
          {contours:comparison.contours.start?[comparison.contours.start]:[],stripes:comparison.stripes.start?[comparison.stripes.start]:[]}
        worker.postMessage({budget:[area,features,origin,plan,runs,{starts,limitMm:metres*1000,
          clearanceMm,turnRadiusMm,cutWidthMm}]} satisfies BudgetRequest)
      }
    } catch {
      if (job.current) {
        window.clearTimeout(job.current.timeout)
        job.current.worker.terminate()
        job.current=null
      }
      setError('The travel calculation could not start.')
      setBusy(null)
    }
  }

  return <section className="contour-preview-panel" aria-label="Travel to resume starts">
    <h4>Travel to resume starts</h4>
    <p>Choose a common approach point inside this work area. The preview uses {comparison.clearanceMm.toLocaleString()} mm of map clearance and a {comparison.turnRadiusMm.toLocaleString()} mm minimum turn radius.</p>
    <div className="toolbar-actions">
      <button type="button" className="button secondary" disabled={!!busy||picking} onClick={()=>{setError('');onPick(true)}}>Pick approach point on map</button>
      {picking && <button type="button" className="button secondary" onClick={()=>onPick(false)}>Cancel point selection</button>}
      <button type="button" className="button secondary" disabled={!origin||picking||!!busy} onClick={()=>build('approach')}>
        {busy==='approach'?'Calculating…':'Preview approach distances'}
      </button>
      {origin && <button type="button" className="button secondary" disabled={!!busy} onClick={()=>{setError('');onClear()}}>Clear approach point</button>}
    </div>
    {picking ? <p role="status">Select an approach point on the map.</p> : origin && <p>Approach point set.</p>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {approaches && <div className="table-scroll pattern-comparison-table resume-pattern-table"><table aria-label="Modeled approach distances">
      <thead><tr><th scope="col">Fitted start</th><th scope="col">Map distance</th><th scope="col">Map + run</th><th scope="col">Forward fit</th></tr></thead>
      <tbody>{targets.map(({key,label,run})=>{
        const route=approaches[key]
        const fit=route?.status==='clear'?route.fit:undefined
        return <tr key={key}><th scope="row">{label}</th>
          <td>{route?.status==='clear'?distance(route.lengthMm):route?unavailable[route.status]:'Unavailable'}</td>
          <td>{route?.status==='clear'?distance(route.lengthMm+run.travelMm):'—'}</td>
          <td>{fit?.status==='fitted'?distance(fit.lengthMm):fit?fitUnavailable[fit.status]:'—'}</td></tr>
      })}</tbody>
    </table></div>}
    {origin && !picking && <div className="editor-fields contour-preview-fields">
      <label>Total travel limit (m)<input type="number" min="1" max="500" step="1" value={limit} disabled={!!busy}
        onChange={event=>{setLimit(event.target.value);onBudget(null);setError('')}}/></label>
      <button type="button" className="button secondary" disabled={!!busy||!validLimit} onClick={()=>build('budget')}>
        {busy==='budget'?'Calculating…':'Compare within total travel'}
      </button>
    </div>}
    {budget && <TravelBudgetTable budget={budget}/>}
    <p className="contour-preview-note">The dashed line shows the map approach. A solid line shows a forward fit into the selected pass. The fit assumes the mower can begin facing its first approach leg.</p>
  </section>
}
