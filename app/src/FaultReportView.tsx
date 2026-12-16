import {MapPin,RefreshCw} from 'lucide-react'
import {mowerClock} from './time'
import {useDisplay} from './preferenceContext'
import {faultName} from './recoveryPreview'
import type {Camera} from './mapGeometry'
import type {useFaultReports} from './useFaultReports'
import './fault-reports.css'
type Controller=ReturnType<typeof useFaultReports>
export function FaultReportLayer({faults:f,camera}:{faults:Controller;camera:Camera}){
 const size=f.data?.cell_size_mm??5000,max=Math.max(1,...f.cells.map(c=>c.count)),radius=Math.min(camera.width,camera.height)/140
 const selected=f.located.find(r=>r.id===f.selected)
 return <g className="fault-report-overlay" pointerEvents="none" aria-label="Reported fault locations">
  {f.showCells&&f.cells.map(cell=><rect key={cell.key} data-fault-cell={cell.key} data-report-count={cell.count} x={cell.x} y={cell.y} width={size} height={size} fill="#a16c2f" fillOpacity={.18+.52*Math.log1p(cell.count)/Math.log1p(max)} stroke="#a16c2f" strokeOpacity=".45" strokeWidth="1" vectorEffect="non-scaling-stroke"/>)}
  {f.showPoints&&f.located.map(r=><circle key={r.id} data-fault-point={r.id} cx={r.point![0]} cy={r.point![1]} r={radius*.6} fill="#a16930" stroke="white" strokeWidth="1" vectorEffect="non-scaling-stroke"/>)}
  {f.nativeReports.filter(r=>r.point).map(r=><circle key={r.id} data-native-fault={r.id} cx={r.point![0]} cy={r.point![1]} r={radius} fill="#b44b36" stroke="white" strokeWidth="1" vectorEffect="non-scaling-stroke"><title>Logged {r.category} fault {r.code}; received {r.last_received_at}</title></circle>)}
  {selected&&<circle cx={selected.point![0]} cy={selected.point![1]} r={radius*1.5} fill="none" stroke="#293f2d" strokeWidth="3" vectorEffect="non-scaling-stroke"/>}
 </g>
}
export function FaultReportPanel({faults:f,onLocate,onFit}:{faults:Controller;onLocate:(point:[number,number])=>void;onFit:()=>void}){
 const display=useDisplay(),data=f.data
 return <section className="fault-report-panel" aria-label="Mower-reported fault map"><div className="panel-heading"><div><span className="eyebrow">REPORTED MESSAGE LOCATIONS</span><h3>Fault-report heat map</h3><p>{data?`${data.archived_messages.toLocaleString()} saved messages · read ${display.date(data.messages_read_at)}`:'Loading saved fault reports…'}</p></div><div className="toolbar-actions"><button className="button secondary" disabled={f.busy} onClick={()=>void f.read()}><RefreshCw size={14}/>Refresh saved reports</button><button className="button secondary" disabled={f.busy} onClick={()=>void f.read(true)}>Refresh mower messages</button></div></div>
  {f.error&&<div className="notice error" role="alert">{f.error}</div>}
  {data?.status==='needs_registration'&&<div className="notice">Read nearby positions for this mower and map before drawing geographic reports. The installed coordinate frame has not been verified.</div>}
  {!!data?.native_reports?.length&&<><p>{data.native_reports.length} onboard fault episodes saved over Wi-Fi. Their dates are PC receipt dates; precise occurrence times are not established.</p>
    <details><summary>Onboard fault log ({f.nativeReports.length})</summary><ul>{f.nativeReports.map(r=><li key={r.id}>{faultName(r.code)} ({r.code}) · received {display.date(r.last_received_at)} · {r.point?<button className="button secondary" onClick={()=>onLocate(r.point!)}>Locate logged position</button>:'Reliable position unavailable'}</li>)}</ul></details></>}
  <div className="fault-category-filters">{data?.categories.map(category=><label key={category.id}><input type="checkbox" checked={f.categories.includes(category.id)} onChange={e=>f.setCategories(current=>e.target.checked?[...current,category.id]:current.filter(id=>id!==category.id))}/>{category.label} <small>{data.counts[category.id]??0}</small></label>)}</div>
  <div className="fault-date-filters"><label>Mower-clock date from<input aria-label="Fault reports from date" type="date" value={f.from} onChange={e=>f.setFrom(e.target.value)}/></label><label>Mower-clock date to<input aria-label="Fault reports to date" type="date" value={f.to} onChange={e=>f.setTo(e.target.value)}/></label><button className="button secondary" onClick={()=>{f.setFrom('');f.setTo('')}}>Clear fault dates</button></div>
  {f.invalidRange&&<div className="notice error" role="alert">Choose a from date no later than the to date.</div>}
  <div className="fault-display-options"><label><input type="checkbox" checked={f.showCells} onChange={e=>f.setShowCells(e.target.checked)}/>Show report density</label><label><input type="checkbox" checked={f.showPoints} onChange={e=>f.setShowPoints(e.target.checked)}/>Show individual reported GPS</label><button className="button secondary" disabled={!f.located.length} onClick={onFit}>Fit map & fault reports</button><a className="button secondary" href="/api/messages/archive/export" download>Export saved messages</a></div>
  {data&&<><p className="fault-source-note">{f.reports.length} selected reports · {f.located.length} with mapped GPS · {f.cells.length} cells of {display.distance(data.cell_size_mm/1000)}. {data.unclassified_reports} other message codes are outside these categories.{data.off_map_reports>0?` ${data.off_map_reports} reports are outside the exported map bounds.`:''}</p>
   <p className="small-note">{data.note} Collision-sensor faults are excluded from the chassis-collision category. These are manufacturer reports, not measured obstacle footprints.</p>
   {data.truncated&&<div className="notice">The map uses up to 2,000 saved reports. Dates filter that bounded set; the private message export contains the complete archive.</div>}
   <details className="fault-report-table"><summary>Inspect selected reports ({Math.min(f.reports.length,100)} shown)</summary><div className="table-scroll"><table><thead><tr><th>Mower clock</th><th>Code</th><th>Report type</th><th>Location</th></tr></thead><tbody>{f.reports.slice(0,100).map(r=><tr key={r.id}><td>{mowerClock(r.time,'message')}</td><td>{r.code}</td><td>{data.categories.find(c=>c.id===r.category)?.label}</td><td>{r.point&&data.status==='ready'?<button className="button secondary" onClick={()=>{f.setSelected(r.id);onLocate(r.point!)}}><MapPin size={12}/>Locate reported GPS</button>:r.location.replaceAll('_',' ')}</td></tr>)}</tbody></table></div></details>
  </>}
  <p className="small-note">Reported GPS has no fix timestamp or accuracy bound. Message times retain the mower's clock. Detour preview can use the selected trapped and chassis collision cells. The satellite search map tracks duration separately. Raw message exports include reported coordinates.</p>
 </section>
}
