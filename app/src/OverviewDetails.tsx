import {NavLink} from 'react-router-dom'
import {ArrowRight, TriangleAlert} from 'lucide-react'
import {mowerClock} from './time'
import type {Workspace} from './types'
import type {Action} from './CommandPanel'

export function AttentionCard({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const s=w.snapshot
  const fault=typeof s.status.error_code==='number'&&s.status.error_code>0
  const stopped=['STOPPED','ERROR','FATAL_ERROR','ERROR_AT_POWER_UP','OFF','WAIT_POWER_UP','WAIT_UPDATING','UNKNOWN'].includes(s.status.state??'')
  if(w.mode!=='live'||(!fault&&!stopped))return null
  return <section className="panel attention-card"><TriangleAlert size={23}/><div><h3>{fault?`Mower reports error ${s.status.error_code}`:s.status.state==='STOPPED'?'Mower is stopped':`Mower state: ${s.status.state?.toLowerCase().replaceAll('_',' ')}`}</h3>
    <p>{fault?s.status.error_confirmable?'The mower reports this error as confirmable. Review its cause before acknowledging it.':'The current cloud report does not offer error confirmation.':s.status.state==='STOPPED'?'A stopped state can reflect a start requirement or a normal manual stop. It does not by itself prove the intermittent lockup.':'Review the current report before sending another action.'}</p>
    <div className="toolbar-actions"><NavLink className="text-link" to="/recovery">Review recovery details <ArrowRight size={14}/></NavLink><button className="button secondary" disabled={busy} onClick={()=>void act('record-once',{})}>Preserve observation</button></div>
  </div></section>
}

export function JobSummary({workspace:w}:{workspace:Workspace}) {
  const s=w.snapshot,area=s.work_areas.find(a=>a.workAreaId===s.status.work_area_id)
  const next=s.planner.nextStartTimestamp,override=s.planner.override as {action?:string}|undefined
  const charging=s.remaining_charging_seconds
  return <section className="panel"><span className="eyebrow">REPORTED PLAN</span><h3>Current work and next start</h3><dl className="definition-list">
    <dt>Work area</dt><dd>{area?.name??'No current area reported'}</dd><dt>Area progress</dt><dd>{typeof area?.progress==='number'?`${area.progress}%`:'Not reported'}</dd>
    <dt>Next scheduled start</dt><dd>{typeof next==='number'&&next>0?mowerClock(next):next===0?'No future start time reported':'Not reported'}</dd>
    <dt>Schedule override</dt><dd>{typeof override?.action==='string'?override.action.toLowerCase().replaceAll('_',' '):'Not reported'}</dd>
    <dt>Remaining charge time</dt><dd>{typeof charging==='number'&&charging>0?`About ${Math.ceil(charging/60)} minutes`:'Not reported'}</dd>
  </dl><p className="small-note">Scheduled time is the mower’s local clock. A planned start still depends on the mower’s current requirements. No charge estimate is inferred when the API returns zero.</p></section>
}
