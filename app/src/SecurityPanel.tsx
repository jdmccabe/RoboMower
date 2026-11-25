import {RefreshCw} from 'lucide-react'
import {useNearbyReport} from './useNearbyReport'
import {useDisplay} from './preferenceContext'
import type {Workspace} from './types'

type Report={status:'not_connected'}|{status:'needs_read';mower_id:string}|{
  status:'ready';mower_id:string;main_version:string;freshness:'recent'|'stale'|'clock_mismatch';fresh_for_ms:number;
  capture:{started_at:string;finished_at:string;sha256:string};clock_timezone:'unverified';
  rows:{id:string;group:string;label:string;value:string|number|boolean|null;units:string;display:string;
    raw_value:string|number|boolean|null;raw_units:string;
    availability:'reported'|'unavailable'|'out_of_range'|'unknown_code';read_at:string|null}[]
}
const freshness={recent:'Recent read',stale:'Last saved read',clock_mismatch:'PC capture clock mismatch'}
const groups=['Theft protection','Alarm status','GeoFence','Mower identity and clock']

export default function SecurityPanel({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay(),{report,loadError,readError,busy,read}=useNearbyReport<Report>(w,'native-security')
  const sample=report?.status==='ready'?report:null,nearby=w.nearby_security
  return <section className="panel health-panel" aria-label="Mower security and clock">
    <div className="panel-heading"><h3>Mower security and clock</h3>
      {sample&&<span className={`badge ${sample.freshness==='recent'?'ready':'planned'}`}>{freshness[sample.freshness]}</span>}
    </div>
    {w.mode!=='live'?<p>Connect your mower account to inspect its saved security settings.</p>:<>
      {w.access_role==='phone'?<p className="small-note">Read a new sample from the PC.</p>:<div className="toolbar-actions">
        <button className="button secondary" type="button" disabled={busy||!nearby?.configured||nearby.busy} onClick={()=>void read()}>
          <RefreshCw size={15} className={busy?'map-loading-icon':''}/>{busy?'Reading nearby…':'Read nearby security'}
        </button>
        <p className="small-note">{nearby?.configured?'Keep the mower awake and within Bluetooth range.':'Configure the nearby Bluetooth reader on this PC.'}</p>
      </div>}
      {loadError&&<p className="notice error" role="alert">{loadError}</p>}
      {readError&&<p className="notice error" role="alert">{readError}</p>}
      {sample?<>
        <p className="small-note">Read window {display.date(sample.capture.started_at)} – {display.date(sample.capture.finished_at)} · {sample.main_version}</p>
        <div className="health-groups">{groups.map(group=><div key={group}>
          <h4>{group}</h4><dl className="definition-list">
            {sample.rows.filter(row=>row.group===group).map(row=><div className="definition-pair" key={row.id}>
              <dt>{row.label}</dt><dd className={row.availability==='out_of_range'?'health-out-of-range':''}
                title={`${row.read_at??'No successful read'}${row.raw_value===null?'':` · Native value: ${String(row.raw_value)}${row.raw_units?' '+row.raw_units:''}`}`}>
                {row.display}
              </dd>
            </div>)}
          </dl>
        </div>)}</div>
        <p className="small-note">“Require PIN after STOP” describes that preference only. Other PIN prompts can have separate causes. GeoFence state and status are distinct firmware fields; reported coordinates do not confirm a configured center.</p>
        <p className="small-note">The mower clock shows its literal reported calendar fields. Its timezone is unverified; PC read times above use your display preference. Security changes are not available here yet.</p>
      </>:<p>{loadError?'Saved security readings are unavailable.':report?'No nearby security report is saved for this mower.':'Loading saved security readings…'}</p>}
    </>}
  </section>
}
