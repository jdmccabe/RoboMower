import {RefreshCw} from 'lucide-react'
import {useNearbyReport} from './useNearbyReport'
import {useDisplay} from './preferenceContext'
import type {Workspace} from './types'

type Report={status:'not_connected'}|{status:'needs_read';mower_id:string}|{
  status:'ready';mower_id:string;main_version:string;freshness:'recent'|'stale'|'clock_mismatch';fresh_for_ms:number;
  capture:{started_at:string;finished_at:string;sha256:string};
  rows:{id:string;group:string;label:string;value:number|boolean|null;raw_value:number|boolean|null;raw_units:string;
    display:string;availability:'reported'|'unavailable'|'unknown_code'|'out_of_range'|'not_connected';read_at:string|null}[]}
const labels={recent:'Recent read',stale:'Last saved read',clock_mismatch:'PC capture clock mismatch'}

export default function ConnectivityPanel({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay(),{report,loadError,readError,busy,read}=useNearbyReport<Report>(w,'native-connectivity')
  const sample=report?.status==='ready'?report:null,nearby=w.nearby_connectivity
  return <section className="panel health-panel" aria-label="Nearby mower connections">
    <div className="panel-heading"><h3>Nearby mower connections</h3>
      {sample&&<span className={`badge ${sample.freshness==='recent'?'ready':'planned'}`}>{labels[sample.freshness]}</span>}
    </div>
    {w.access_role==='phone'?<p className="small-note">Read a new sample from the PC.</p>:<div className="toolbar-actions">
      <button className="button secondary" disabled={busy||!nearby?.configured||nearby.busy} onClick={()=>void read()}>
        <RefreshCw size={15} className={busy?'map-loading-icon':''}/>{busy?'Reading nearby…':'Read nearby connection status'}
      </button>
      <p className="small-note">{nearby?.configured?'Keep the mower awake within Bluetooth range.':'Configure the nearby Bluetooth reader on this PC.'}</p>
    </div>}
    {loadError&&<p className="notice error" role="alert">{loadError}</p>}
    {readError&&<p className="notice error" role="alert">{readError}</p>}
    {sample?<>
      <p className="small-note">Read window {display.date(sample.capture.started_at)} – {display.date(sample.capture.finished_at)} · {sample.main_version}</p>
      <div className="health-groups">{['Wi-Fi','Automower Connect','Connection totals'].map(group=><div key={group}>
        <h4>{group}</h4><dl className="definition-list">{sample.rows.filter(row=>row.group===group).map(row=><div className="definition-pair" key={row.id}>
          <dt>{row.label}</dt><dd className={row.availability==='out_of_range'?'health-out-of-range':''}
            title={`${row.read_at??'No successful read'}${row.raw_value===null?'':` · Native value: ${String(row.raw_value)}${row.raw_units?' '+row.raw_units:''}`}`}>{row.display}</dd>
        </div>)}</dl>
      </div>)}</div>
    </>:<p>{loadError?'Saved connection readings are unavailable.':report?'No nearby connection report is saved for this mower.':'Loading saved connection readings…'}</p>}
    <p className="small-note">These are mower-reported values, separate from this PC’s cloud login and Bluetooth connection. They do not test Internet access. Native owner means Operator or Reference station; it is not a debug-session owner.</p>
    <p className="small-note">The IP-address getter requires advanced access and is not read here. Network names, passwords, scanning and network changes are not accessed by this check.</p>
  </section>
}
