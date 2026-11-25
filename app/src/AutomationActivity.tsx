import {useEffect,useRef,useState} from 'react'
import {NavLink} from 'react-router-dom'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import {ScheduleConflicts,ScheduleEventSummary} from './ScheduleEventSummary'
import type {AutomationControl,ScheduleEventList,Workspace} from './types'

const controlEndpoint='automation-control'
const pageSize=20

export default function AutomationActivity({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay()
  const mower=w.snapshot.mower
  const [control,setControl]=useState<AutomationControl|null>(null)
  const [list,setList]=useState<ScheduleEventList|null>(null)
  const [controlError,setControlError]=useState('')
  const [activityError,setActivityError]=useState('')
  const [saveError,setSaveError]=useState('')
  const [changing,setChanging]=useState(false)
  const [reload,setReload]=useState(0)
  const [visible,setVisible]=useState(pageSize)
  const posting=useRef(false)
  const controlGeneration=useRef(0)

  useEffect(()=>{
    let active=true
    let reading=false
    async function readControl() {
      if (posting.current || reading) return
      reading=true
      const generation=++controlGeneration.current
      try {
        const data=await api<AutomationControl>(controlEndpoint)
        if (active && generation===controlGeneration.current) {
          setControl(data)
          setControlError('')
        }
      } catch (error) {
        if (active && generation===controlGeneration.current) {
          setControl(null)
          setControlError(error instanceof Error?error.message:'Could not read the automation setting.')
        }
      } finally {reading=false}
    }
    void readControl()
    const timer=window.setInterval(()=>void readControl(),10_000)
    return()=>{active=false;window.clearInterval(timer)}
  },[reload])

  useEffect(()=>{
    if (w.mode!=='live') return
    let active=true
    let reading=false
    async function readActivity() {
      if (reading) return
      reading=true
      try {
        const data=await api<ScheduleEventList>('schedule-events')
        if (data.status!=='ready'||data.mower_id!==mower.id) throw new Error('Select the same mower to view its automation activity.')
        if (active) {
          setList(data)
          setActivityError('')
        }
      } catch (error) {
        if (active) {
          setList(null)
          setActivityError(error instanceof Error?error.message:'Could not read the automation activity.')
        }
      } finally {reading=false}
    }
    void readActivity()
    const timer=window.setInterval(()=>void readActivity(),10_000)
    return()=>{active=false;window.clearInterval(timer)}
  },[w.mode,mower.id])

  async function change(paused:boolean) {
    if (posting.current || w.read_only || (!paused&&!control)) return
    posting.current=true
    controlGeneration.current++
    setChanging(true)
    setSaveError('')
    try {
      const body=paused?{paused}:{paused,expected_revision:control?.revision}
      setControl(await api<AutomationControl>(controlEndpoint,body))
      setControlError('')
    } catch (error) {
      setSaveError(error instanceof Error?error.message:'Could not change the automation setting.')
      setReload(value=>value+1)
    } finally {
      posting.current=false
      setChanging(false)
    }
  }

  const events=list?.events??[]
  const queued=events.filter(event=>event.state==='scheduled').length
  const outcomes=events.filter(event=>event.state!=='scheduled').sort((a,b)=>
    Date.parse(b.resolved_at??b.start_at)-Date.parse(a.resolved_at??a.start_at))

  return <section className="panel" aria-label="Automation activity">
    <h3>Automation activity</h3>
    <div className="toolbar-actions">
      <button className="button primary" type="button" disabled={changing||w.read_only} onClick={()=>void change(!control?.paused)}>
        {changing?'Saving…':control?.paused?'Resume automations':'Pause automations'}
      </button>
      <p role="status">{control?(control.paused?'Automations paused on this PC.':'Automations enabled on this PC.'):
        controlError?'Automation setting unavailable.':'Reading automation setting…'}
        {control?.changed_at&&` Changed ${display.date(control.changed_at)}.`}</p>
    </div>
    {control?.paused&&<p className="small-note">Queued events use their missed-start policy when you resume automations.</p>}
    {controlError&&<p role="alert">{controlError}</p>}
    {saveError&&<p role="alert">{saveError}</p>}
    {w.mode!=='live'&&<p>Connect a mower account to view its activity.</p>}
    {activityError&&<p role="alert">{activityError}</p>}
    {list?.check_error&&<p role="alert">{list.check_error}</p>}
    {list&&<>
      <div className="toolbar-actions">
        <p>{mower.name} has {queued} queued {queued===1?'event':'events'}.</p>
        <NavLink to="/schedule" className="text-link">Open scheduled parking</NavLink>
      </div>
      <ScheduleConflicts events={events} conflicts={list.conflicts}/>
      {outcomes.length===0&&<p className="small-note">There are no processed events for this mower.</p>}
      {outcomes.slice(0,visible).map(event=><ScheduleEventSummary key={event.id} event={event}/>)}
      {outcomes.length>visible&&<button type="button" className="button secondary spaced" onClick={()=>setVisible(value=>value+pageSize)}>Show more outcomes</button>}
      {list.history_truncated&&<p className="small-note">Showing the most recent outcomes.</p>}
    </>}
  </section>
}
