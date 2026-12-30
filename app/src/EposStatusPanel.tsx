import {useEffect,useRef,useState} from 'react'
import {Radio,RefreshCw} from 'lucide-react'
import {api} from './api'
import {eposStateLabels} from './eposLabels'
import {locationAge,reportedAccuracy} from './locationTypes'
import {useDisplay} from './preferenceContext'
import type {Workspace} from './types'

type Observation={
  legacy:boolean;read_at:string;oldest_read_at:string;
  epos_enabled:boolean|null;epos_available:boolean|null;
  local_ready:boolean|null;local_reliable:boolean|null;local_accuracy_mm:number|null;
  gnss_ready:boolean|null;gnss_fix:string|null;gps_satellites:number|null;
  gps_fix_at:string|null;gps_accuracy_mm:number|null;rtk_solution:string|null;rtk_satellites:number|null;
  cloud:{enabled:boolean|null;connection:string|null;state:string|null;service_status:string|null;signal_percent:number|null};
  reference:{installed_position_reported:boolean;available:boolean|null;channel:string|null;signal_percent:number|null};
}
type Status={status:'not_connected'}|{status:'needs_read';mower_id:string}|
  {status:'ready';mower_id:string;freshness:'recent'|'stale'|'clock_mismatch';fresh_for_ms:number;observation:Observation}

const missing='Not reported'
const freshness={recent:'Recent read',stale:'Last saved read',clock_mismatch:'Clock mismatch'} as const

function label(value:string|null,labels:Record<string,string>) {
  return value ? labels[value]??'Unrecognized' : missing
}
function flag(value:boolean|null,yes:string,no:string) {
  return value===true ? yes : value===false ? no : missing
}
function percent(value:number|null) {
  return value===null ? missing : `${value}%`
}

function ReceiverEvidence({data}:{data:Observation}){
  const {gnss_ready:ready,gnss_fix:fix,gps_satellites:count,cloud,reference}=data
  const hasFix=fix==='2d_fix'||fix==='3d_fix'
  const receiver=ready!==true?'Unknown. Receiver readiness unconfirmed.':
    hasFix&&count!==null&&count>0?'Mower reported a GPS fix. This does not verify EPOS accuracy.':
    fix==='no_fix'&&count===0?'No GPS fix and zero satellites used. Check the mower’s view of the sky.':
    fix==='no_fix'?'No GPS fix. The cause is unknown.':'Unknown or conflicting receiver evidence.'
  const service=cloud.enabled===false?'Cloud corrections disabled.':
    cloud.enabled!==true?'Cloud status unknown.':
    cloud.service_status==='no_connection_to_data_provider'?'Cloud provider connection failed.':
    cloud.service_status==='reference_station_not_connected'?'Cloud reports a reference link failure.':
    ['not_connected','no_communication_channel'].includes(cloud.connection??'')?'Cloud correction link disconnected.':
    'Delivery of fresh corrections is unverified.'
  return <dl className="definition-list">
    <dt>Mower reception</dt><dd>{receiver}</dd>
    <dt>Station satellites</dt><dd>Unknown. The station link does not report its satellite count.</dd>
    <dt>Correction evidence</dt><dd>{service} {reference.available===false?'Local station unavailable.':''}</dd>
  </dl>
}

function Report({data}:{data:Observation}) {
  const display=useDisplay()
  const accuracy=(mm:number|null)=>mm===null?missing:display.values.units==='imperial'?display.distance(mm/1000):reportedAccuracy(mm)
  const {cloud,reference}=data
  return <>
    <dl className="definition-list">
      <dt>EPOS availability</dt><dd>{flag(data.epos_available,'Available','Unavailable')}</dd>
      <dt>EPOS mode</dt><dd>{flag(data.epos_enabled,'Enabled','Disabled')}</dd>
      <dt>Active correction source</dt><dd>{missing}</dd>
    </dl>
    <div className="two-column epos-status-grid">
      <div>
        <h4>Husqvarna Cloud corrections</h4>
        <dl className="definition-list">
          <dt>Cloud corrections</dt><dd>{flag(cloud.enabled,'Enabled','Disabled')}</dd>
          <dt>Connection</dt><dd>{label(cloud.connection,eposStateLabels.cloud_connection)}</dd>
          <dt>Request state</dt><dd>{label(cloud.state,eposStateLabels.cloud_state)}</dd>
          <dt>Service status</dt><dd>{label(cloud.service_status,eposStateLabels.cloud_service_status)}</dd>
          <dt>Reported signal</dt><dd>{percent(cloud.signal_percent)}</dd>
        </dl>
        <h4>Local reference station</h4>
        <dl className="definition-list">
          <dt>Installed position</dt><dd>{reference.installed_position_reported?'Reported':missing}</dd>
          <dt>Availability</dt><dd>{flag(reference.available,'Available','Unavailable')}</dd>
          <dt>Correction channel</dt><dd>{label(reference.channel,eposStateLabels.reference_channel)}</dd>
          <dt>Reported signal</dt><dd>{percent(reference.signal_percent)}</dd>
        </dl>
      </div>
      <div>
        <h4>Position fix</h4>
        <dl className="definition-list">
          <dt>Local position ready</dt><dd>{flag(data.local_ready,'Yes','No')}</dd>
          <dt>Local position reliable</dt><dd>{flag(data.local_reliable,'Yes','No')}</dd>
          <dt>Local accuracy estimate</dt><dd>{accuracy(data.local_accuracy_mm)}</dd>
          <dt>RTK solution</dt><dd>{label(data.rtk_solution,eposStateLabels.rtk_solution)}</dd>
          <dt>RTK satellites used</dt><dd>{data.rtk_satellites??missing}</dd>
          <dt>GPS receiver ready</dt><dd>{flag(data.gnss_ready,'Yes','No')}</dd>
          <dt>GPS fix</dt><dd>{label(data.gnss_fix,eposStateLabels.gps_fix)}</dd>
          <dt>GPS satellites used</dt><dd>{data.gps_satellites??missing}</dd>
          <dt>GPS accuracy estimate</dt><dd>{accuracy(data.gps_accuracy_mm)}</dd>
          <dt>GPS fix time</dt><dd>{data.gps_fix_at?display.date(data.gps_fix_at):missing}</dd>
        </dl>
      </div>
    </div>
  </>
}

export default function EposStatusPanel({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay()
  const mowerId=w.snapshot.mower.id,phone=w.access_role==='phone'
  const [status,setStatus]=useState<Status|null>(null),[loadError,setLoadError]=useState(''),[readError,setReadError]=useState('')
  const [reading,setReading]=useState(false)
  const request=useRef({reading:false,generation:0})

  useEffect(()=>{
    let active=true,polling=false
    async function load() {
      if(request.current.reading||polling)return
      const generation=request.current.generation
      polling=true
      try {
        const result=await api<Status>('epos-status')
        if(!active||generation!==request.current.generation)return
        if(result.status!=='not_connected'&&result.mower_id!==mowerId) {
          setStatus(null)
          setLoadError('The selected mower changed. Reload its status.')
        } else {
          setStatus(result)
          setLoadError('')
        }
      } catch(cause) {
        if(active&&generation===request.current.generation)
          setLoadError(cause instanceof Error?cause.message:'Could not read saved EPOS status.')
      } finally {polling=false}
    }
    void load()
    const timer=window.setInterval(()=>void load(),10000)
    return ()=>{active=false;window.clearInterval(timer)}
  },[mowerId])

  useEffect(()=>{
    if(status?.status!=='ready'||status.freshness!=='recent')return
    const timer=window.setTimeout(()=>setStatus(previous=>previous===status?
      {...status,freshness:'stale',fresh_for_ms:0}:previous),status.fresh_for_ms)
    return ()=>window.clearTimeout(timer)
  },[status])

  async function read() {
    if(request.current.reading)return
    request.current.reading=true
    request.current.generation++
    setReading(true)
    setReadError('')
    try {
      const result=await api<Status>('epos-status/read',{expected_mower_id:mowerId})
      if(result.status==='not_connected'||result.mower_id!==mowerId){
        setStatus(null)
        throw new Error('The selected mower changed. Reload its status.')
      }
      setStatus(result)
      setLoadError('')
    } catch(cause) {
      setReadError(cause instanceof Error?cause.message:'The nearby EPOS read failed.')
    } finally {
      request.current.reading=false
      setReading(false)
    }
  }

  const sample=status?.status==='ready'&&status.mower_id===mowerId?status:null
  const sourceTime=w.snapshot.source_timestamp
  const cloudReportedAt=sourceTime&&sourceTime>0&&sourceTime<=8.64e15?new Date(sourceTime).toISOString():null
  const searching=w.snapshot.status.inactive_reason==='SEARCHING_FOR_SATELLITES'
  const code=w.snapshot.status.error_code
  const diagnostic=code===145?'No correction data available. The failing source is unknown.':
    code===94?'Reference station communication disturbed. This does not identify satellite loss.':
    code===161?'Charging station signal missing. This is separate from satellite reception.':
    code===132?'EPOS accessory missing. Check accessory status before diagnosing reception.':
    code===93||code===111?'Precise position unavailable. Receiver and correction status are unresolved.':null
  return <section className="panel epos-status" aria-label="EPOS connection and corrections">
    <div className="panel-heading"><div><h3><Radio size={17}/>EPOS connection and corrections</h3>
      {sample&&<p>Bluetooth read {display.date(sample.observation.read_at)}
        {sample.freshness!=='clock_mismatch'&&` · ${locationAge(sample.observation.read_at)}`}</p>}</div>
      {sample&&<span className={`badge ${sample.freshness==='recent'?'ready':'planned'}`}>{freshness[sample.freshness]}</span>}
    </div>
    {(diagnostic||searching)&&<p className="notice">{diagnostic?`Husqvarna reported error ${code}`:'Husqvarna reported a satellite search'}{cloudReportedAt?` on ${display.date(cloudReportedAt)}.`:'. Source time unavailable.'} {diagnostic??'The search alone does not identify which signal was lost.'}</p>}
    {loadError&&<p className="notice error" role="alert">{loadError}</p>}
    {readError&&<p className="notice error" role="alert">{readError}</p>}
    {sample?<><h4>{sample.freshness==='recent'?'Evidence from the nearby read':'Historical evidence only'}</h4>
      <ReceiverEvidence data={sample.observation}/>
      <p className="small-note">Bluetooth and cloud reports have separate timestamps. Neither establishes a safe route.</p>
      <Report data={sample.observation}/>
      {sample.observation.legacy&&<p className="small-note">Read nearby for the full correction-link report.</p>}</>:
      <p>{status?'No nearby EPOS status saved for this mower.':loadError?'Saved status is unavailable.':'Loading saved EPOS status…'}</p>}
    {phone?<p className="small-note">Read a new sample from the PC.</p>:
      <div className="toolbar-actions epos-status-actions">
        <button className="button secondary" type="button" onClick={()=>void read()}
          disabled={reading||!w.nearby_locations?.configured||w.nearby_locations.busy}>
          <RefreshCw size={15} className={reading?'map-loading-icon':''}/>{reading?'Reading nearby…':'Read nearby EPOS status'}
        </button>
        <p className="small-note">{w.nearby_locations?.configured?'Keep the mower awake and within Bluetooth range.':'Configure the nearby Bluetooth reader on this PC.'}</p>
      </div>}
  </section>
}
