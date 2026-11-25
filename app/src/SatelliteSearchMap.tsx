import {MapPin,RefreshCw} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import type {Camera} from './mapGeometry'
import type {SatelliteCellLayer,useSatelliteSearchMap} from './useSatelliteSearchMap'

type Controller = ReturnType<typeof useSatelliteSearchMap>
const locationLabel = {
  needs_registration:'Map registration required', no_recent_position:'No eligible recent position',
  unmatched_report_time:'Report time could not be matched', conflicting_positions:'Conflicting position readings',
  prior_position:'Prior position',
}
const outcomeLabel = {
  last_report_searching:'Last report was searching', search_state_cleared:'Fresh report cleared search status',
  observation_discontinuity:'Observation gap · outcome unknown',
}
const cellLayerLabel = {
  searches:'Show prior-position density', travel:'Show recorded travel cells', comparison:'Show matched search comparison cells',
}

export function SatelliteSearchLayer({searches,camera}:{searches:Controller;camera:Camera}) {
  const size = searches.data?.cell_size_mm??2000
  const max = Math.max(1,...[...searches.cells.values()].map(cell=>cell.count))
  const dot = Math.min(camera.width,camera.height)/280
  const selected = searches.located.find(position=>position.id===searches.selected)
  const comparison = searches.cellLayer==='comparison'
  const travel = searches.travelCells.filter(cell=>!comparison || cell.per100m!==null)
  const travelValue = (cell:Controller['travelCells'][number])=>comparison ? cell.per100m??0 : cell.distance_mm
  const travelMax = Math.max(1,...travel.map(travelValue))
  const travelColor = comparison?'#693d94':'#11766f'
  return <g pointerEvents="none" aria-label="Prior positions for prolonged satellite searches">
    {searches.showCells && searches.cellLayer==='searches' && [...searches.cells.entries()].map(([key,{origin,count}])=><rect key={key}
      data-satellite-cell={key} data-episode-count={count} x={origin[0]} y={origin[1]} width={size} height={size}
      fill="#3164b1" fillOpacity={.16+.45*count/max} stroke="#3164b1" strokeWidth="1" vectorEffect="non-scaling-stroke"/>)}
    {searches.showCells && searches.cellLayer!=='searches' && travel.map(cell=><rect key={cell.key}
      data-travel-cell={cell.key} data-distance-mm={cell.distance_mm} data-matched-searches={cell.matches}
      data-searches-per-100m={comparison?cell.per100m:undefined} x={cell.origin[0]} y={cell.origin[1]} width={size} height={size}
      fill={travelColor} fillOpacity={.16+.45*travelValue(cell)/travelMax} stroke={travelColor} strokeWidth="1" vectorEffect="non-scaling-stroke"/>)}
    {searches.located.filter(position=>searches.showPositions || position.id===searches.selected).map(position=><g key={position.id}
      data-satellite-position={position.id} transform={`translate(${position.point[0]} ${position.point[1]})`}>
      <circle data-position-accuracy r={position.accuracy_mm} fill="none" stroke="#204986" strokeWidth="1.5" vectorEffect="non-scaling-stroke"/>
      <circle r={dot} fill="#204986" stroke="white" strokeWidth="1" vectorEffect="non-scaling-stroke"/>
    </g>)}
    {selected && <circle cx={selected.point[0]} cy={selected.point[1]} r={Math.max(dot*2.4,selected.accuracy_mm)}
      fill="none" stroke="#183f70" strokeWidth="2" strokeDasharray="4 3" vectorEffect="non-scaling-stroke"/>}
  </g>
}

function TravelComparison({searches,onLocate}:{searches:Controller;onLocate:(point:[number,number])=>void}) {
  const display = useDisplay()
  const {data,travelCells} = searches
  if (!data) return null
  const comparison = searches.cellLayer==='comparison'
  const rows = [...travelCells].sort((a,b)=>(comparison ? (b.per100m??-1)-(a.per100m??-1) : 0) || b.distance_mm-a.distance_mm)
  const distance = (mm:number)=>mm<100?`${mm} mm`:display.distance(mm/1000)
  const size = data.cell_size_mm
  let emptyMessage = ''
  if (!data.travel) emptyMessage = 'Load the current companion backend to view recorded travel.'
  else if (data.status==='needs_registration') emptyMessage = 'Register this EPOS map to compare travel by cell.'
  else if (!searches.invalidRange) {
    if (!searches.travelReady) emptyMessage = 'Reading travel for the selected dates…'
    else if (data.travel.limit_reached) emptyMessage = 'Too many travel cells for this view. Narrow the date range.'
    else if (!rows.length) emptyMessage = 'No paired movement readings qualify in the selected dates.'
  }
  return <section aria-label="Recorded travel comparison">
    <h4>Recorded travel and matched searches</h4>
    {emptyMessage && <p>{emptyMessage}</p>}
    {rows.length>0 && <>
      <p role="status">{distance(rows.reduce((sum,cell)=>sum+cell.distance_mm,0))} estimated minimum travel · {rows.length} cells · {rows.reduce((sum,cell)=>sum+cell.matches,0)} matched searches.</p>
      {data.truncated && <p>The search archive is incomplete for this view. The per-distance comparison is unavailable.</p>}
      <details className="fault-report-table"><summary>Compare recorded travel cells ({rows.length})</summary>
        <div className="table-scroll"><table><thead><tr><th>Cell</th><th>Minimum travel</th><th>Paired readings</th>
          <th>Observed entries</th><th>Matched / mapped searches</th><th>Matches per 100 m</th></tr></thead><tbody>
          {rows.slice(0,100).map(cell=><tr key={cell.key}><td><button className="button secondary"
            onClick={()=>onLocate([cell.origin[0]+size/2,cell.origin[1]+size/2])}><MapPin size={13}/>Locate cell {cell.key}</button></td>
            <td>{distance(cell.distance_mm)}</td><td>{cell.pair_count}</td><td>{cell.entry_count}</td>
            <td>{cell.matches} / {cell.searches}</td><td>{cell.per100m===null?'Unavailable':cell.per100m>0 && cell.per100m<.1?'<0.1':cell.per100m.toFixed(1)}</td>
          </tr>)}
        </tbody></table></div>
        {rows.length>100 && <p>The table shows the first 100 cells. The map shows all selected cells.</p>}
      </details>
    </>}
    <p className="small-note">Travel uses two reliable positions in one short sample with measured motion. A match uses the same paired reading that supplied the search’s prior position. The comparison describes the selected recordings. Missing travel and unobserved searches remain unknown.</p>
  </section>
}

export function SatelliteSearchPanel({searches,onLocate}:{searches:Controller;onLocate:(point:[number,number])=>void}) {
  const display = useDisplay()
  const {data,episodes} = searches
  const count = [...searches.cells.values()].reduce((sum,cell)=>sum+cell.count,0)
  const cellCount = searches.cells.size
  const positions = new Map(searches.located.map(position=>[position.id,position]))
  return <section className="fault-report-panel" aria-label="Satellite search map">
    <div className="panel-heading"><div><span className="eyebrow">SAVED SEARCH EPISODES</span><h3>Satellite search map</h3></div>
      <button className="button secondary" disabled={searches.busy||searches.invalidRange} onClick={()=>void searches.read()}><RefreshCw size={14}/>Refresh saved searches</button>
    </div>
    {searches.error && <p className="notice error" role="alert">{searches.error}</p>}
    {!data && !searches.error && <p role="status">Loading saved searches…</p>}
    {data?.status==='needs_registration' && <p className="notice">Read nearby positions to register this map before placing prior positions.</p>}
    <div className="fault-date-filters">
      <label>First observed from (UTC)<input type="date" value={searches.from} onChange={e=>searches.setFrom(e.target.value)}/></label>
      <label>First observed through (UTC)<input type="date" value={searches.to} onChange={e=>searches.setTo(e.target.value)}/></label>
    </div>
    {searches.invalidRange && <p className="notice error" role="alert">Choose a start date no later than the end date.</p>}
    <div className="fault-display-options">
      <label>Cell layer<select value={searches.cellLayer} onChange={e=>searches.setCellLayer(e.target.value as SatelliteCellLayer)}>
        <option value="searches">Search counts</option><option value="travel">Recorded travel</option><option value="comparison">Matched searches per 100 m</option>
      </select></label>
      <label><input type="checkbox" checked={searches.showCells} onChange={e=>searches.setShowCells(e.target.checked)}/>{cellLayerLabel[searches.cellLayer]}</label>
      <label><input type="checkbox" checked={searches.showPositions} onChange={e=>searches.setShowPositions(e.target.checked)}/>Show prior positions and accuracy rings</label>
    </div>
    {data && <>
      <p role="status">{episodes.length} selected searches · {positions.size} with prior positions · {count} counted in {cellCount} {cellCount===1?'cell':'cells'} of {display.distance(data.cell_size_mm/1000)}.</p>
      <p className="small-note">Positions were read up to {data.max_read_age_seconds} seconds before the first search report, with reported accuracy of {data.max_accuracy_mm} mm or better. A position counts in a cell only if its accuracy ring fits entirely inside it.</p>
      <p className="small-note">The map shows where the mower was previously read. Movement after that reading and the exact outage location are unknown.</p>
      {data.truncated && <p className="notice">This view uses the 200 most recent saved search episodes.</p>}
      {episodes.length>0 && <details className="fault-report-table"><summary>Inspect selected searches ({episodes.length})</summary>
        <div className="table-scroll"><table><thead><tr><th>First observed</th><th>Report span</th><th>Outcome</th><th>Prior position</th></tr></thead>
          <tbody>{episodes.map(episode=>{
            const position = positions.get(episode.id)
            const span = episode.duration_seconds===null ? null : Math.floor(episode.duration_seconds)
            return <tr key={episode.id}>
              <td>{display.date(episode.first_observed)}</td><td>{span===null?'Unknown':`${Math.floor(span/60)} min ${span%60} sec`}</td>
              <td>{episode.outcome?outcomeLabel[episode.outcome]:'Saved alert only'}</td>
              <td>{position?<><button className="button secondary" onClick={()=>{searches.setSelected(episode.id);onLocate(position.point)}}><MapPin size={13}/>Locate prior position</button>
                <div>{position.age_seconds.toFixed(1)} s before first report · {position.accuracy_mm} mm reported accuracy{position.cell_origin?'':' · accuracy ring spans cells'}</div>
                <small>{position.source==='native_capture'?'Saved sensor capture':'Saved nearby position'} · {display.date(position.read_at)}</small></>
                : searches.busy?'Refreshing…':locationLabel[episode.location_status]}</td>
            </tr>
          })}</tbody>
        </table></div></details>}
    </>}
    <TravelComparison searches={searches} onLocate={onLocate}/>
  </section>
}
