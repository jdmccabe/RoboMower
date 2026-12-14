import {BatteryMedium,ArrowRight} from 'lucide-react'
import {NavLink,useLocation} from 'react-router-dom'
import {CommandPanel} from './CommandPanel'
import type {Action} from './CommandPanel'
import {LawnMap} from './LawnMap'
import {SiteMapView} from './SiteMapView'
import {MapRevisions} from './MapRevisions'
import {AreaSettings} from './MowerSettings'
import {AttentionCard,JobSummary} from './OverviewDetails'
import type {Workspace} from './types'

const title=(value:string|null|undefined)=>value?value.toLowerCase().replaceAll('_',' ').replace(/^./,c=>c.toUpperCase()):'Not reported'

export function Overview({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const s=w.snapshot,demo=w.mode==='demo',location=useLocation(),params=new URLSearchParams(location.search)
  return <>
    {!!s.status.error_code&&<AttentionCard workspace={w} act={act} busy={busy}/>}
    <div className="overview-grid">
      {demo?<section className="panel dashboard-map example-overview-map"><div className="panel-heading"><h3>Example lawn</h3></div>
        <LawnMap/><p className="small-note">Synthetic map. Connect your mower to load its objects and saved layers.</p>
      </section>:<SiteMapView key={`${s.mower.id}:${location.search}`} snapshot={s} dashboard workspace={w} act={act} busy={busy}
        phone={w.access_role==='phone'} initialLayer={params.get('layer')??undefined} initialToolsOpen={params.get('tools')==='map'}
        extraTools={<><AreaSettings workspace={w} act={act} busy={busy} showEnableControl={false}/><MapRevisions mowerId={s.mower.id}/></>}/>}
      <section className="panel mower-card" aria-label="Selected mower">
        <div className="panel-heading"><span className="eyebrow">Selected mower</span>
          <span className={`badge${!demo&&s.connected?' ready':''}`}>{demo?'Demo':s.connected===true?'Cloud online':s.connected===false?'Cloud offline':'Unknown'}</span>
        </div>
        <h2>{s.mower.name}</h2><p>{s.mower.model}</p>
        <dl className="selected-mower-state"><dt>Activity</dt><dd>{title(s.status.activity)}</dd>
          <dt>State</dt><dd>{title(s.status.state)}</dd>
          <dt>Reported area</dt><dd>{s.work_areas.find(a=>a.workAreaId===s.status.work_area_id)?.name??'Not reported'}</dd></dl>
        <div className="battery-row"><BatteryMedium size={19}/><span>Battery</span><strong>{s.battery_percent===null?'Unknown':`${s.battery_percent}%`}</strong></div>
        <div className="battery-track"><i style={{width:`${s.battery_percent??0}%`}}/></div>
        <CommandPanel workspace={w} act={act} busy={busy}/>
        <details className="selected-mower-job"><summary>Current job &amp; next start</summary><JobSummary workspace={w}/></details>
        <div className="selected-mower-links"><NavLink className="text-link" to="/recovery">Start requirements &amp; recovery <ArrowRight size={14}/></NavLink>
          <NavLink className="text-link" to="/history">History &amp; diagnostics <ArrowRight size={14}/></NavLink></div>
      </section>
    </div>
  </>
}
