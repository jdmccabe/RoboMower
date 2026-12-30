import {useEffect,useState} from 'react'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import {faultName} from './recoveryPreview'

type Trace = {
  mower_id:string; received_at:string|null; state?:number; error?:number
  attempts:{kind:string; submitted_at:string; truncated:boolean
    windows:{first:number;last:number;duration_ms:number;all_speeds_zero:boolean;received_at:string}[]}[]
}
const states=['Off','Waiting for safety PIN','Stopped','Fatal error','Pending start','Paused','Operating','Restricted','Error']
function action(kind:string){
  if(kind==='ParkAtMaintenancePoint')return 'Maintenance point'
  if(kind.startsWith('Park')||kind==='ScheduleException')return 'Return to charger'
  return kind==='ResumeSchedule'?'Resume schedule':'Start'
}

export default function StopHistory({mowerId}:{mowerId:string}){
  const display=useDisplay()
  const [data,setData]=useState<Trace|null>(null)
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    let active=true,reading=false
    async function refresh(){
      if(reading)return
      reading=true
      try{
        const next=await api<Trace>('stop-history?'+new URLSearchParams({expected_mower_id:mowerId}))
        if(next.mower_id!==mowerId)throw Error()
        if(active){setData(next);setFailed(false)}
      }catch{if(active)setFailed(true)}
      finally{reading=false}
    }
    void refresh()
    const timer=setInterval(()=>void refresh(),30000)
    return ()=>{active=false;clearInterval(timer)}
  },[mowerId])
  return <section className="panel" aria-label="Onboard stop history">
    <h3>Onboard stop history</h3>
    {failed&&<p role="alert">Could not refresh saved Wi-Fi logs. Any readings below are historical.</p>}
    {!data&&!failed&&<p>Checking saved Wi-Fi logs…</p>}
    {data&&!data.received_at&&<p>No onboard uploads found for this mower.</p>}
    {data?.received_at&&<>
      <p>Last Wi-Fi file received {display.date(data.received_at,true)} · <strong>{states[data.state??-1]??'Incomplete reading'}</strong>
        {!!data.error&&<> · {faultName(data.error)} ({data.error})</>}</p>
      <p>Upload times can lag behind the mower. These logs show brief start attempts the cloud may miss. They cannot identify who pressed STOP or establish the cause.</p>
      {data.attempts.map(row=><div key={row.submitted_at}>
        <strong>{action(row.kind)} · {display.date(row.submitted_at,true)}</strong>
        {row.windows.map(hit=><p key={hit.received_at+hit.first}>
          Stopped → Pending start → Stopped · {(hit.duration_ms/1000).toFixed(2)} s between samples {hit.first} and {hit.last}.
          {hit.all_speeds_zero?' Travel and blade speeds read zero throughout the attempt.':' Stationary status unconfirmed.'}
        </p>)}
        {row.truncated?<p>Too much overlapping data for a complete comparison.</p>:!row.windows.length&&<p>No complete stopped-start-stopped sequence found in this upload window.</p>}
      </div>)}
      <small>Compares files received from 30 seconds before to 3 minutes after each request. Timing alone cannot link a sequence to a specific command.</small>
    </>}
  </section>
}
