import {useEffect,useRef,useState} from 'react'
import {RefreshCw} from 'lucide-react'
import {api} from './api'
import {locationAge} from './locationTypes'
import {useDisplay} from './preferenceContext'
import type {Workspace} from './types'

type Reading={id:string;group:string;label:string;value:boolean|number|null;display:string|null;
  read_at:string|null;availability:'reported'|'failed'|'restricted'}
type Reason={id:string;label:string;value:boolean|null}
type Gate={id:string;label:string;allowed:boolean|null;known:boolean;read_at:string|null;gate_read_at:string|null;
  active:Reason[];fields:Reason[]}
type Report={status:'needs_read'|'not_connected';mower_id?:string}|
  {status:'ready';mower_id:string;main_version:string;freshness:'recent'|'stale'|'clock_mismatch';fresh_for_ms:number;
    capture:{started_at:string;finished_at:string;sha256:string};rows:Reading[];reason_groups:Gate[]}
const freshness={recent:'Recent read',stale:'Last saved read',clock_mismatch:'Clock mismatch'} as const

function GateReasons({gate}:{gate:Gate}) {
  const display=useDisplay()
  return <section className="start-gate-card" aria-label={gate.label}>
    <div className="panel-heading"><h4>{gate.label}</h4><strong>{gate.allowed===true?'Open':gate.allowed===false?'Closed':'Unknown'}</strong></div>
    {gate.known?<>{gate.active.length?<ul>{gate.active.map(reason=><li key={reason.id}>{reason.label}</li>)}</ul>:
      <p>No active reasons reported.</p>}</>:<p>Gate reasons unavailable.</p>}
    <details><summary>All reported reasons</summary>
      <dl className="definition-list">{gate.fields.map(reason=><div className="definition-pair" key={reason.id}>
        <dt>{reason.label}</dt><dd>{reason.value===true?'Active':reason.value===false?'Inactive':'Unknown'}</dd>
      </div>)}</dl>
    </details>
    {gate.read_at&&<p className="small-note"><time dateTime={gate.read_at} title={gate.read_at}>Reasons read {display.date(gate.read_at,true)}</time></p>}
  </section>
}

export default function StartRequirementsPanel({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay(),mowerId=w.snapshot.mower.id
  const [report,setReport]=useState<Report|null>(null),[loadError,setLoadError]=useState(''),[readError,setReadError]=useState('')
  const [busy,setBusy]=useState(false)
  const reading=useRef(false),generation=useRef(0)
  useEffect(()=>{
    let active=true,polling=false
    async function load() {
      if(reading.current||polling)return
      polling=true
      const sequence=generation.current
      try {
        const query=new URLSearchParams({expected_mower_id:mowerId})
        const result=await api<Report>(`start-requirements?${query}`)
        if(!active||sequence!==generation.current)return
        if(result.status!=='not_connected'&&result.mower_id!==mowerId){
          setReport(null)
          setLoadError('The selected mower changed. Reload its start requirements.')
        }else{
          setReport(result)
          setLoadError('')
        }
      }catch(cause){
        if(active&&sequence===generation.current)
          setLoadError(cause instanceof Error?cause.message:'The saved start requirements are unavailable.')
      }finally{polling=false}
    }
    void load()
    const timer=window.setInterval(()=>void load(),10000)
    return ()=>{active=false;window.clearInterval(timer)}
  },[mowerId])
  useEffect(()=>{
    if(report?.status!=='ready'||report.freshness!=='recent')return
    const timer=window.setTimeout(()=>setReport(previous=>previous===report?
      {...report,freshness:'stale',fresh_for_ms:0}:previous),report.fresh_for_ms)
    return ()=>window.clearTimeout(timer)
  },[report])

  async function read() {
    if(reading.current)return
    reading.current=true
    generation.current++
    setBusy(true)
    setReadError('')
    try{
      const result=await api<Report>('start-requirements/read',{expected_mower_id:mowerId})
      if(result.status==='not_connected'||result.mower_id!==mowerId){
        setReport(null)
        throw new Error('The selected mower changed. Reload its start requirements.')
      }
      setReport(result)
      setLoadError('')
    }catch(cause){
      setReadError(cause instanceof Error?cause.message:'The nearby start-state read failed.')
    }finally{
      reading.current=false
      setBusy(false)
    }
  }

  const sample=report?.status==='ready'?report:null
  const groups=sample?[...new Set(sample.rows.map(row=>row.group))]:[]
  const nearby=w.nearby_start_requirements
  return <section className="panel start-requirements" aria-label="Native start requirements">
    <div className="panel-heading"><h3>Native start requirements</h3>
      {sample&&<span className={`badge ${sample.freshness==='recent'?'ready':'planned'}`}>{freshness[sample.freshness]}</span>}
    </div>
    {w.access_role==='phone'?<p className="small-note">Read a new sample from the PC.</p>:
      <div className="toolbar-actions">
        <button className="button secondary" type="button" disabled={busy||!nearby?.configured||nearby.busy}
          onClick={()=>void read()}><RefreshCw size={15} className={busy?'map-loading-icon':''}/>
          {busy?'Reading nearby…':'Read nearby start requirements'}
        </button>
        <p className="small-note">{nearby?.configured?'Keep the mower awake and within Bluetooth range.':'Configure the nearby Bluetooth reader on this PC.'}</p>
      </div>}
    {loadError&&<p className="notice error" role="alert">{loadError}</p>}
    {readError&&<p className="notice error" role="alert">{readError}</p>}
    {!sample?<p>{loadError?'Saved start requirements are unavailable.':report?'No nearby start-state report is saved for this mower.':'Loading saved start requirements…'}</p>:
      <>
        <p className="start-capture-time">Read {display.date(sample.capture.started_at)} – {display.date(sample.capture.finished_at,true)}
          {sample.freshness!=='clock_mismatch'&&` · ${locationAge(sample.capture.finished_at)}`}</p>
        <p className="small-note">The getters run in sequence during this capture.</p>
        <div className="start-gate-grid">{sample.reason_groups.map(gate=><GateReasons key={gate.id} gate={gate}/>)}</div>
        <div className="two-column start-reading-groups">{groups.map(group=><details key={group} open={group==='STOP'||group==='Start gates'}>
          <summary>{group}</summary><dl className="definition-list">{sample.rows.filter(row=>row.group===group).map(row=>
            <div className="definition-pair" key={row.id}><dt>{row.label}</dt>
              <dd><span title={row.read_at??undefined}>{row.display??(row.availability==='restricted'?'Service access required':'Unavailable')}</span></dd>
            </div>)}</dl>
        </details>)}</div>
        <p className="small-note">Main firmware {sample.main_version}</p>
      </>}
  </section>
}
