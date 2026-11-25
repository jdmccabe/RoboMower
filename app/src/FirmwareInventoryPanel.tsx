import {useEffect,useRef,useState} from 'react'
import {RefreshCw} from 'lucide-react'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import type {Workspace} from './types'

type Baseline={verified_date:string;image_sha256:string;image_bytes:number;current_image_verified:false}
type Node={index:number;stable:boolean;name:string|null;node_type:number|null;board_type:string|null;
  serial_number:string|null;application_version:string|null;boot_version:string|null}
type Inventory={source:'current_capture'|'previous_capture';read_at:string;main_version:string;node_count:number;
  refreshed:boolean;nodes:Node[]}
type Report={status:'not_connected'}|{status:'needs_read';mower_id:string;baseline:Baseline|null}|
  {status:'ready';mower_id:string;main:{version:string;package:string|null;read_at:string};
    inventory_status:'ready'|'empty'|'unavailable'|'changed_during_read'|'unsupported_version'|'discovering';inventory:Inventory|null;
    freshness:'recent'|'stale'|'clock_mismatch';fresh_for_ms:number;
    capture:{started_at:string;finished_at:string;sha256:string};baseline:Baseline|null}

const freshness={recent:'Recent read',stale:'Last saved read',clock_mismatch:'Clock mismatch'} as const
const states={
  discovering:'The board inventory was still being discovered when the read finished.',
  empty:'The latest read reported an empty inventory cache.',
  unavailable:'The latest board inventory was unavailable.',
  changed_during_read:'The node count changed during the latest read.',
  unsupported_version:'A matching inventory schema is needed for this reported Main version.',
}
const columns=[['node_type','Node type'],['board_type','Board revision'],['serial_number','Hardware serial'],
  ['application_version','Application version'],['boot_version','Boot version']] as const
function field(value:string|number|null) {
  return value===null?'Unavailable':value===''?'Empty':String(value)
}

function Boards({inventory}:{inventory:Inventory}) {
  const display=useDisplay()
  return <div className="firmware-boards">
    <h4>Reported boards</h4>
    <p>{inventory.source==='previous_capture'?'Previous inventory':'Inventory'} read {display.date(inventory.read_at)} · Main {inventory.main_version}</p>
    {inventory.refreshed&&<p className="small-note">The empty inventory cache was refreshed for this capture.</p>}
    <div className="table-scroll"><table className="firmware-inventory-table" aria-label="Reported board inventory">
      <thead><tr><th scope="col">Node</th>{columns.map(([,label])=><th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{inventory.nodes.map(node=><tr key={node.index}>
        <th scope="row">{node.name||`Node ${node.index+1}`}{!node.stable&&<small>Identity changed or unavailable</small>}</th>
        {columns.map(([key,label])=><td key={key} data-label={label}>{field(node[key])}</td>)}
      </tr>)}</tbody>
    </table></div>
  </div>
}

function ResearchReference({baseline}:{baseline:Baseline|null}) {
  if(!baseline)return <p>The project research reference is unavailable.</p>
  return <details className="firmware-reference"><summary>Project research reference</summary>
    <dl className="definition-list">
      <dt>Full image last verified</dt><dd>{baseline.verified_date}</dd>
      <dt>Image size</dt><dd>{baseline.image_bytes.toLocaleString()} bytes</dd>
      <dt>Verified image SHA-256</dt><dd><code>{baseline.image_sha256}</code></dd>
      <dt>Image hash from inventory read</dt><dd>Not measured</dd>
    </dl>
    <p className="small-note">This record covers the project's previously tested restore image. The compatibility check below reports a separate current image match.</p>
  </details>
}

export default function FirmwareInventoryPanel({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay(),mowerId=w.snapshot.mower.id
  const [report,setReport]=useState<Report|null>(null),[loadError,setLoadError]=useState(''),[readError,setReadError]=useState('')
  const [busy,setBusy]=useState(false)
  const reading=useRef(false),generation=useRef(0)
  useEffect(()=>{
    if(w.mode!=='live')return
    let active=true,polling=false
    async function load() {
      if(reading.current||polling)return
      polling=true
      const sequence=generation.current
      try {
        const query=new URLSearchParams({expected_mower_id:mowerId})
        const result=await api<Report>(`firmware-inventory?${query}`)
        if(!active||sequence!==generation.current)return
        if(result.status!=='not_connected'&&result.mower_id!==mowerId){
          setReport(null)
          setLoadError('The selected mower changed. Reload its firmware report.')
        }else{
          setReport(result)
          setLoadError('')
        }
      }catch(cause){
        if(active&&sequence===generation.current)
          setLoadError(cause instanceof Error?cause.message:'The saved firmware report is unavailable.')
      }finally{polling=false}
    }
    void load()
    const timer=window.setInterval(()=>void load(),10000)
    return ()=>{active=false;window.clearInterval(timer)}
  },[w.mode,mowerId])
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
      const result=await api<Report>('firmware-inventory/read',{expected_mower_id:mowerId})
      if(result.status==='not_connected'||result.mower_id!==mowerId){
        setReport(null)
        throw new Error('The selected mower changed. Reload its firmware report.')
      }
      setReport(result)
      setLoadError('')
    }catch(cause){
      setReadError(cause instanceof Error?cause.message:'The nearby firmware inventory read failed.')
    }finally{
      reading.current=false
      setBusy(false)
    }
  }

  const sample=report?.status==='ready'?report:null
  const baseline=report&&report.status!=='not_connected'?report.baseline:null
  const nearby=w.nearby_firmware_inventory
  return <section className="panel firmware-inventory" aria-label="Installed firmware and board inventory">
    <div className="panel-heading"><h3>Installed firmware and board inventory</h3>
      {sample&&<span className={`badge ${sample.freshness==='recent'?'ready':'planned'}`}>{freshness[sample.freshness]}</span>}
    </div>
    {w.mode!=='live'?<p>Connect the mower account to inspect its saved versions and board inventory.</p>:<>
      {w.access_role==='phone'?<p className="small-note">Read a new sample from the PC.</p>:<div className="toolbar-actions">
        <button className="button secondary" type="button" disabled={busy||!nearby?.configured||nearby.busy}
          onClick={()=>void read()}><RefreshCw size={15} className={busy?'map-loading-icon':''}/>
          {busy?'Reading nearby…':'Read nearby firmware inventory'}
        </button>
        <p className="small-note">{nearby?.configured?'Keep the mower awake and within Bluetooth range. An empty inventory cache may be refreshed.':'Configure the nearby Bluetooth reader on this PC.'}</p>
      </div>}
      {loadError&&<p className="notice error" role="alert">{loadError}</p>}
      {readError&&<p className="notice error" role="alert">{readError}</p>}
      {!sample?<p>{loadError?'Saved firmware information is unavailable.':report?'No public firmware report is saved for this mower.':'Loading saved firmware information…'}</p>:<>
        <dl className="definition-list firmware-main" aria-label="Reported Main versions">
          <dt>Main application</dt><dd>{sample.main.version}</dd>
          <dt>Software package</dt><dd>{field(sample.main.package)}</dd>
          <dt>Identity read</dt><dd><time dateTime={sample.main.read_at} title={sample.main.read_at}>{display.date(sample.main.read_at)}</time></dd>
        </dl>
        {sample.inventory_status!=='ready'&&<p className="notice">{states[sample.inventory_status]}</p>}
        {sample.inventory&&<Boards inventory={sample.inventory}/>}
      </>}
      {baseline&&<ResearchReference baseline={baseline}/>}
    </>}
  </section>
}
