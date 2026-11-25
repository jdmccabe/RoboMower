import type {ReactNode} from 'react'
import {commandStatuses} from './display'
import {useDisplay} from './preferenceContext'
import {exceptionReasons,exceptionResumeLabels,missedStartLabels} from './scheduleException'
import type {ScheduleConflict,ScheduleEvent} from './types'

const eventStates={scheduled:'Scheduled',claimed:'Submission record unavailable',skipped:'Skipped',cancelled:'Cancelled'}

export function ScheduleEventSummary({event,paused,children}:{event:ScheduleEvent;paused?:boolean;children?:ReactNode}) {
  const display=useDisplay()
  const command=event.command
  const verification=command?.verification
  const status=command?commandStatuses[command.status]:event.state==='scheduled'&&paused?'Paused':eventStates[event.state]
  const resultTime=command?.submitted_at??event.resolved_at
  const message=command?.status==='accepted'&&verification?null:command?.message??event.message
  const checkedLate=event.state==='claimed' && event.resolved_at && Date.parse(event.resolved_at)-Date.parse(event.start_at)>60_000
  return <article className="command-result" aria-label={`${exceptionReasons[event.reason]} parking`}>
    <div className="command-result-heading"><strong>{exceptionReasons[event.reason]}</strong><span className="badge">{status}</span></div>
    <p>Starts {display.date(event.start_at)}. {event.resume_policy==='manual'?'Review after':'Ends around'} {display.date(event.end_at)}.</p>
    <p>{exceptionResumeLabels[event.resume_policy]}. {missedStartLabels[event.missed_start]}.</p>
    {event.weather&&<p>{event.weather.message}</p>}
    {checkedLate&&<p>The service checked the event after its start while the window was open.</p>}
    {message&&<p>{message}</p>}
    {resultTime&&<p className="small-note">{command?.submitted_at?'Submitted':'Processed'} {display.date(resultTime)}.</p>}
    {command?.verification_error&&<p>{command.verification_error}</p>}
    {verification&&<p>{verification.newer_source_status===false?'The status check lacks a fresh mower report.':
      `Reported activity ${verification.status.activity?.toLowerCase().replaceAll('_',' ')??'unavailable'}.`}
      {' '}Checked {display.date(verification.observed_at)}.</p>}
    {children}
  </article>
}

export function ScheduleConflicts({events,conflicts=[]}:{events:ScheduleEvent[];conflicts?:ScheduleConflict[]}) {
  const display=useDisplay()
  if (!conflicts.length) return null
  const byId=new Map(events.map(event=>[event.id,event]))
  return <div className="command-result" aria-label="Scheduling conflicts">
    <strong>Scheduling conflicts</strong>
    {conflicts.map(conflict=>{
      const event=byId.get(conflict.event_id),earlier=byId.get(conflict.with_event_id)
      if (!event||!earlier) return null
      const laterName=`${exceptionReasons[event.reason]} on ${display.date(event.start_at)}`
      const earlierName=`${exceptionReasons[earlier.reason]} on ${display.date(earlier.start_at)}`
      return <p key={event.id}>{conflict.kind==='overlap'?`${laterName} overlaps ${earlierName}.`:
        `${earlierName} requires manual resume and may block ${laterName}.`}</p>
    })}
  </div>
}
