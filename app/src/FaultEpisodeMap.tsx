import {MapPin,RefreshCw} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import {faultEpisodeOutcomes} from './useFaultEpisodeMap'
import type {FaultEpisode,FaultEpisodeCategory,Point,useFaultEpisodeMap} from './useFaultEpisodeMap'

const colors:Record<FaultEpisodeCategory,string> = {trapped:'#9e5a27',dock:'#704b91',collision:'#a33a38'}
const locations:Record<FaultEpisode['location_status'],string> = {
  needs_registration:'Map registration required',no_qualified_cell:'Qualified position unavailable',
  conflicting_positions:'Conflicting cells',stationary_during_report_span:'Stationary position',
}

type Controller = ReturnType<typeof useFaultEpisodeMap>

export function FaultEpisodeLayer({incidents}:{incidents:Controller}) {
  const size=incidents.data?.cell_size_mm??2000,color=colors[incidents.category]
  const max=Math.max(1,...[...incidents.cells.values()].map(cell=>cell.count))
  return <g aria-label="Observed fault episode cells" pointerEvents="none">
    {incidents.showCells&&[...incidents.cells].map(([key,cell])=><rect key={key} data-episode-cell={key} data-episode-count={cell.count}
      data-episode-category={incidents.category} x={cell.origin[0]} y={cell.origin[1]} width={size} height={size}
      fill={color} fillOpacity={.18+.44*Math.log1p(cell.count)/Math.log1p(max)} stroke={color} strokeWidth="1.5" vectorEffect="non-scaling-stroke"/>)}
  </g>
}

function FaultEpisodeTravel({incidents,onLocate}:{incidents:Controller;onLocate:(point:Point)=>void}) {
  const display=useDisplay(),{data,cells,travel,travelByCell}=incidents
  if (!data?.episodes.length) return null
  const rows=[...cells].sort(([,a],[,b])=>b.count-a.count)
  const sampled=rows.filter(([key])=>travelByCell.has(key)).length
  let message=''
  if (incidents.invalidRange) message='Choose a valid UTC date range to compare travel.'
  else if (!incidents.episodes.length) message='No episodes match the selected type and dates.'
  else if (incidents.busy) message='Reading saved travel for these dates…'
  else if (!rows.length) message='A qualified fault cell is needed to compare travel.'
  else if (!data.travel) message='Load the current companion backend to compare travel.'
  else if (!travel) message='Reading saved travel for these dates…'
  else if (travel.limit_reached) message='Too many travel cells. Narrow the UTC date range.'
  const half=data.cell_size_mm/2
  return <details className="fault-report-table">
    <summary>Compare sampled travel in fault cells</summary>
    {message ? <p role="status">{message}</p> : <>
      <p role="status">{sampled} of {rows.length} fault cells have qualifying movement samples.</p>
      <div className="table-scroll" role="region" aria-label="Sampled travel at fault cells" tabIndex={0}>
        <table><thead><tr><th>Fault cell</th><th>Episodes</th><th aria-label="Minimum sampled travel">Min. travel</th>
          <th aria-label="Paired readings">Pairs</th><th aria-label="Observed cell entries">Entries</th></tr></thead>
          <tbody>{rows.map(([key,cell])=>{
            const sample=travelByCell.get(key)
            const distance=sample ? (sample.distance_mm<100 ? `${sample.distance_mm} mm` : display.distance(sample.distance_mm/1000))
              : 'No qualifying sample'
            return <tr key={key}><td><button className="button secondary" aria-label={`Locate fault cell ${key}`}
              onClick={()=>onLocate([cell.origin[0]+half,cell.origin[1]+half])}><MapPin size={12}/>{key}</button></td>
              <td>{cell.count}</td><td>{distance}</td><td>{sample?.pair_count.toLocaleString()??'—'}</td>
              <td>{sample?.entry_count.toLocaleString()??'—'}</td></tr>
          })}</tbody></table>
      </div>
    </>}
    <p className="small-note">Distance is a lower bound from paired motion samples on the selected UTC dates. Travel and episodes are recorded separately. Unsampled travel and fault rates remain unknown.</p>
  </details>
}

export function FaultEpisodePanel({incidents,onLocate}:{incidents:Controller;onLocate:(point:Point)=>void}) {
  const display=useDisplay(),{data,episodes}=incidents
  return <section className="fault-report-panel" aria-label="Observed fault episodes">
    <div className="panel-heading"><div><span className="eyebrow">SAVED STATUS EPISODES</span><h3>Observed fault episodes</h3></div>
      <button className="button secondary" disabled={incidents.busy||incidents.invalidRange} onClick={()=>void incidents.read()}><RefreshCw size={14}/>Refresh saved episodes</button>
    </div>
    {incidents.error&&<p className="notice error" role="alert">{incidents.error}</p>}
    {!data&&!incidents.error&&<p role="status">Loading saved episodes…</p>}
    {data&&<>
      <div className="fault-date-filters">
        <label>Episode type<select value={incidents.category} onChange={event=>incidents.setCategory(event.target.value as FaultEpisodeCategory)}>
          {data.categories.map(category=><option key={category.id} value={category.id}>{category.label} ({incidents.inRange.filter(e=>e.category===category.id).length})</option>)}
        </select></label>
        <label>Episode first seen from (UTC)<input type="date" value={incidents.from} onChange={event=>incidents.setFrom(event.target.value)}/></label>
        <label>Episode first seen through (UTC)<input type="date" value={incidents.through} onChange={event=>incidents.setThrough(event.target.value)}/></label>
      </div>
      {incidents.invalidRange&&<p className="notice error" role="alert">Choose a start date no later than the end date.</p>}
      <div className="fault-display-options"><label><input type="checkbox" checked={incidents.showCells} onChange={event=>incidents.setShowCells(event.target.checked)}/>Show observed episode cells</label></div>
      <p role="status">{episodes.length} {episodes.length===1?'episode':'episodes'} · {incidents.positions.size} placed in {incidents.cells.size} {incidents.cells.size===1?'cell':'cells'} of {display.distance(data.cell_size_mm/1000)}.</p>
      {data.status==='needs_registration'&&episodes.length>0&&<p className="notice">Register the selected map to place qualified episode positions.</p>}
      {data.truncated&&<p className="notice">This view uses the 200 most recent saved fault episodes.</p>}
      <FaultEpisodeTravel incidents={incidents} onLocate={onLocate}/>
      {episodes.length>0&&<details className="fault-report-table"><summary>Inspect observed episodes ({episodes.length})</summary>
        <div className="table-scroll"><table><thead><tr><th>First seen</th><th>Error</th><th>Observed span</th><th>Outcome</th><th>Location</th></tr></thead>
          <tbody>{episodes.map(episode=>{
            const position=incidents.positions.get(episode.id)
            return <tr key={episode.id}><td>{display.date(episode.first_observed)}<br/><small>{episode.beginning==='transition_observed'?'Changed between reports':'Active when first seen'}</small></td>
              <td>{episode.code}</td><td>{episode.observed_span_seconds>0?`${episode.observed_span_seconds.toLocaleString()} s`:'One report'}</td>
              <td>{faultEpisodeOutcomes[episode.outcome]}{episode.closure_observed_at&&<><br/><small>Updated {display.date(episode.closure_observed_at)}</small></>}</td>
              <td>{position?<><button className="button secondary" onClick={()=>onLocate(position.point)}><MapPin size={12}/>Locate stationary position</button>
                <br/><small>{position.accuracy_mm} mm reported accuracy · {display.date(position.read_at,true)}</small></>:episode.position?'Refresh the position match':locations[episode.location_status]}</td>
            </tr>
          })}</tbody></table></div>
      </details>}
    </>}
    <p className="small-note">Each episode groups fresh cloud reports of the same fault. A map cell uses a stationary native reading within the reported span. Exact onset and impact location remain unknown. Radar avoidance needs a verified event source.</p>
  </section>
}
