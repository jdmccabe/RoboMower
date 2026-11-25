import {NavLink} from 'react-router-dom'
import {RefreshCw} from 'lucide-react'
import {useNearbyReport} from './useNearbyReport'
import {useDisplay} from './preferenceContext'
import type {Workspace} from './types'

type Report={status:'not_connected'}|{status:'needs_read';mower_id:string}|{
  status:'ready';mower_id:string;main_version:string;freshness:'recent'|'stale'|'clock_mismatch';fresh_for_ms:number;
  capture:{started_at:string;finished_at:string;sha256:string};
  rows:{id:string;group:string;label:string;value:number|boolean|null;units:string;display:string;
    availability:'reported'|'unavailable'|'out_of_range';read_at:string|null}[]
}
const freshness={recent:'Recent read',stale:'Last saved read',clock_mismatch:'Clock mismatch'}

export default function HealthPanel({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay(),{report,loadError,readError,busy,read}=useNearbyReport<Report>(w,'native-health')
  const sample=report?.status==='ready'?report:null,nearby=w.nearby_health
  return <section className="panel health-panel" aria-label="Battery and subsystem health">
    <div className="panel-heading"><h3>Battery and subsystem health</h3>
      {sample&&<span className={`badge ${sample.freshness==='recent'?'ready':'planned'}`}>{freshness[sample.freshness]}</span>}
    </div>
    {w.mode!=='live'?<p>Connect your mower account to inspect its saved health readings.</p>:<>
      {w.access_role==='phone'?<p className="small-note">Read a new sample from the PC.</p>:<div className="toolbar-actions">
        <button className="button secondary" type="button" disabled={busy||!nearby?.configured||nearby.busy} onClick={()=>void read()}>
          <RefreshCw size={15} className={busy?'map-loading-icon':''}/>{busy?'Reading nearby…':'Read nearby health'}
        </button>
        <p className="small-note">{nearby?.configured?'Keep the mower awake and within Bluetooth range.':'Configure the nearby Bluetooth reader on this PC.'}</p>
      </div>}
      {loadError&&<p className="notice error" role="alert">{loadError}</p>}
      {readError&&<p className="notice error" role="alert">{readError}</p>}
      {sample?<>
        <p className="small-note">Read window {display.date(sample.capture.started_at)} – {display.date(sample.capture.finished_at)} · {sample.main_version}</p>
        <div className="health-groups">{['Battery','Sensors'].map(group=><div key={group}>
          <h4>{group}</h4><dl className="definition-list">
            {sample.rows.filter(row=>row.group===group).map(row=><div className="definition-pair" key={row.id}>
              <dt>{row.label}</dt><dd title={row.read_at??'No successful read'} className={row.availability==='out_of_range'?'health-out-of-range':''}>{row.display}</dd>
            </div>)}
          </dl>
        </div>)}</div>
        <p className="small-note">Health and battery-life percentages are separate firmware fields. No physical capacity test has been performed. Current retains its reported sign.</p>
      </>:<p>{loadError?'Saved health readings are unavailable.':report?'No nearby health report is saved for this mower.':'Loading saved health readings…'}</p>}
      <div className="toolbar-actions"><NavLink to="/firmware" className="text-link">View reported board versions</NavLink>
        <NavLink to="/recovery" className="text-link">View start requirements</NavLink></div>
    </>}
  </section>
}
