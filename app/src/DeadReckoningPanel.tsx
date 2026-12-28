import {useEffect,useRef,useState} from 'react'
import type {FormEvent} from 'react'
import {SYNTHETIC_REPLAY_MODEL} from './deadReckoningReplay'
import type {DeadReckoningReplay,ReplayInput} from './deadReckoningReplay'
import type {ReplayReply} from './deadReckoningWorker'
import type {Camera} from './mapGeometry'
import type {MapFeature} from './SiteMapView'
import {useDisplay} from './preferenceContext'
import {checkWheelDirection,compareWheelSigns} from './wheelDirectionCheck'
import type {SavedMotionWindow} from './wheelDirectionCheck'

type Point = [number,number]
type MotionSource = 'simulated'|'saved'
export type MotionReplayView = {
  mower_id:string;map_sha256:string;registration_read_at:string|null;calibration_revision:string|null;
  status:'needs_registration'|'needs_heading_calibration'|'ready';windows:SavedMotionWindow[];
}
export type ReplayRun = {source:MotionSource;result:DeadReckoningReplay}

const reason = {
  trace_complete:'The simulated trace ended within its limits.',
  work_area_clearance:'The next stopping envelope would reach the work boundary or a stay-out zone.',
  clearance_unknown:'The next stopping envelope would leave the assumed clear space.',
  telemetry_gap:'The trace has a gap or non-advancing timestamp.',
  motion_unavailable:'A required motion reading is missing or outside the replay limits.',
  inconsistent_motion:'Wheel speeds and the independent speed reading disagree.',
  heading_conflict:'The wheel and inertial turn rates disagree.',
  time_limit:'The replay reached its time limit.', distance_limit:'The replay reached its distance limit.',
  uncertainty_limit:'Position or heading uncertainty reached the replay limit.',
  fix_consistent:'The restored fix agrees with the last estimate.', fix_inconsistent:'The restored fix disagrees with the last estimate.',
}
const directionNames = {
  travel:{[-1]:'Reverse',0:'Unclear',1:'Forward'},
  turn:{[-1]:'Left',0:'Unclear',1:'Right'},
}
const checkNames = {agrees:'Agrees',conflicts:'Conflicts',unclear:'Unclear'}
const counts = ({agrees,conflicts,unclear}:{agrees:number;conflicts:number;unclear:number})=>`${agrees} / ${conflicts} / ${unclear}`

function WheelDirectionReview({windows,selected}:{windows:SavedMotionWindow[];selected?:SavedMotionWindow}) {
  const check=selected ? checkWheelDirection(selected) : null
  const summary=compareWheelSigns(windows)
  return <details className="wheel-direction-review">
    <summary>Check wheel signs and turns</summary>
    {check && <div className="table-scroll" role="region" aria-label="Selected window direction check" tabIndex={0}>
      <table><caption>Selected window with wheel signs as reported</caption>
        <thead><tr><th>Motion</th><th>Saved poses</th><th>Wheels</th><th>Check</th></tr></thead>
        <tbody>{(['travel','turn'] as const).map(axis=><tr key={axis}>
          <th scope="row">{axis==='travel'?'Travel':'Turn'}</th>
          <td>{directionNames[axis][check.observed[axis]]}</td>
          <td>{directionNames[axis][check.predicted[axis]]}</td>
          <td>{checkNames[check.agreement[axis]]}</td>
        </tr>)}</tbody>
      </table>
    </div>}
    <p>{summary.comparedWindows} {summary.comparedWindows===1?'window':'windows'} compared.
      {summary.excludedWindows>0 && ` ${summary.excludedWindows} excluded for overlapping or invalid receipt times.`}</p>
    <div className="table-scroll" role="region" aria-label="Wheel-sign choices across saved windows" tabIndex={0}>
      <table><caption>Agreement with saved poses</caption>
        <thead><tr><th>Wheel signs</th><th>Travel</th><th>Turn</th></tr></thead>
        <tbody>{summary.conventions.map(row=><tr key={row.id}>
          <th scope="row">{row.label}</th><td>{counts(row.travel)}</td><td>{counts(row.turn)}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <p className="small-note">Each count lists agreements, conflicts, then unclear windows. The comparison uses reported pose accuracy and the replay model’s speed margin.</p>
  </details>
}

export function DeadReckoningLayer({run,camera}:{run:ReplayRun;camera:Camera}) {
  const {result:replay,source}=run
  const [ax,ay]=replay.points[0].point,[x,y]=replay.last.point
  const markerRadius=Math.min(camera.width,camera.height)/135
  return <g aria-label={source==='saved'?'Saved motion replay on the map':'Simulated dead reckoning on the map'} pointerEvents="none">
    {replay.clearRadiusMm>0 && <circle className="replay-clear-radius" cx={ax} cy={ay} r={replay.clearRadiusMm} vectorEffect="non-scaling-stroke">
      <title>Assumed clear radius</title>
    </circle>}
    {replay.points.length>1 && <polyline className="replay-estimate" data-replay-path points={replay.points.map(p=>p.point.join(',')).join(' ')}
      vectorEffect="non-scaling-stroke"/>}
    <circle className="replay-stopping-envelope" data-replay-envelope cx={x} cy={y} r={replay.last.stopRadiusMm} vectorEffect="non-scaling-stroke">
      <title>Stopping envelope</title>
    </circle>
    <circle className="replay-position-error" cx={x} cy={y} r={replay.last.positionErrorMm} vectorEffect="non-scaling-stroke">
      <title>Position uncertainty</title>
    </circle>
    <circle cx={x} cy={y} r={markerRadius} fill="#266c82" stroke="white" vectorEffect="non-scaling-stroke"/>
    {replay.fix && <circle data-replay-fix cx={replay.fix.point[0]} cy={replay.fix.point[1]} r={markerRadius*.7}
      fill="none" stroke="#7d4087" strokeWidth="2" vectorEffect="non-scaling-stroke">
      <title>Saved ending pose</title>
    </circle>}
  </g>
}

export function DeadReckoningPanel({area,features,anchor,registered,run,onReplay,motion,motionMessage,onReadMotion}:{
  area:MapFeature|null;features:MapFeature[];anchor:Point|null;registered:boolean;run:ReplayRun|null;
  onReplay:(run:ReplayRun|null)=>void;motion:MotionReplayView|null;motionMessage:string;onReadMotion?:()=>void;
}) {
  const display=useDisplay()
  const [source,setSource]=useState<MotionSource>('simulated'),[windowId,setWindowId]=useState('')
  const [heading,setHeading]=useState('90'),[left,setLeft]=useState('0.40'),[right,setRight]=useState('0.40')
  const [duration,setDuration]=useState('6'),[radius,setRadius]=useState('5')
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const job=useRef<{worker:Worker;timeout:number}|null>(null)
  useEffect(()=>()=>{
    if (job.current) {
      window.clearTimeout(job.current.timeout)
      job.current.worker.terminate()
      job.current=null
    }
  },[])

  const selected=motion?.windows.find(window=>window.id===windowId)
  const replay=run?.result
  const status=replay && (run?.source==='saved' && replay.reason==='fix_consistent'
    ? 'The saved ending pose agrees within the assumed bounds.'
    : run?.source==='saved' && replay.reason==='fix_inconsistent'
      ? 'The saved ending pose is outside the assumed bounds.' : reason[replay.reason])

  function clear() {onReplay(null);setError('')}
  function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!registered || !area || job.current) return
    let motionInput:Pick<ReplayInput,'anchor'|'steps'>
    if (source==='saved') {
      if (!selected) return
      motionInput={anchor:selected.anchor,steps:[selected.step]}
    } else {
      if (!anchor) return
      const durationMs=Math.round(Number(duration)*1000),leftMmS=Number(left)*1000,rightMmS=Number(right)*1000
      const steps=Array.from({length:Math.ceil(durationMs/100)},(_,index)=>({endMs:Math.min(durationMs,(index+1)*100),
        leftMmS,rightMmS,driverMmS:(leftMmS+rightMmS)/2}))
      motionInput={steps,anchor:{point:anchor,headingDeg:Number(heading),positionErrorMm:30,headingErrorDeg:2}}
    }
    clear()
    setBusy(true)
    try {
      const worker=new Worker(new URL('./deadReckoningWorker.ts',import.meta.url),{type:'module'})
      function finish(reply:ReplayReply) {
        if (job.current?.worker!==worker) return
        window.clearTimeout(job.current.timeout)
        worker.terminate()
        job.current=null
        setBusy(false)
        if ('result' in reply) onReplay({source,result:reply.result})
        else setError(reply.error)
      }
      job.current={worker,timeout:window.setTimeout(()=>finish({error:'The motion replay exceeded its calculation time limit.'}),5000)}
      worker.onmessage=({data}:MessageEvent<ReplayReply>)=>finish(data)
      worker.onerror=()=>finish({error:'The motion replay could not run.'})
      const request:ReplayInput={area,features,...motionInput,
        clearRadiusMm:Number(radius)*1000,model:SYNTHETIC_REPLAY_MODEL}
      worker.postMessage(request)
    } catch {
      if (job.current) {
        window.clearTimeout(job.current.timeout)
        job.current.worker.terminate()
        job.current=null
      }
      setBusy(false)
      setError('The motion replay could not start.')
    }
  }

  return <section className="contour-preview-panel" aria-label="Dead reckoning replay">
    <h4>Dead reckoning replay</h4>
    <p>Compare a short wheel-motion estimate with the mapped work boundary and stay-out zones. Use simulated speeds or a saved motion window.</p>
    {!registered ? <p>Register this EPOS map before running a replay.</p> : !area
      ? <p>Choose a work area in Detour preview.</p> : <>
      <div className="editor-fields contour-preview-fields"><label>Motion source
        <select value={source} disabled={busy} onChange={event=>{setSource(event.target.value as MotionSource);clear()}}>
          <option value="simulated">Simulated speeds</option><option value="saved">Saved capture window</option>
        </select>
      </label></div>
      {source==='simulated' && !anchor ? <p>Choose a route start in Detour preview.</p>
        : source==='saved' && !motion?.windows.length ? <p>{motionMessage}</p> :
      <form className="editor-fields contour-preview-fields" onSubmit={submit}>
        {source==='saved' ? <label className="replay-window-field">Saved motion window<select value={selected?.id??''} disabled={busy} required
          onChange={event=>{setWindowId(event.target.value);clear()}}>
          <option value="">Choose a saved window</option>
          {motion?.windows.map(window=><option key={window.id} value={window.id}>
            {display.date(window.started_at)} · sample {window.sample_index+1} · {window.step.endMs} ms
          </option>)}
        </select></label> : <>
        <label>Heading (° clockwise from north)<input type="number" min="0" max="360" step="0.1" required value={heading} disabled={busy}
          onChange={event=>{setHeading(event.target.value);clear()}}/></label>
        <label>Left wheel (m/s)<input type="number" min="-1.5" max="1.5" step="0.01" required value={left} disabled={busy}
          onChange={event=>{setLeft(event.target.value);clear()}}/></label>
        <label>Right wheel (m/s)<input type="number" min="-1.5" max="1.5" step="0.01" required value={right} disabled={busy}
          onChange={event=>{setRight(event.target.value);clear()}}/></label>
        <label>Trace duration (s)<input type="number" min="0.1" max="10" step="0.1" required value={duration} disabled={busy}
          onChange={event=>{setDuration(event.target.value);clear()}}/></label>
        </>}
        <label>Assumed clear radius (m)<input type="number" min="0" max="100" step="0.1" required value={radius} disabled={busy}
          onChange={event=>{setRadius(event.target.value);clear()}}/></label>
        <button className="button secondary" disabled={busy||source==='saved'&&!selected}>
          {busy?'Replaying…':source==='saved'?'Run saved motion replay':'Run simulated replay'}
        </button>
        {replay && <button className="button secondary" type="button" onClick={clear}>Clear replay</button>}
      </form>}
      {source==='saved' && <>
        {selected && <p>{selected.step.endMs} ms between pose receipts · speed reads span {selected.speed_read_span_ms} ms.</p>}
        {onReadMotion && <button className="button secondary" type="button" disabled={busy} onClick={onReadMotion}>Refresh saved motion</button>}
        {!!motion?.windows.length && <WheelDirectionReview windows={motion.windows} selected={selected}/>}
        <p>Each replay uses one saved window. The model treats the recorded speeds as constant during that window and positive speeds as forward.</p>
      </>}
      <p>The model assumes clear ground inside the selected radius, a 0.40 m wheel track, and a 0.45 m footprint radius.</p>
    </>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {replay && <>
      <p role="status">{status}</p>
      <p>{(replay.last.elapsedMs/1000).toFixed(2)} s accepted · {(replay.last.travelMm/1000).toFixed(2)} m estimated travel.</p>
      <p>{Math.round(replay.last.positionErrorMm)} mm position uncertainty · {replay.last.headingErrorDeg.toFixed(1)}° heading uncertainty · {(replay.last.stopRadiusMm/1000).toFixed(2)} m stopping radius.</p>
    </>}
    <p className="contour-preview-note">Field timing, traction, heading calibration, and braking remain separate measurements.</p>
  </section>
}
