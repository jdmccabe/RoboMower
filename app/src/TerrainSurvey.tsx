import {useId,useState} from 'react'
import {RefreshCw} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import type {useTerrainSurvey} from './useTerrainSurvey'

const fields = [
  ['level_capture_id','Level surface'],
  ['incline_capture_id','Measured incline'],
  ['check_capture_id','Same incline, different heading'],
] as const

type Controller = ReturnType<typeof useTerrainSurvey>
const confidenceColors={single:'#98c6dd',repeated:'#147f9e',cross_heading:'#06445f',estimated:'#d49621'}
const slopeColor=(degrees:number)=>`hsl(${115-95*Math.min(degrees/20,1)} 61% 42%)`

export function TerrainLayer({survey}:{survey:Controller}) {
  const {data} = survey
  if (!survey.visible || !data) return null
  const size=data.cell_size_mm,shaft=size*.28,wing=size*.14
  const logged=data.historical_tilt
  const screened=survey.surveyMode==='raw'?undefined:logged?.survey
  const confidence=survey.surveyMode==='confidence'
  const paths=(points:number[][])=>points.map(([x,y])=>`M${x} ${y}h${size}v${size}h-${size}Z`).join('')
  return <g pointerEvents="none">
    {survey.showCells && survey.showHistoricalCells && screened && <g aria-label="Screened onboard survey">
      {confidence && <>
        <path data-survey="missing" d={paths(screened.gaps)} fill="#899698" fillOpacity=".23"/>
        <path data-survey="motion" d={paths(screened.unscreened)} fill="#606672" fillOpacity=".65"/>
      </>}
      <path data-survey="conflict" d={paths(screened.conflicts)} fill="#8845ad" fillOpacity=".8"/>
      {screened.cells.map(cell=>{
        const estimated=cell.quality==='estimated'
        if(estimated&&!survey.showEstimates)return null
        const color=confidence?confidenceColors[cell.quality]:slopeColor(cell.slope_deg)
        return <rect key={`${cell.x_mm}:${cell.y_mm}`} data-logged-tilt-cell={cell.quality}
          x={cell.x_mm} y={cell.y_mm} width={size} height={size} fill={color}
          fillOpacity={confidence ? .87 : estimated ? .25 : cell.quality==='single' ? .55 : .85}
          stroke={estimated?'#976307':'none'} strokeDasharray="3 2" vectorEffect="non-scaling-stroke">
          <title>{cell.slope_deg}° · {cell.quality.replace('_',' ')} · {cell.observations} direct readings</title>
        </rect>
      })}
    </g>}
    {survey.showCells && survey.showHistoricalCells && !screened && logged?.status==='ready' && <g aria-label="Historical onboard reported tilt cells">
      {logged.cells.map(cell=>{
        const slope=cell.slope_deg
        const color=slope===null?'#76538c':`hsl(${275-220*Math.min(slope/25,1)} 55% 46%)`
        return <rect key={`logged:${cell.x_mm}:${cell.y_mm}`} data-logged-tilt-cell={cell.quality}
          x={cell.x_mm} y={cell.y_mm} width={size} height={size} fill={color}
          stroke={color} strokeDasharray={slope===null?'4 3':undefined}
          fillOpacity={cell.quality==='repeated' ? 0.38 : 0.23} vectorEffect="non-scaling-stroke">
          <title>{slope===null?'Conflicting logged incline readings':`${slope}° historical mower-reported incline`} · {cell.observations} samples · not calibrated</title>
        </rect>
      })}
    </g>}
    {survey.showCells && !confidence && <g aria-label="Measured terrain cells">
    {data.cells.map(cell => {
      const slope = cell.slope_deg
      const color = slope===null ? '#9c5743' : `hsl(${115-95*Math.min(slope/20,1)} 61% 42%)`
      const x=cell.x_mm+size/2,y=cell.y_mm+size/2,tip=y+shaft
      const downhill=data.direction_ready ? cell.downhill : null
      return <g key={`${cell.x_mm}:${cell.y_mm}`}>
        <rect data-terrain-cell={cell.quality} x={cell.x_mm} y={cell.y_mm} width={size} height={size}
          fill={slope===null ? 'none' : color} stroke={color} strokeDasharray={slope===null ? '4 3' : undefined}
          fillOpacity={cell.quality==='cross_heading' ? .75 : cell.quality==='repeated' ? .55 : .35}
          vectorEffect="non-scaling-stroke">
          <title>{slope===null ? 'Conflicting slope readings' : `${slope}° estimated slope`} · {cell.observations} captures</title>
        </rect>
        {downhill && <path data-terrain-downhill={downhill.bearing_deg}
          d={`M ${x} ${y-shaft} V ${tip} M ${x-wing} ${tip-wing} L ${x} ${tip} L ${x+wing} ${tip-wing}`}
          transform={`rotate(${-downhill.bearing_deg} ${x} ${y})`} stroke="#243627" fill="none" strokeWidth="1.5"
          strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke">
          <title>Downhill {downhill.bearing_deg}° from north · {downhill.observations} captures · {downhill.spread_deg}° observed spread</title>
        </path>}
      </g>
    })}
    </g>}
  </g>
}

export function TerrainPanel({survey,allowCalibration=true}:{survey:Controller;allowCalibration?:boolean}) {
  const display = useDisplay()
  const fieldId = useId()
  const {data,error,busy,read} = survey
  const [chosen,setChosen] = useState({level_capture_id:'',incline_capture_id:'',check_capture_id:''})
  const [degrees,setDegrees] = useState('')
  const [bearing,setBearing] = useState('')
  const valid = Object.values(chosen).every(id=>data?.candidates.some(candidate=>candidate.id===id)) &&
    new Set(Object.values(chosen)).size===3 && Number(degrees)>=3 && Number(degrees)<=25 &&
    (bearing==='' || Number(bearing)>=0 && Number(bearing)<360)
  const good = data?.cells.filter(cell=>cell.slope_deg!==null).length ?? 0
  const conflicting = (data?.cells.length ?? 0)-good
  const directional=data?.cells.filter(cell=>cell.downhill).length??0
  const direction=data?.calibration?.direction
  const grid=data?.historical_tilt?.survey
  return <section className="native-sensor-panel" aria-label="Stationary terrain survey">
    <div className="panel-heading"><div><span className="eyebrow">STATIONARY TERRAIN SURVEY</span>
      <h3>Steepness map</h3><p>Measured slope estimates in one-metre cells on the EPOS map.</p>
    </div><button className="button secondary" disabled={busy} onClick={()=>void read()}>
      <RefreshCw size={14}/>Refresh terrain
    </button></div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {data?.status==='needs_calibration' && <p>Save a slope calibration to begin mapping.</p>}
    {data?.status==='needs_registration' && <p>Read nearby installation positions to match the current EPOS map.</p>}
    {data?.status==='ready' && !survey.visible && <p role="status">{busy ? 'Reading saved terrain…' : 'Refresh terrain for the current map registration.'}</p>}
    {survey.visible && <>
      <label><input type="checkbox" checked={survey.showCells} onChange={e=>survey.setShowCells(e.target.checked)}/>Show terrain layer</label>
      <p>{good} measured {good===1 ? 'cell' : 'cells'}{conflicting>0 && ` · ${conflicting} with conflicting readings`}.
        {good===0 ? ' Capture stopped samples at survey points with a reliable position.' : ' Green is gentler, orange is steeper. Darker cells have repeat observations.'}</p>
      {data?.direction_ready && <p>{directional} {directional===1?'cell':'cells'} with agreeing downhill readings. Arrows point downhill.</p>}
      {direction && !data?.direction_ready && <p>Calibrate downhill direction again for this EPOS origin.</p>}
      {data?.historical_tilt?.status==='ready' && <>
        <label><input type="checkbox" checked={survey.showHistoricalCells}
          onChange={e=>survey.setShowHistoricalCells(e.target.checked)}/>Show historical onboard tilt</label>
        {grid && survey.showHistoricalCells && <>
          <label>Survey view<select value={survey.surveyMode} onChange={e=>survey.setSurveyMode(e.target.value as Controller['surveyMode'])}>
            <option value="screened">Steady travel · incline</option>
            <option value="confidence">Confidence and gaps</option>
            <option value="raw">All position-qualified readings</option>
          </select></label>
          {survey.surveyMode!=='raw' && <>
            <p><strong>{grid.measured} measured</strong> · {grid.estimated} estimated · {grid.conflicting} conflicting · {grid.unsteady} without steady travel · {grid.gaps.length} missing</p>
            <label><input type="checkbox" checked={survey.showEstimates} onChange={e=>survey.setShowEstimates(e.target.checked)}/>Show estimates between agreeing neighbours</label>
            <p>{survey.surveyMode==='confidence'?'Blue darkens from single to repeated to cross-heading readings. Grey marks gaps, dark grey marks uncertain motion. Gold marks estimates.':'Green is gentler, orange is steeper. Dashed outlines mark estimates.'} Purple marks conflicting readings.</p>
            <p className="small-note">Speed, travel distance and heading changes screen for steady travel. Confidence describes repeatability. Estimates never count as measurements.</p>
            <details><summary>Survey coverage by work area</summary>
              {grid.areas.map((a,i)=><p key={i}><strong>{a.label}</strong> · {a.measured} of {a.total} measured · {a.missing} without direct samples</p>)}
              <p className="small-note">Areas can overlap. Counts include disabled areas and exclude stay-out zones.</p>
            </details>
          </>}
        </>}
        <p>Saved onboard logs cover {data.historical_tilt.coverage.covered_cells} of {data.historical_tilt.coverage.map_cells} one-metre work-area cells
          ({data.historical_tilt.coverage.percent}%) from {data.historical_tilt.samples_used} position-qualified samples.</p>
        <p className="small-note">{data.historical_tilt.note} {data.historical_tilt.time_note}</p>
      </>}
    </>}
    {data?.calibration && <p className="small-note">Saved reference {data.calibration.reference_deg}° · second-heading error {data.calibration.check_error_deg}°.</p>}
    {direction && <p className="small-note">Saved downhill bearing {direction.reference_bearing_deg}° from north · quarter-turn disagreement {direction.check_error_deg}°.</p>}
    {allowCalibration&&<details><summary>{data?.calibration ? 'Replace calibration' : 'Set up calibration'}</summary>
      <p>Use the nearby sensor button to save stopped captures on level ground and on a measured incline.
        Capture the same incline again with the mower facing a different direction.</p>
      <p id={fieldId+'bearing-help'} className="small-note">For downhill direction, measure the bearing of steepest descent clockwise from true north.
        Face directly downhill for the incline capture. Turn a quarter-turn left on the same slope for the check capture, with downhill on the mower’s right.
        Leave the bearing blank to calibrate steepness alone.</p>
      <form className="native-sensor-grid sensor-calibration" onSubmit={e=>{
        e.preventDefault()
        if (valid) void read({...chosen,reference_deg:Number(degrees),expected_revision:data?.calibration?.revision??null,
          ...(bearing!=='' && {downhill_bearing_deg:Number(bearing)})})
      }}>
        {fields.map(([key,label])=><div key={key}><label htmlFor={fieldId+key}>{label}</label>
          <select id={fieldId+key} value={chosen[key]} disabled={busy} onChange={e=>setChosen(old=>({...old,[key]:e.target.value}))}>
            <option value="">Choose a saved capture</option>
            {data?.candidates.map(candidate=><option key={candidate.id} value={candidate.id}>
              {display.date(candidate.observed_at)} · roll {candidate.roll_deg}° · pitch {candidate.pitch_deg}°
            </option>)}
          </select>
        </div>)}
        <div><label htmlFor={fieldId+'angle'}>Measured incline (degrees)</label>
          <input id={fieldId+'angle'} type="number" min="3" max="25" step="0.1" value={degrees}
            disabled={busy} required onChange={e=>setDegrees(e.target.value)}/></div>
        <div><label htmlFor={fieldId+'bearing'}>Downhill bearing (degrees clockwise from north)</label>
          <input id={fieldId+'bearing'} aria-describedby={fieldId+'bearing-help'} type="number" min="0" max="359.9" step="0.1"
            value={bearing} disabled={busy} onChange={e=>setBearing(e.target.value)}/></div>
        <button className="button secondary" type="submit" disabled={busy||!valid}>Save calibration</button>
      </form>
    </details>}
    <p className="small-note">Cells use stopped captures taken after the calibration references. Blank ground is unknown.
      Direction estimates need physical checks on the lawn before use in routing.</p>
  </section>
}
