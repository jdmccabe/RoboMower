import {useCallback,useEffect,useRef,useState} from 'react'
import {NavLink} from 'react-router-dom'
import {Bell,Check,RefreshCw} from 'lucide-react'
import {api} from './api'
import type {MowerCommand,Workspace} from './types'
import {useDisplay,usePreferences} from './preferenceContext'
import {formatObserved,notificationAllowed} from './display'
import {faultEpisodeOutcomes} from './useFaultEpisodeMap'
import type {FaultEpisode} from './useFaultEpisodeMap'

type Event={id:string;source:string;mower_id:string;observed_at:string;kind:string;title:string;category:string;notice:boolean;read_at:string|null;data:Record<string,unknown>}
type Activity={source:string;mower_id:string;events:Event[];unread:number;total:number;limit:number;commands:MowerCommand[]}
const title=(s:unknown)=>typeof s==='string'?s.toLowerCase().replaceAll('_',' '):'Unknown'
function useActivity(w:Workspace){
 const [data,setData]=useState<Activity|null>(null),[error,setError]=useState('')
 const mid=w.snapshot.mower.id,source=w.snapshot.source
 const load=useCallback(async()=>{const result=await api<Activity>('activity');if(result.mower_id!==mid||result.source!==source)throw new Error('The selected workspace changed. Reload this view.');return result},[mid,source])
 useEffect(()=>{let active=true;async function read(){try{const r=await load();if(active){setData(r);setError('')}}catch(e){if(active)setError(e instanceof Error?e.message:'Could not load activity.')}}const first=setTimeout(()=>void read(),0),timer=setInterval(()=>void read(),10000);return()=>{active=false;clearTimeout(first);clearInterval(timer)}},[load])
 async function refresh(){try{setData(await load());setError('')}catch(e){setError(e instanceof Error?e.message:'Could not load activity.')}}
 async function mark(ids:string[]){try{const result=await api<Activity>('activity/read',{ids,expected_mower_id:mid,expected_source:source});if(result.mower_id===mid&&result.source===source)setData(result);setError('')}catch(e){setError(e instanceof Error?e.message:'Could not mark notices read.')}}
 return {data,error,refresh,mark}
}

export function NotificationBell({workspace:w}:{workspace:Workspace}){
 const {data,error}=useActivity(w),{values,ready}=usePreferences(),last=useRef<string|null>(null)
 useEffect(()=>{
  if(!data)return
  const newest=data.events[0]?.observed_at??new Date().toISOString(),previous=last.current;last.current=newest
  if(!previous||!ready||w.mode!=='live'||w.access_role==='phone'||typeof Notification==='undefined'||Notification.permission!=='granted')return
  const eligible=data.events.filter(e=>e.notice&&!e.read_at&&e.observed_at>previous&&notificationAllowed(e.category,new Date(),values))
  if(!eligible.length)return
  let active=true
  void api<{ids:string[]}>('activity/claim-desktop',{ids:eligible.map(e=>e.id),expected_mower_id:w.snapshot.mower.id,expected_source:w.snapshot.source}).then(result=>{
   if(!active)return
   for(const event of eligible.filter(e=>result.ids.includes(e.id))){try{const notice=new Notification(event.title,{body:`${w.snapshot.mower.name} · observed ${formatObserved(event.observed_at,values)}`,tag:event.id,icon:'/icon-192.png'});notice.onclick=()=>{window.focus();window.location.hash='/history'}}catch{/* The persistent inbox remains available if OS delivery fails. */}}
  }).catch(()=>{/* No automatic retry; inbox remains available. */})
  return()=>{active=false}
 },[data,values,ready,w.mode,w.access_role,w.snapshot.mower.id,w.snapshot.source,w.snapshot.mower.name])
 return <NavLink className="notification-bell icon-button" to="/history" aria-label={error?'Alerts unavailable':`Alerts: ${data?.unread??0} unread`} title={error||'Open alerts and history'}><Bell size={18}/>{!!data?.unread&&<span>{data.unread>99?'99+':data.unread}</span>}</NavLink>
}

function eventDetail(event:Event){
 const d=event.data,current=d.current as Record<string,unknown>|undefined
 if(event.kind==='wifi_fault'){
  const wifi=d.wifi as {cycle:number;earliest_ms:number;latest_ms:number}
  const cloud=d.last_cloud as {battery_percent?:number;status?:{activity?:string}}
  const context=d.cloud_fresh?`Cloud report · ${cloud.battery_percent==null?'battery unknown':cloud.battery_percent+'%'} · ${title(cloud.status?.activity)}`:'Cloud status unconfirmed'
  return `Sample ${wifi.cycle} · ${new Date(wifi.earliest_ms).toLocaleTimeString()}–${new Date(wifi.latest_ms).toLocaleTimeString()} · ${context}`
 }
 if(event.kind==='activity'||event.kind==='baseline')return `${title(current?.state)} · ${title(current?.activity)}${d.across_gap?' · change occurred across an observation gap':''}`
 if(event.kind==='observation_gap')return `${Math.round(Number(d.seconds)/60)} minutes without an observation. Events inside the gap are unknown.`
 if(event.kind==='area_completed')return `${String(d.area_name??'Area')} · ${String(d.note??'')}`
 if(event.kind==='fault_episode'){
  const span=typeof d.observed_span_seconds==='number'&&d.observed_span_seconds>0?`${d.observed_span_seconds.toLocaleString()} s observed`:'One report'
  return `${span} · ${faultEpisodeOutcomes[d.outcome as FaultEpisode['outcome']]??'Outcome unknown'}`
 }
 if(event.kind==='satellite_search'){
  const seconds=Math.floor(Number(d.duration_seconds))
  const span=`${Math.floor(seconds/60)} min ${seconds%60} sec`
  const outcome=d.outcome==='search_state_cleared'?'A later fresh report cleared the search status.'
   :d.outcome==='observation_discontinuity'?'Observations were interrupted. The search outcome is unknown.'
    :d.outcome==='last_report_searching'?'The last observed report still showed a search.':''
  return `Search reports spanned ${span}. ${outcome} ${String(d.note??'')}`.trim()
 }
 return d.across_gap?'Detected after an observation gap; exact change time unknown.':typeof d.note==='string'?d.note:''
}
export function ActivityPanel({workspace:w,compact=false}:{workspace:Workspace;compact?:boolean}){
 const {data,error,refresh,mark}=useActivity(w),display=useDisplay(),[filter,setFilter]=useState(compact?'alerts':'all'),[query,setQuery]=useState('')
 const events=(data?.events??[]).filter(e=>(filter==='all'||filter==='alerts'&&e.notice||e.kind===filter||filter==='fault'&&e.kind==='wifi_fault')&&`${e.title} ${eventDetail(e)}`.toLowerCase().includes(query.toLowerCase()))
 const commands=filter==='all'||filter==='commands'?data?.commands??[]:[]
 const rows=[...events.map(e=>({id:e.id,at:e.observed_at,title:e.title,detail:eventDetail(e),unread:e.notice&&!e.read_at,kind:e.kind})),
  ...commands.filter(c=>`${c.kind} ${c.message}`.toLowerCase().includes(query.toLowerCase())).map(c=>({id:c.id,at:c.created_at,title:`${c.kind} · ${c.status}`,detail:c.message,unread:false,kind:'command'}))].sort((a,b)=>Date.parse(b.at)-Date.parse(a.at))
 const notices=rows.slice(0,compact?5:200).filter(e=>e.unread)
 return <section className="panel activity-panel"><div className="panel-heading"><div><span className="eyebrow">{w.mode==='demo'?'EXAMPLE WORKSPACE':'OBSERVED ON THIS PC'}</span><h3>{compact?'Alert inbox':'Events & alerts'}</h3><p>{data?.unread??0} unread · {data?.total??0} saved events</p></div><div className="toolbar-actions"><button className="button secondary" onClick={()=>void refresh()}><RefreshCw size={14}/>Refresh events</button>{notices.length>0&&<button className="button secondary" onClick={()=>void mark(notices.map(e=>e.id))}><Check size={14}/>Mark shown alerts read</button>}</div></div>
  {error&&<div className="notice error" role="alert">{error}</div>}
  {!compact&&<div className="activity-filters"><label>Show<select aria-label="Event filter" value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All events and commands</option><option value="alerts">Alerts</option><option value="fault">Faults</option><option value="activity">State changes</option><option value="observation_gap">Observation gaps</option><option value="area_completed">Area completion</option><option value="satellite_search">Satellite search</option><option value="commands">App commands</option></select></label><label>Search<input aria-label="Search events" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Error, activity or area"/></label><a className="button secondary" href="/api/activity/export" download>Export latest events</a></div>}
  {rows.length?<ol className="activity-list">{rows.slice(0,compact?5:200).map(e=><li key={e.id} className={e.unread?'unread':''}><div><strong>{e.title}</strong><time dateTime={e.at}>{display.date(e.at)}</time>{e.detail&&<p>{e.detail}</p>}</div>{e.unread&&<button className="button secondary" aria-label={`Mark read: ${e.title}`} onClick={()=>void mark([e.id])}>Mark read</button>}</li>)}</ol>:<p>{data?'No matching saved events.':'Loading events…'}</p>}
  <p className="small-note">Events are detected from explicit cloud reads or recording. Times are when this PC observed the report. First observations and gaps do not establish the exact start or end of a job. Marking an alert read changes only this inbox.</p>
  {compact?<NavLink className="text-link" to="/history">Open all events and alerts</NavLink>:<p className="small-note">Showing up to 200 saved events and 200 app commands. Mower-clock messages are listed separately below. External firmware-tool activity is not imported.</p>}
 </section>
}

type Jobs={source:string;mower_id:string;truncated:boolean;note:string;jobs:{id:string;first_observed_at:string;last_observed_at:string;area_id:number|null;open:boolean;start_known:boolean;end_reason:string|null}[]}
export function JobHistory({workspace:w}:{workspace:Workspace}){
 const [data,setData]=useState<Jobs|null>(null),[error,setError]=useState(''),display=useDisplay()
 useEffect(()=>{let active=true;async function load(){try{const r=await api<Jobs>('jobs');if(active&&r.source===w.snapshot.source&&r.mower_id===w.snapshot.mower.id)setData(r)}catch{if(active)setError('Could not load observed job history.')}}const first=setTimeout(()=>void load(),0),timer=setInterval(()=>void load(),10000);return()=>{active=false;clearTimeout(first);clearInterval(timer)}},[w.snapshot.source,w.snapshot.mower.id])
 return <section className="panel"><span className="eyebrow">OBSERVED MOWING WINDOWS</span><h3>Job history</h3>{error&&<div className="notice error">{error}</div>}{data?.jobs.length?<div className="table-scroll"><table><thead><tr><th>First observed</th><th>Last observed</th><th>Area</th><th>Result</th></tr></thead><tbody>{data.jobs.map(j=><tr key={j.id}><td>{display.date(j.first_observed_at)}{!j.start_known&&<small>Start time unknown</small>}</td><td>{display.date(j.last_observed_at)}</td><td>{w.snapshot.work_areas.find(a=>a.workAreaId===j.area_id)?.name??j.area_id??'Unknown'}</td><td>{j.open?'Still mowing at last observation':title(j.end_reason)}</td></tr>)}</tbody></table></div>:<p>No observed mowing windows yet. Refresh or record observations to build history.</p>}<p className="small-note">{data?.note??'Observed windows are not exact runtimes or proof of completed cutting. Gaps end a window.'}{data?.truncated?' Older events fall outside this view’s 2,000-event window.':''}</p></section>
}
