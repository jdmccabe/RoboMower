import {useEffect,useState} from 'react'
import {ArrowDownToLine,Camera,ChevronLeft,ChevronRight,Pause,Play,Upload,X} from 'lucide-react'
import {api} from './api'
import {parseDiagnosticFile} from './diagnosticReplay'
import type {DiagnosticPayload} from './diagnosticReplay'
import {useDisplay} from './preferenceContext'
import {mowerClock} from './time'
import type {Workspace} from './types'
import './diagnostics.css'

type Capture={status:string;captured_at:string;snapshot_recorded:boolean;messages_fresh:boolean;private_report_saved:boolean}
export function DiagnosticCapture({workspace:w}:{workspace:Workspace}){
 const [busy,setBusy]=useState(false),[result,setResult]=useState<Capture|null>(null),[error,setError]=useState(''),display=useDisplay()
 async function capture(){setBusy(true);setError('');setResult(null);try{setResult(await api<Capture>('diagnostics/capture',{expected_mower_id:w.snapshot.mower.id,expected_source:w.snapshot.source}))}catch(e){setError(e instanceof Error?e.message:'The report could not be captured.')}finally{setBusy(false)}}
 return <div className="diagnostic-capture"><button className="button secondary" disabled={busy||w.mode!=='live'} onClick={()=>void capture()}><Camera size={15}/>{busy?'Capturing cloud report…':'Capture current cloud report'}</button>{error&&<div className="notice error" role="alert">{error}</div>}{result&&<p role="status">Report saved {display.date(result.captured_at)}. {result.messages_fresh?'Current cloud status and message history were recorded.':'The cloud observation was saved; message history could not be refreshed. The prior cache was retained.'} Native logs are not captured.</p>}</div>
}

function Replay({data,clear}:{data:DiagnosticPayload;clear:()=>void}){
 const [index,setIndex]=useState(0),[playing,setPlaying]=useState(false),display=useDisplay(),rows=data.observations,current=rows[index]
 useEffect(()=>{if(!playing)return;const timer=setTimeout(()=>{if(index>=rows.length-1)setPlaying(false);else setIndex(v=>v+1)},1000);return()=>clearTimeout(timer)},[playing,index,rows.length])
 const gap=index>0?(Date.parse(current.observed_at)-Date.parse(rows[index-1].observed_at))/1000:0
 return <div className="diagnostic-replay" role="region" aria-label="Diagnostic file replay"><div className="panel-heading"><div><span className="eyebrow">FILE DATA ONLY</span><h3>Diagnostic replay</h3><p>{data.model_family==='not_exported'?'Model not exported':data.model_family} · {data.source} capture · {rows.length} observations</p></div><button className="button secondary" onClick={clear}><X size={14}/>Clear replay</button></div>
  <div className="notice">This view reads the imported file in your browser. Replay does not contact or control the mower; the current account connection is unchanged.</div>
  {rows.length>0?<><div className="replay-controls"><button className="icon-button" aria-label="Previous replay sample" disabled={index===0} onClick={()=>{setPlaying(false);setIndex(v=>v-1)}}><ChevronLeft size={17}/></button><button className="button secondary" disabled={rows.length<2} onClick={()=>setPlaying(v=>!v)}>{playing?<Pause size={14}/>:<Play size={14}/>} {playing?'Pause replay':'Play replay'}</button><button className="icon-button" aria-label="Next replay sample" disabled={index>=rows.length-1} onClick={()=>{setPlaying(false);setIndex(v=>v+1)}}><ChevronRight size={17}/></button><label>Sample {index+1} / {rows.length}<input aria-label="Replay sample" type="range" min={0} max={rows.length-1} value={index} onChange={e=>{setPlaying(false);setIndex(Number(e.target.value))}}/></label></div>
   {gap>180&&<div className="notice">{Math.round(gap/60)} minute observation gap before this sample. No activity is interpolated.</div>}
   <dl className="definition-list replay-status"><dt>Observed by PC</dt><dd>{display.date(current.observed_at)}</dd><dt>Vendor status timestamp</dt><dd>{current.source_timestamp??'Not reported'} · raw UTC milliseconds</dd><dt>State</dt><dd data-replay-state>{current.status.state}</dd><dt>Activity</dt><dd>{current.status.activity}</dd><dt>Inactive reason</dt><dd>{current.status.inactive_reason}</dd><dt>Error code</dt><dd>{current.status.error_code??'Not reported'}</dd><dt>Cloud confirmability</dt><dd>{current.status.error_confirmable===null?'Not reported':current.status.error_confirmable?'Yes':'No'}</dd><dt>Battery</dt><dd>{current.battery_percent===null?'Not reported':`${current.battery_percent}%`}</dd><dt>Area alias</dt><dd>{current.status.area_alias??'Not reported'}</dd></dl>
  </>:<p>No observation samples are present in this file.</p>}
  <details className="replay-events"><summary>{data.events.length} reported events</summary><div className="table-scroll"><table><thead><tr><th>PC observation time</th><th>Event</th><th>Reported fields</th></tr></thead><tbody>{data.events.map(e=><tr key={e.id}><td>{display.date(e.observed_at)}</td><td>{e.kind}</td><td><code>{JSON.stringify(e.data)}</code></td></tr>)}</tbody></table></div></details>
  <details className="replay-events"><summary>{data.commands.length} app command outcomes</summary><div className="table-scroll"><table><thead><tr><th>Recorded time</th><th>Kind</th><th>Outcome</th><th>HTTP</th></tr></thead><tbody>{data.commands.map(c=><tr key={c.id}><td>{display.date(c.created_at)}</td><td>{c.kind}</td><td>{c.status}</td><td>{c.http_status??'Unknown'}</td></tr>)}</tbody></table></div></details>
  <details className="replay-events"><summary>{data.messages.length} mower-clock messages</summary><div className="table-scroll"><table><thead><tr><th>Mower clock</th><th>Code</th><th>Severity</th></tr></thead><tbody>{data.messages.map((m,i)=><tr key={i}><td>{m.time?mowerClock(m.time,'message'):'Not reported'}</td><td>{m.code??'Unknown'}</td><td>{m.severity}</td></tr>)}</tbody></table></div></details>
  <p className="small-note">Message seconds or milliseconds are displayed as the mower’s local calendar, without a timezone shift. Raw values remain in the file; unknown units stay explicit.</p>
  {Object.entries(data.limits).some(([k,v])=>k.endsWith('_truncated')&&v===true)&&<p className="small-note">This bounded export omits older records. Use the complete observation export privately when full history is needed.</p>}
 </div>
}

export function DiagnosticsPanel({workspace:w}:{workspace:Workspace}){
 const [data,setData]=useState<DiagnosticPayload|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[generation,setGeneration]=useState(0)
 async function open(file:File){setBusy(true);setError('');try{if(file.size>4*1024*1024)throw new Error('Choose a diagnostic file no larger than 4 MiB.');const result=await parseDiagnosticFile(await file.text());setData(result);setGeneration(v=>v+1)}catch(e){setError(e instanceof Error?e.message:'This diagnostic file could not be opened.')}finally{setBusy(false)}}
 const query=new URLSearchParams({expected_mower_id:w.snapshot.mower.id,expected_source:w.snapshot.source})
 return <section className="panel diagnostic-panel"><div className="panel-heading"><div><span className="eyebrow">DIAGNOSE WITHOUT CLEARING THE STATE</span><h3>Diagnostic export & replay</h3></div><Upload size={20}/></div>
  <p>Preserve a fresh cloud report before a reset or acknowledgement. Private reports stay on this PC. The redacted download excludes credentials, names, coordinates and free-text notes; observation times and fault codes remain.</p>
  <div className="diagnostic-actions"><DiagnosticCapture workspace={w}/><a className="button secondary" href={`/api/diagnostics/export?${query}`} download><ArrowDownToLine size={15}/>Download redacted diagnostics</a></div>
  <p className="small-note">The download uses cached reports and up to 500 observations; it sends no mower request. Capture reads cloud status/messages once and records one observation, without enabling the recorder or clearing a fault. Browser replay never changes the connected workspace.</p>
  <label className="diagnostic-file-label">Open diagnostic file<input aria-label="Open diagnostic file" type="file" accept=".json,application/json" disabled={busy} onChange={e=>{const file=e.currentTarget.files?.[0];if(file)void open(file);e.currentTarget.value=''}}/></label>
  {busy&&<p role="status">Checking diagnostic format and checksum…</p>}{error&&<div className="notice error" role="alert">{error} The previous valid replay remains available.</div>}
  {data&&<Replay key={generation} data={data} clear={()=>{setData(null);setError('')}}/>}
 </section>
}
