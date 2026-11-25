import {useEffect,useRef,useState} from 'react'
import {NavLink} from 'react-router-dom'
import {api} from './api'
import type {Action} from './CommandPanel'
import {useDisplay} from './preferenceContext'
import {exceptionReasons,exceptionResumeLabels,localDeadlineText,localMinute,missedStartLabels,scheduledWindow} from './scheduleException'
import {ScheduleConflicts,ScheduleEventSummary} from './ScheduleEventSummary'
import type {ScheduleEventList,ScheduleEventValues,Workspace} from './types'

type Props={workspace:Workspace;act:Action;busy:boolean}

function ScheduleEventEditor({workspace:w,act,busy}:Props) {
  const display=useDisplay()
  const mower=w.snapshot.mower
  const [list,setList]=useState<ScheduleEventList|null>(null)
  const [readError,setReadError]=useState('')
  const [message,setMessage]=useState('')
  const [error,setError]=useState('')
  const [reload,setReload]=useState(0)
  const [changing,setChanging]=useState(false)
  const writing=useRef(false)
  const generation=useRef(0)
  const [dates,setDates]=useState(()=>{
    const hour=60*60_000,now=Date.now()
    return {start:localMinute(now+hour),end:localMinute(now+2*hour)}
  })
  const [reason,setReason]=useState<ScheduleEventValues['reason']>('event')
  const [policy,setPolicy]=useState<ScheduleEventValues['resume_policy']|''>('')
  const [missed,setMissed]=useState<ScheduleEventValues['missed_start']|''>('')
  const [review,setReview]=useState<(ScheduleEventValues & {request_id:string})|null>(null)
  const available=list?.status==='ready' && list.mower_id===mower.id && !w.read_only && !busy && !changing
  const overlap=review && list?.events.find(event=>event.state==='scheduled' && event.id!==review.request_id &&
    event.start_at<review.end_at && review.start_at<event.end_at)

  useEffect(()=>{
    let active=true
    async function load() {
      if (writing.current) return
      const current=++generation.current
      try {
        const data=await api<ScheduleEventList>('schedule-events')
        if (!active || generation.current!==current) return
        if (data.status!=='ready'||data.mower_id!==mower.id) throw new Error('Select the same connected mower to view its events.')
        setList(data);setReadError('')
      } catch (cause) {
        if (active && generation.current===current) {
          setList(null)
          setReadError(cause instanceof Error?cause.message:'Could not read scheduled events.')
        }
      }
    }
    void load()
    const timer=window.setInterval(()=>void load(),10_000)
    return()=>{active=false;window.clearInterval(timer)}
  },[mower.id,reload])

  function prepare() {
    if (!policy || !missed) return
    const times=scheduledWindow(dates.start,dates.end,Date.now())
    if (!times) {
      setReview(null);setError('Choose unambiguous times, a future start within 366 days and a window of up to 65,000 minutes.')
      return
    }
    setError('');setMessage('')
    setReview({...times,reason,resume_policy:policy,missed_start:missed,request_id:crypto.randomUUID()})
  }

  async function change(path:string,body:object,success:string) {
    if (!available || writing.current) return false
    writing.current=true
    generation.current++
    setChanging(true);setError('');setMessage('')
    try {
      const data=await api<ScheduleEventList>(path,{...body,expected_mower_id:mower.id})
      if (data.status!=='ready'||data.mower_id!==mower.id) throw new Error('The mower selection changed. Reload the event list.')
      setList(data);setMessage(success)
      return true
    } catch (cause) {
      setError(cause instanceof Error?cause.message:'Could not save the event.')
      return false
    } finally {
      writing.current=false
      setChanging(false)
    }
  }

  async function schedule() {
    if (!review || overlap) return
    if (Date.parse(review.start_at)<=Date.now()) {
      setReview(null);setError('The start time has passed. Choose a new time and review it.')
      return
    }
    if (await change('schedule-events',review,'Event scheduled.')) setReview(null)
  }

  return <>
    <p>The PC service checks for events while it is running and connected to the mower’s account.</p>
    {list?.automation?.paused&&<p>Automations are paused on this PC. <NavLink to="/automations">Manage automations</NavLink></p>}
    {readError&&<p role="alert">{readError}</p>}
    {list?.check_error&&<p role="alert">{list.check_error}</p>}
    <form className="command-options" aria-label="Plan scheduled parking" onSubmit={event=>{event.preventDefault();prepare()}}>
      <div className="editor-fields">
        <label>Reason<select aria-label="Scheduled event reason" value={reason} onChange={event=>{setReason(event.target.value as typeof reason);setReview(null)}}>
          {Object.entries(exceptionReasons).map(([value,label])=><option key={value} value={value}>{label}</option>)}
        </select></label>
        <label>Resume policy<select aria-label="Event resume policy" value={policy} onChange={event=>{setPolicy(event.target.value as typeof policy);setReview(null)}}>
          <option value="">Choose a policy</option>
          {Object.entries(exceptionResumeLabels).map(([value,label])=><option key={value} value={value}>{label}</option>)}
        </select></label>
        <label>Event start<input type="datetime-local" value={dates.start} required onChange={event=>{setDates({...dates,start:event.target.value});setReview(null)}}/></label>
        <label>{policy==='manual'?'Event review time':'Event end'}<input type="datetime-local" value={dates.end} required onChange={event=>{setDates({...dates,end:event.target.value});setReview(null)}}/></label>
        <label>Missed start<select aria-label="Missed start policy" value={missed} onChange={event=>{setMissed(event.target.value as typeof missed);setReview(null)}}>
          <option value="">Choose a policy</option>
          {Object.entries(missedStartLabels).map(([value,label])=><option key={value} value={value}>{label}</option>)}
        </select></label>
      </div>
      <p>Enter times in this browser’s time zone ({Intl.DateTimeFormat().resolvedOptions().timeZone}).</p>
      <button className="button secondary" disabled={!available||!policy||!missed}>Review scheduled event</button>
    </form>
    {review&&<div className="command-result" aria-label="Scheduled event preview">
      <strong>{exceptionReasons[review.reason]} for {mower.name}</strong>
      <p>Request parking at {localDeadlineText(review.start_at)}.</p>
      <p>{review.resume_policy==='manual'?`Stay parked until you resume. Review at ${localDeadlineText(review.end_at)}.`:
        `Follow the saved schedule after the timer, around ${localDeadlineText(review.end_at)}.`}</p>
      <p>{review.missed_start==='skip'?'Skip if the start is missed by more than one minute.':'Start late only while the event window is open.'} The mower may drive to its charger when the event starts.</p>
      {overlap&&<p role="alert">This window overlaps {exceptionReasons[overlap.reason]} on {display.date(overlap.start_at)}.</p>}
      <button type="button" className="button primary" disabled={!available||!!overlap} onClick={()=>void schedule()}>Schedule event</button>
    </div>}
    {error&&<p role="alert">{error}</p>}
    {message&&<p role="status">{message}</p>}
    {list&&<ScheduleConflicts events={list.events} conflicts={list.conflicts}/>}
    {list?.events.map(event=><ScheduleEventSummary key={event.id} event={event} paused={list.automation?.paused}>
      {event.state==='scheduled'&&<button type="button" className="button secondary" disabled={!available}
        onClick={()=>void change(`schedule-events/${event.id}/cancel`,{},'Event cancelled.')}>Cancel event</button>}
      {event.command&&['accepted','uncertain'].includes(event.command.status)&&<button type="button" className="button secondary" disabled={!available}
        onClick={()=>{void act(`commands/${event.command?.id}/verify`,{}).then(()=>setReload(value=>value+1))}}>Check event status</button>}
    </ScheduleEventSummary>)}
    {list?.events.length===0&&<p className="small-note">There are no saved events for this mower.</p>}
    {list?.history_truncated&&<p className="small-note">Showing upcoming events and the most recent outcomes.</p>}
  </>
}

export function ScheduleEventsPanel(props:Props) {
  const [open,setOpen]=useState(false)
  if (props.workspace.mode!=='live') return null
  return <section className="panel schedule-exception" aria-label="Scheduled parking">
    <details onToggle={event=>setOpen(event.currentTarget.open)}>
      <summary>Schedule parking for a future event</summary>
      {open&&<ScheduleEventEditor {...props}/>}
    </details>
  </section>
}
