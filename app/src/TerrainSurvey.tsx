import {useId,useState} from 'react'
import {RefreshCw} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import type {useTerrainSurvey} from './useTerrainSurvey'
import {TerrainTile} from './TerrainTile'

const fields = [
  ['level_capture_id','Level surface'],
  ['incline_capture_id','Measured incline'],
  ['check_capture_id','Same incline, different heading'],
] as const

type Controller = ReturnType<typeof useTerrainSurvey>
const confidenceColors={single:'#98c6dd',repeated:'#147f9e',cross_heading:'#06445f',estimated:'#d49621'}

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
      <path data-survey="conflict" d={paths(screened.conflicts)} fill={confidence?'#8845ad':'#aeb4b8'} fillOpacity=".8"/>
      {!confidence&&survey.showEstimates&&screened.supplement?.map(cell=>
        <TerrainTile key={`extra:${cell.x_mm}:${cell.y_mm}`} cell={cell} size={size}
          kind="logged" estimated bearing={cell.downhill?.bearing_deg??null}/>)}
      {screened.cells.map(cell=>{
        const estimated=cell.quality==='estimated'
        if(estimated&&!survey.showEstimates)return null
        if(!confidence)return <TerrainTile key={`${cell.x_mm}:${cell.y_mm}`} cell={cell} size={size}
          kind="logged" estimated={estimated} bearing={cell.downhill?.bearing_deg??null}/>
        const color=confidenceColors[cell.quality]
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
        return <TerrainTile key={`logged:${cell.x_mm}:${cell.y_mm}`} cell={cell} size={size}
          kind="logged" bearing={cell.downhill?.bearing_deg??null}/>
      })}
    </g>}
    {survey.showCells && !confidence && <g aria-label="Measured terrain cells">
    {data.cells.map(cell => {
      const x=cell.x_mm+size/2,y=cell.y_mm+size/2,tip=y+shaft
      const downhill=data.direction_ready ? cell.downhill : null
      return <g key={`${cell.x_mm}:${cell.y_mm}`}>
        <TerrainTile cell={cell} size={size} kind="measured" bearing={downhill?.bearing_deg??null}/>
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

export function TerrainPanel({survey,allowCalibration=true,onShowSensors}:{survey:Controller;allowCalibration?:boolean;onShowSensors?:()=>void}) {
  const display = useDisplay()
  const fieldId = useId()
  const {data,error,busy,read} = survey
  const [chosen,setChosen] = useState({level_capture_id:'',incline_capture_id:'',check_capture_id:''})
  const [degrees,setDegrees] = useState('')
  const [bearing,setBearing] = useState('')
  const [nativeHeading,setNativeHeading]=useState(false)
  const valid = Object.values(chosen).every(id=>data?.candidates.some(candidate=>candidate.id===id)) &&
    new Set(Object.values(chosen)).size===3 && Number(degrees)>=3 && Number(degrees)<=25 &&
    (bearing==='' || Number(bearing)>=0 && Number(bearing)<360)
  const good = data?.cells.filter(cell=>cell.slope_deg!==null).length ?? 0
  const conflicting = (data?.cells.length ?? 0)-good
  const directional=data?.cells.filter(cell=>cell.downhill).length??0
  const direction=data?.calibration?.direction
  const grid=data?.historical_tilt?.survey
  return <section className="native-sensor-panel" aria-label="Terrain survey">
    <div className="panel-heading"><div><span className="eyebrow">TERRAIN MAP</span>
      <h3>Steepness map</h3><p>One-metre cells from saved mower slope readings.</p>
    </div><button className="button secondary" disabled={busy} onClick={()=>void read()}>
      <RefreshCw size={14}/>Refresh terrain
    </button></div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {!data?.calibration && <p>No app calibration is required. The map uses the mower’s reported incline automatically.</p>}
    {data?.status==='needs_calibration' && <p>Refresh terrain to use the mower-reported slope view.</p>}
    {data?.status==='needs_registration' && <p>Read nearby installation positions to match the current EPOS map.</p>}
    {data?.status==='ready' && !survey.visible && <p role="status">{busy ? 'Reading saved terrain…' : 'Refresh terrain for the current map registration.'}</p>}
    {survey.visible && <>
      <label><input type="checkbox" checked={survey.showCells} onChange={e=>survey.setShowCells(e.target.checked)}/>Show terrain layer</label>
      <p>{good} measured {good===1 ? 'cell' : 'cells'}{conflicting>0 && ` · ${conflicting} with conflicting readings`}.
        {good===0 ? data?.capture_count===0 ? ' No usable terrain samples are saved yet.' : ' No saved readings meet this map’s position and slope checks.' : ' White marks the high side. Greater contrast means steeper terrain.'}</p>
      <p>Grayscale incline: 0° is white; at the 45° display maximum the low side is black. Directions are estimates from the saved reference and headings. Dashed uniform-gray tiles have no qualified downhill direction.</p>
      {data?.direction_ready && <p>{directional} {directional===1?'cell':'cells'} with agreeing downhill readings. Arrows point downhill.</p>}
      {direction && !data?.direction_ready && <p>Calibrate downhill direction again for this EPOS origin.</p>}
      {data?.historical_tilt?.status==='ready' && <>
        <label><input type="checkbox" checked={survey.showHistoricalCells}
          onChange={e=>survey.setShowHistoricalCells(e.target.checked)}/>Show historical onboard tilt</label>
        {grid && survey.showHistoricalCells && <>
          <label>Survey view<select value={survey.surveyMode} onChange={e=>survey.setSurveyMode(e.target.value as Controller['surveyMode'])}>
            <option value="screened">Incline and survey estimates</option>
            <option value="confidence">Confidence and gaps</option>
            <option value="raw">All position-qualified readings</option>
          </select></label>
          {survey.surveyMode!=='raw' && <>
            <p><strong>{grid.measured} measured</strong> · {grid.estimated} estimated · {grid.conflicting} conflicting · {grid.unsteady} without steady travel · {grid.gaps.length} gaps before track estimates</p>
            <label><input type="checkbox" checked={survey.showEstimates} onChange={e=>survey.setShowEstimates(e.target.checked)}/>Show estimates and provisional readings</label>
            {survey.surveyMode==='screened'&&survey.showEstimates&&!!grid.supplement?.length&&<p>
              {grid.supplement.filter(c=>c.quality==='provisional').length} tiles without steady travel · {grid.supplement.filter(c=>c.quality==='consensus').length} with a majority of agreeing readings · {grid.supplement.filter(c=>c.quality==='track').length} estimated along short tracks. Turn and acceleration can distort tilt.
            </p>}
            <p>{survey.surveyMode==='confidence'?'Blue darkens from single to repeated to cross-heading readings. Grey marks gaps, dark grey marks uncertain motion. Gold marks estimates. Purple marks conflicting readings.':'White-to-dark gradients point downhill where direction is available. Uniform gray means direction is unknown or conflicting; dashed outlines also mark estimates.'}</p>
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
    {onShowSensors&&<button type="button" className="button secondary" onClick={onShowSensors}>Open sensor recording</button>}
    {data?.calibration && <p className="small-note">Saved reference {data.calibration.reference_deg}° · second-heading error {data.calibration.check_error_deg}°.</p>}
    {direction && <p className="small-note">Saved downhill bearing {direction.reference_bearing_deg}° from north · quarter-turn disagreement {direction.check_error_deg}°.</p>}
    {allowCalibration&&<details><summary>{data?.calibration ? 'Replace calibration' : 'Optional reference calibration'}</summary>
      <p>Use the nearby sensor button to save stopped captures on level ground and on a measured incline.
        Capture the same incline again with the mower facing a different direction.</p>
      <p id={fieldId+'bearing-help'} className="small-note">For downhill direction, measure the bearing of steepest descent clockwise from true north.
        Face directly downhill for the incline capture. Turn a quarter-turn left on the same slope for the check capture, with downhill on the mower’s right.
        Leave the bearing blank and native heading unchecked to calibrate steepness alone.</p>
      <label><input type="checkbox" checked={nativeHeading} onChange={e=>{setNativeHeading(e.target.checked);if(e.target.checked)setBearing('')}}/>
        Use native heading: incline capture faces downhill; check capture is a quarter-turn left, with downhill on the right.</label>
      <p className="small-note">This derives an estimated bearing from the saved headings and checks their coordinate convention against observed cutter positions. Incorrect reference placement can reverse the result.</p>
      <form className="native-sensor-grid sensor-calibration" onSubmit={e=>{
        e.preventDefault()
        if (valid) void read({...chosen,reference_deg:Number(degrees),expected_revision:data?.calibration?.revision??null,
          native_heading_reference:nativeHeading,...(bearing!=='' && {downhill_bearing_deg:Number(bearing)})})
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
            value={bearing} disabled={busy||nativeHeading} onChange={e=>setBearing(e.target.value)}/></div>
        <button className="button secondary" type="submit" disabled={busy||!valid}>Save calibration</button>
      </form>
    </details>}
    <p className="small-note">{data?.calibration ? 'Reference-calibrated cells use stopped captures taken after the reference readings.' :
      'Mower-reported incline is an estimate; stable readings can be collected while mowing. No level-ground offset or measured angle is assumed.'}
      {' '}Blank ground is unknown. Older onboard logs stay in sensor history until their position and timing can be qualified for this map. Downhill direction and terrain-based routing still need checked references.</p>
  </section>
}
