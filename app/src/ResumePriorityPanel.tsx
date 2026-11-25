import {useEffect,useId,useMemo,useRef,useState} from 'react'
import type {FormEvent} from 'react'
import {useDisplay} from './preferenceContext'
import type {Bounds} from './mapGeometry'
import type {CoverageView} from './CuttingCoverage'
import type {MapFeature} from './SiteMapView'
import type {ResumePriority} from './resumePriority'
import type {ResumeReply,ResumeRequest} from './resumePriorityWorker'

const colors = {older:'#9a581a',unknown:'#365e90'}

export function ResumePriorityLayer({plan}:{plan:ResumePriority}) {
  const paths = useMemo(()=>{
    const groups = {older:[] as string[],unknown:[] as string[]}
    for (const target of plan.targets) {
      groups[target.kind].push(...target.paths.map(path=>`M${path.map(point=>point.join(',')).join(' ')}Z`))
    }
    return groups
  },[plan])
  return <g aria-label="Resume priority regions" pointerEvents="none">
    {(['older','unknown'] as const).map(kind=>paths[kind].length>0 && <path key={kind}
      d={paths[kind].join(' ')} data-resume-priority={kind} fill={colors[kind]} fillOpacity=".24"
      fillRule="nonzero" stroke={colors[kind]} strokeDasharray={kind==='unknown' ? '4 3' : undefined}
      vectorEffect="non-scaling-stroke"/>)}
  </g>
}

function areaText(mm2:number) {
  return mm2>0 && mm2<10_000 ? '<0.01 m²' : `${(mm2/1_000_000).toLocaleString(undefined,{maximumFractionDigits:2})} m²`
}

export function ResumePriorityPanel({area,areas,features,history,sourceBusy,plan,onArea,onPlan,onFocus}:{
  area:MapFeature|null; areas:MapFeature[]; features:MapFeature[]; history:CoverageView|null; sourceBusy:boolean;
  plan:ResumePriority|null; onArea:(id:string)=>void; onPlan:(plan:ResumePriority|null)=>void; onFocus:(bounds:Bounds)=>void;
}) {
  const display = useDisplay()
  const id = useId()
  const [hours,setHours] = useState('24')
  const [unknown,setUnknown] = useState(true)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const job = useRef<{current:{worker:Worker;timeout:number}|null}>({current:null})
  useEffect(()=>{
    const state = job.current
    return ()=>{
      if (state.current) {
        window.clearTimeout(state.current.timeout)
        state.current.worker.terminate()
        state.current = null
      }
    }
  },[])

  function build(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const state = job.current
    if (!area || history?.status!=='ready' || sourceBusy || state.current) return
    setError('')
    onPlan(null)
    setBusy(true)
    try {
      const worker = new Worker(new URL('./resumePriorityWorker.ts',import.meta.url),{type:'module'})
      const finish = (reply:ResumeReply)=>{
        if (state.current?.worker!==worker) return
        window.clearTimeout(state.current.timeout)
        worker.terminate()
        state.current = null
        setBusy(false)
        if ('plan' in reply) onPlan(reply.plan)
        else setError(reply.error)
      }
      state.current = {worker,timeout:window.setTimeout(()=>finish({error:'The resume preview exceeded its calculation time limit.'}),5_000)}
      worker.onmessage = ({data}:MessageEvent<ResumeReply>)=>finish(data)
      worker.onerror = ()=>finish({error:'Resume priority calculation could not run.'})
      const request:ResumeRequest = [area,features,history,Date.now(),Number(hours),unknown]
      worker.postMessage(request)
    } catch {
      if (state.current) {
        window.clearTimeout(state.current.timeout)
        state.current.worker.terminate()
        state.current = null
      }
      setError('Resume priority calculation could not start.')
      setBusy(false)
    }
  }

  return <section className="contour-preview-panel resume-priority-panel" aria-label="Resume priority preview">
    <h4>Resume priority preview</h4>
    <p>Review older recorded cuts and ground with no saved cut record in the current work area.</p>
    <label htmlFor={id+'area'}>Work area for resume preview</label>
    <select id={id+'area'} value={area?.id??''} onChange={event=>onArea(event.target.value)}>
      <option value="">Select a work area</option>
      {areas.map(feature=><option key={feature.id} value={feature.id}>{feature.label||feature.id}</option>)}
    </select>
    {history?.status==='needs_registration' && <p>Read nearby installation positions to register this map.</p>}
    {history?.status==='needs_calibration' && <p>Save a measured cut reference to use the cutting history.</p>}
    {area && history?.status==='ready' && <form className="editor-fields contour-preview-fields" onSubmit={build}>
      <label htmlFor={id+'hours'}>Protect recent cuts (hours)
        <input id={id+'hours'} type="number" min="1" max="720" step="1" required value={hours} disabled={busy}
          onChange={event=>{setHours(event.target.value);onPlan(null)}}/>
      </label>
      <label className="resume-unknown-option"><input type="checkbox" checked={unknown} disabled={busy}
        onChange={event=>{setUnknown(event.target.checked);onPlan(null)}}/>Include ground with no saved record</label>
      <button className="button secondary" disabled={busy||sourceBusy}>{busy ? 'Calculating…' : 'Preview resume priorities'}</button>
      {plan && <button className="button secondary" type="button" onClick={()=>onPlan(null)}>Clear resume preview</button>}
    </form>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {plan && <>
      <p role="status">{areaText(plan.olderMm2)} older cuts · {areaText(plan.recentMm2)} recent cuts · {areaText(plan.unknownMm2)} with no saved record.</p>
      <p>{plan.targets.length} targets in {plan.blockMm/1000} m planning blocks. Older saved dates come first.
        Ground with no saved record is shown in blue when included.</p>
      {plan.targets.length>0 && <ol className="resume-target-list">
        {plan.targets.slice(0,12).map((target,index)=><li key={index}>
          <span>{target.oldestMs===null ? 'No saved cut' : `Oldest cut ${display.date(new Date(target.oldestMs).toISOString())}`} · {areaText(target.areaMm2)}</span>
          <button className="button secondary" onClick={()=>onFocus(target.bounds)}>Show target {index+1}</button>
        </li>)}
      </ol>}
      {plan.targets.length>12 && <p>The list shows the first 12 targets. The map shows the full preview.</p>}
    </>}
  </section>
}
