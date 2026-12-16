import {useEffect,useId,useMemo,useState} from 'react'
import {RefreshCw} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import type {useNativeMapLayer} from './useNativeMapLayer'
import type {SiteMapData} from './SiteMapView'

type Cell = {x_mm:number;y_mm:number;subcells:[number,number][]}
export type CoverageView = {
  recorded_activity?:{status:string;sample_count:number;cells:{x_mm:number;y_mm:number;observations:number;last_received_at:string}[];note:string};
  status:'needs_calibration'|'needs_registration'|'ready';mower_id:string;map_sha256:string;
  registration_read_at:string|null;
  cell_size_mm:number;subcell_size_mm:number;cells:Cell[];
  calibration:{revision:string;width_mm:number;margin_mm:number}|null;
  candidates:{id:string;observed_at:string;observations:number}[];
}
export type CoverageReference = {capture_id:string;width_mm:number;margin_mm:number;expected_revision:string|null}
type Controller = ReturnType<typeof useNativeMapLayer<CoverageView,CoverageReference>>

const day = 86_400_000
const ageBands = [
  {limit:1,color:'#286851',label:'Under 1 day'},
  {limit:3,color:'#6e9948',label:'1–3 days'},
  {limit:7,color:'#c89a3b',label:'3–7 days'},
  {limit:Infinity,color:'#ae6a38',label:'7 days or more'},
]

export function CuttingCoverageLayer({coverage,map}:{coverage:Controller;map:SiteMapData}) {
  const id = useId()
  const {data,showCells} = coverage
  const [now,setNow] = useState(Date.now)
  useEffect(()=>{
    const timer = setInterval(()=>setNow(Date.now()),60_000)
    return ()=>clearInterval(timer)
  },[])
  const paths = useMemo(()=>{
    const groups = ageBands.map(()=>[] as string[])
    if (!data || !showCells) return []
    const size = data.subcell_size_mm, count = data.cell_size_mm/size
    for (const cell of data.cells) {
      for (const [index, observed] of cell.subcells) {
        const age = (now-observed)/day
        const band = ageBands.findIndex(item=>age<item.limit)
        const x = cell.x_mm+(index%count)*size, y = cell.y_mm+Math.floor(index/count)*size
        groups[band].push(`M${x} ${y}h${size}v${size}h-${size}Z`)
      }
    }
    return groups.map(parts=>parts.join(' '))
  },[data,now,showCells])
  const recorded=data?.recorded_activity?.cells??[]
  if (!showCells || !data || (!recorded.length && (data.status!=='ready' || !data.cells.length))) return null
  const allowed = map.features.filter(feature=>feature.kind==='work_area' && feature.shape==='polygon')
  if (!allowed.length) return null
  const excluded = map.features.filter(feature=>feature.kind==='stay_out' && feature.shape==='polygon')
  const [left,bottom,right,top] = map.bounds
  const clip = id+'work-areas', mask = id+'exclusions'
  return <g aria-label="Last-cut coverage" pointerEvents="none">
    <defs>
      <clipPath id={clip} clipPathUnits="userSpaceOnUse">
        {allowed.map(area=><polygon key={area.id} points={area.points.map(point=>point.join(',')).join(' ')} clipRule="evenodd"/>)}
      </clipPath>
      <mask id={mask} maskUnits="userSpaceOnUse" x={left} y={bottom} width={right-left} height={top-bottom}
        style={{maskType:'luminance'}}>
        <rect x={left} y={bottom} width={right-left} height={top-bottom} fill="white"/>
        {excluded.map(area=><polygon key={area.id} points={area.points.map(point=>point.join(',')).join(' ')} fill="black" fillRule="evenodd"/>)}
      </mask>
    </defs>
    <g clipPath={`url(#${clip})`} mask={`url(#${mask})`}>
      {recorded.map((point,index)=><circle key={index} data-recorded-cut={index} cx={point.x_mm} cy={point.y_mm} r={90} fill="#358c66" fillOpacity=".7"><title>Blade-on observations: {point.observations}; last received {point.last_received_at}</title></circle>)}
      {paths.map((path,index)=>path && <path key={index} data-cutting-age={index}
        d={path} fill={ageBands[index].color} fillOpacity=".78"/>)}
    </g>
  </g>
}

export function CuttingCoveragePanel({coverage,allowCalibration=true}:{coverage:Controller;allowCalibration?:boolean}) {
  const display = useDisplay()
  const id = useId()
  const {data,error,busy,read} = coverage
  const [capture,setCapture] = useState('')
  const [width,setWidth] = useState('')
  const [margin,setMargin] = useState('')
  const valid = data?.candidates.some(candidate=>candidate.id===capture) &&
    Number.isInteger(Number(width)) && Number(width)>=100 && Number(width)<=240 &&
    Number.isInteger(Number(margin)) && Number(margin)>=1 && Number(margin)<=120
  const latest = data?.cells.reduce((most,cell)=>Math.max(most,...cell.subcells.map(([,when])=>when)),0)??0
  return <section className="native-sensor-panel" aria-label="Last-cut map">
    <div className="panel-heading"><div><span className="eyebrow">CUTTING COVERAGE</span>
      <h3>Last-cut map</h3><p>Cutting footprints and their most recent observed times.</p>
    </div><button className="button secondary" disabled={busy} onClick={()=>void read()}>
      <RefreshCw size={14}/>Refresh last-cut map
    </button></div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {data?.status==='needs_registration' && <p>Read nearby installation positions to match the current EPOS map.</p>}
    {!!data?.recorded_activity?.cells.length&&<p>{data.recorded_activity.sample_count.toLocaleString()} Wi-Fi blade-on samples. {data.recorded_activity.note}</p>}
    {data?.status==='needs_calibration' && <p>Recorded blade-on positions are shown automatically when available. A measured cut reference is needed for confirmed footprints and last-cut dates.</p>}
    {data?.status==='ready' && <>
      <label><input type="checkbox" checked={coverage.showCells} onChange={event=>coverage.setShowCells(event.target.checked)}/>Show last-cut footprints</label>
      <div className="coverage-age-legend" aria-label="Cut age legend">
        {ageBands.map(band=><span key={band.label}><i style={{backgroundColor:band.color}}/>{band.label}</span>)}
      </div>
      {latest ? <p>Latest saved cut {display.date(new Date(latest).toISOString())}. The current work areas and stay-out zones limit the display.</p> :
        <p>There are no qualified footprints for this EPOS frame yet.</p>}
    </>}
    {data?.calibration && <p className="small-note">Measured width {data.calibration.width_mm} mm · added centre error {data.calibration.margin_mm} mm.</p>}
    {allowCalibration && data && data.status!=='needs_registration' && <details>
      <summary>{data?.calibration ? 'Replace cut calibration' : 'Set up cut calibration'}</summary>
      <p>Use an observed straight mowing capture and independent measurements of the cut strip.
        Enter the minimum cut width and the additional cutter-centre error, including sensor lag.</p>
      <form className="native-sensor-grid sensor-calibration" onSubmit={e=>{
        e.preventDefault()
        if (valid) void read({capture_id:capture,width_mm:Number(width),margin_mm:Number(margin),
                             expected_revision:data?.calibration?.revision??null})
      }}>
        <div><label htmlFor={id+'capture'}>Observed mowing capture</label>
          <select id={id+'capture'} value={capture} disabled={busy} onChange={e=>setCapture(e.target.value)}>
            <option value="">Choose a saved capture</option>
            {data?.candidates.map(candidate=><option key={candidate.id} value={candidate.id}>
              {display.date(candidate.observed_at)} · {candidate.observations} observations
            </option>)}
          </select>
        </div>
        <div><label htmlFor={id+'width'}>Minimum cut width (mm)</label>
          <input id={id+'width'} type="number" min="100" max="240" value={width} required disabled={busy} onChange={e=>setWidth(e.target.value)}/>
        </div>
        <div><label htmlFor={id+'margin'}>Additional centre error (mm)</label>
          <input id={id+'margin'} type="number" min="1" max="120" value={margin} required disabled={busy} onChange={e=>setMargin(e.target.value)}/>
        </div>
        <button className="button secondary" type="submit" disabled={busy||!valid}>Save cut calibration</button>
      </form>
    </details>}
    <p className="small-note">Each 25 cm tile can hold partial cutting evidence. Blank ground remains unknown, including gaps between samples.</p>
  </section>
}
