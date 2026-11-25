const minute=60_000
const maxDuration=65_000*minute
const maxLead=366*24*60*minute

export const exceptionReasons={event:'Event',maintenance:'Maintenance',weather:'Weather',other:'Other'}
export const exceptionResumeLabels={timed:'Resume schedule after timer',manual:'Resume manually'}
export const missedStartLabels={skip:'Skip after one minute',while_open:'Start while the event is open'}

export const localDeadlineText=(value:string)=>new Date(value).toLocaleString(undefined,{
  year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short',
})

export function localMinute(timestamp:number) {
  const date=new Date(timestamp)
  return new Date(timestamp-date.getTimezoneOffset()*minute).toISOString().slice(0,16)
}

function localInstant(value:string) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return null
  const time=Date.parse(value)
  if (!Number.isFinite(time)||localMinute(time)!==value) return null
  const date=new Date(time)
  const offsetChange=new Date(time+24*60*minute).getTimezoneOffset()-date.getTimezoneOffset()
  // The local parser selects the first occurrence of a repeated clock minute.
  if (offsetChange>0 && localMinute(time+offsetChange*minute)===value) return null
  return date
}

export function exceptionDeadline(value:string,now:number) {
  const deadline=localInstant(value)
  const elapsed=deadline?deadline.getTime()-now:NaN
  return elapsed>0 && elapsed<=maxDuration?deadline:null
}

export function scheduledWindow(startValue:string,endValue:string,now:number) {
  const start=localInstant(startValue),end=localInstant(endValue)
  if (!start || !end) return null
  const lead=start.getTime()-now,duration=end.getTime()-start.getTime()
  return lead>0 && lead<=maxLead && duration>0 && duration<=maxDuration
    ?{start_at:start.toISOString(),end_at:end.toISOString()}:null
}
