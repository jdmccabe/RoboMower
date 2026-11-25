import {useRef,useState} from 'react'
import {RefreshCw} from 'lucide-react'
import type {Action} from './CommandPanel'
import {commandStatuses} from './display'
import {useDisplay} from './preferenceContext'
import {exceptionDeadline,exceptionReasons,exceptionResumeLabels,localDeadlineText,localMinute} from './scheduleException'
import type {ScheduleException,ScheduleExceptionParams,Workspace} from './types'

const reports:Record<ScheduleException['report'],string>={
  awaiting:'Waiting for a fresh mower report after submission.',
  offline:'The mower reports offline.',
  timed_hold:'The mower reports a parking override.',
  manual_hold:'The mower reports the manual park mode.',
  schedule:'The mower reports its normal schedule planner.',
  other:'The mower reports a different mode or restriction.',
}
type Review={mowerId:string;name:string;params:ScheduleExceptionParams}

export function ScheduleExceptionPanel({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const display=useDisplay()
  const [reason,setReason]=useState<ScheduleExceptionParams['reason']>('event')
  const [policy,setPolicy]=useState<ScheduleExceptionParams['resume_policy']|''>('')
  const [end,setEnd]=useState(()=>localMinute(Date.now()+60*60_000))
  const [review,setReview]=useState<Review|null>(null)
  const [error,setError]=useState('')
  const applying=useRef(false)
  const saved=w.mode==='live'?w.schedule_exception:null
  const lastId=saved?.request.id??null
  const latest=w.commands?.find(command=>command.kind==='ScheduleException')
  const failed=latest?.status==='not_sent'||latest?.status==='rejected'?latest:null
  const available=w.mode==='live' && !w.read_only && w.snapshot.connected!==false
  const stale=review && (review.mowerId!==w.snapshot.mower.id||review.params.expected_exception_id!==lastId)

  function prepare() {
    const deadline=exceptionDeadline(end,Date.now())
    if (!deadline) {
      setReview(null)
      setError('Choose an unambiguous local time within the next 65,000 minutes.')
      return
    }
    if (!policy) return
    setError('')
    setReview({mowerId:w.snapshot.mower.id,name:w.snapshot.mower.name,
      params:{reason,resume_policy:policy,end_at:deadline.toISOString(),expected_exception_id:lastId}})
  }

  async function apply() {
    if (!review || stale || !available || busy || applying.current) return
    if (Date.parse(review.params.end_at)<=Date.now()) {
      setReview(null)
      setError('The selected time has passed. Choose a new end time and review it.')
      return
    }
    applying.current=true
    setReview(null)
    try {
      await act('commands',{request_id:crypto.randomUUID(),expected_mower_id:review.mowerId,kind:'ScheduleException',params:review.params})
    } finally {applying.current=false}
  }

  return <section className="panel schedule-exception" aria-label="Temporary schedule exception">
    <h3>Temporary schedule exception</h3>
    <p>Park now for an event, weather or maintenance. Choose how the mower returns to its saved schedule.</p>
    {w.mode!=='live'?<p>Connect your account to use schedule exceptions.</p>:<>
      {!available&&<p className="small-note">A connected mower with cloud controls is required to apply an exception.</p>}
      <form className="command-options" aria-label="Plan schedule exception" onSubmit={event=>{event.preventDefault();prepare()}}>
        <div className="editor-fields">
          <label>Reason<select aria-label="Exception reason" value={reason} onChange={event=>{setReason(event.target.value as typeof reason);setReview(null)}}>
            {Object.entries(exceptionReasons).map(([value,label])=><option key={value} value={value}>{label}</option>)}
          </select></label>
          <label>Resume policy<select aria-label="Resume policy" value={policy} required onChange={event=>{setPolicy(event.target.value as typeof policy);setReview(null)}}>
            <option value="">Choose a policy</option>
            {Object.entries(exceptionResumeLabels).map(([value,label])=><option key={value} value={value}>{label}</option>)}
          </select></label>
          <label>{policy==='manual'?'Review time':'Park until'}<input type="datetime-local" value={end} required onChange={event=>{setEnd(event.target.value);setReview(null)}}/></label>
        </div>
        <p>Enter the time in this browser’s time zone ({Intl.DateTimeFormat().resolvedOptions().timeZone}).</p>
        {policy==='manual'&&<p>The review time is for your reference. Use Mow → Resume schedule in One-off mowing or parking when you are ready.</p>}
        <button className="button secondary" disabled={!available||busy||!policy}>Review exception</button>
      </form>
      {error&&<p role="alert">{error}</p>}
      {review&&<div className="command-result" aria-label="Exception preview">
        <strong>{exceptionReasons[review.params.reason]} for {review.name}</strong>
        <p>{review.params.resume_policy==='timed'?`Request parking until ${localDeadlineText(review.params.end_at)}, then follow the saved schedule.`:
          `Request parking until you resume the saved schedule. Review after ${localDeadlineText(review.params.end_at)}.`}</p>
        <p>The mower may drive to its charger. {review.params.resume_policy==='timed'&&'The timer rounds up to a whole minute.'}</p>
        {stale&&<p role="alert">The latest exception changed. Review your selection again.</p>}
        <button className="button primary" type="button" disabled={!!stale||!available||busy} onClick={()=>void apply()}>Apply exception</button>
      </div>}
      {failed&&<div className="command-result command-rejected" role="status"><strong>{commandStatuses[failed.status]}</strong><p>{failed.message}</p></div>}
      {saved&&<div className="command-result" role="status" aria-label="Saved exception">
        <div className="command-result-heading"><strong>{exceptionReasons[saved.request.params.reason]}</strong><span className="badge">{commandStatuses[saved.request.status]}</span></div>
        <p>{saved.request.params.resume_policy==='manual'?'Manual hold':'Timed hold'} · {saved.request.params.resume_policy==='manual'?'Review after':'Requested end'} {display.date(saved.request.params.end_at)}.</p>
        {saved.estimated_end_at&&<p>Estimated timer end {display.date(saved.estimated_end_at)}.</p>}
        {saved.end_passed&&<p>{saved.request.params.resume_policy==='manual'?'The review time has passed.':
          'The planned time has passed. Check the mower report below.'}</p>}
        <p>{reports[saved.report]}{saved.reported_at&&<small>Read {display.date(saved.reported_at)}. Reported activity {w.snapshot.status.activity?.toLowerCase().replaceAll('_',' ')??'unavailable'}.</small>}</p>
        {saved.request.status==='uncertain'&&<p>{saved.request.message}</p>}
        {saved.request.verification_error&&<p>{saved.request.verification_error}</p>}
        {['accepted','uncertain'].includes(saved.request.status)&&<button type="button" className="button secondary" disabled={busy}
          onClick={()=>void act(`commands/${saved.request.id}/verify`,{})}><RefreshCw size={14}/>Check exception status</button>}
      </div>}
    </>}
  </section>
}
