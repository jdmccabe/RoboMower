import {useEffect,useId,useMemo,useState} from 'react'
import type {RefObject} from 'react'
import {RefreshCw} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import type {useNativeMapLayer} from './useNativeMapLayer'
import type {SiteMapData} from './SiteMapView'

type Cell = {x_mm:number;y_mm:number;subcells:[number,number][]}
export type CoverageView = {
  visitation?:{status:string;cell_size_mm:number;cells:{x_mm:number;y_mm:number;last_visited_at:number}[];samples_used:number;undated_samples:number;note:string};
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
  {limit:1/24,color:'#237d53',label:'Under 1 hour'},
  {limit:6/24,color:'#71ab5b',label:'1–6 hours'},
  {limit:1,color:'#b5cc75',label:'6–24 hours'},
  {limit:3,color:'#d5b75d',label:'1–3 days'},
  {limit:7,color:'#c89a3b',label:'3–7 days'},
  {limit:Infinity,color:'#ae6a38',label:'7 days or more'},
]

function displayedCoverage(data:CoverageView|null|undefined) {
  if(!data)return null
  const visits=data.visitation
  // Never fall back to blade events, cut strips or calibrated footprints.
  return {...data,status:visits?.status==='ready'?'ready' as const:data.status,
    cell_size_mm:visits?.cell_size_mm??250,subcell_size_mm:visits?.cell_size_mm??250,
    cells:visits?.status==='ready'?visits.cells.map(cell=>({...cell,subcells:[[0,cell.last_visited_at]] as [number,number][]})):[]}
}

export function CuttingAgeLegend(){return <div className="coverage-age-legend" aria-label="Visit age legend">
  {ageBands.map(band=><span key={band.label}><i style={{backgroundColor:band.color}}/>{band.label}</span>)}
  <span><i style={{backgroundColor:'#aeb4b8'}}/>Gray: no dated visit</span>
</div>}

export function CuttingDateReadout({data,mapRef}:{data:CoverageView|null;mapRef:RefObject<SVGSVGElement|null>}){
  const [point,setPoint]=useState<[number,number]|null>(null)
  const [now,setNow]=useState(Date.now)
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),60_000);return ()=>clearInterval(timer)},[])
  useEffect(()=>{
    const svg=mapRef.current
    if(!svg)return
    function inspect(event:globalThis.PointerEvent){
      const matrix=svg?.getScreenCTM()?.inverse()
      if(!matrix)return
      const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix)
      const x=Math.floor(p.x/50)*50,y=Math.floor(p.y/50)*50
      setPoint(old=>old?.[0]===x&&old[1]===y?old:[x,y])
    }
    svg.addEventListener('pointermove',inspect);svg.addEventListener('pointerdown',inspect)
    return ()=>{svg.removeEventListener('pointermove',inspect);svg.removeEventListener('pointerdown',inspect)}
  },[mapRef])
  const display=useDisplay(),shown=useMemo(()=>displayedCoverage(data),[data])
  const lookup=useMemo(()=>{
    const values=new Map<string,number>()
    if(shown)for(const cell of shown.cells)for(const [index,when] of cell.subcells){
      const count=shown.cell_size_mm/shown.subcell_size_mm
      values.set(`${cell.x_mm+(index%count)*shown.subcell_size_mm},${cell.y_mm+Math.floor(index/count)*shown.subcell_size_mm}`,when)
    }
    return values
  },[shown])
  const size=shown?.subcell_size_mm??50
  const when=point?lookup.get(`${Math.floor(point[0]/size)*size},${Math.floor(point[1]/size)*size}`):null
  const minutes=when?Math.max(0,Math.floor((now-when)/60_000)):0
  const elapsed=minutes<60?`${minutes} min`:minutes<1440?`${Math.floor(minutes/60)} h ${minutes%60} min`:`${Math.floor(minutes/1440)} days ${Math.floor(minutes%1440/60)} h`
  return <p className="cut-date-readout" aria-live="polite">{point?when?
    `Last visit: ${elapsed} ago · ${display.date(new Date(when).toISOString())}`:
    'Last visit: unknown in this tile.':'Point at or tap a tile to see its last visit.'}</p>
}

export function CuttingCoverageLayer({coverage,map}:{coverage:Controller;map:SiteMapData}) {
  const id = useId()
  const {showCells} = coverage
  const data=useMemo(()=>displayedCoverage(coverage.data),[coverage.data])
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
  if (!showCells || !data) return null
  const allowed = map.features.filter(feature=>feature.kind==='work_area' && feature.shape==='polygon')
  if (!allowed.length) return null
  const excluded = map.features.filter(feature=>feature.kind==='stay_out' && feature.shape==='polygon')
  const [left,bottom,right,top] = map.bounds
  const clip = id+'work-areas', mask = id+'exclusions'
  return <g aria-label="Mower tile visitation age" pointerEvents="none">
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
      <rect data-cutting-unknown="true" x={left} y={bottom} width={right-left} height={top-bottom} fill="#aeb4b8"/>
      {paths.map((path,index)=>path && <path key={index} data-cutting-age={index}
        d={path} fill={ageBands[index].color}/>)}
    </g>
  </g>
}

export function CuttingCoveragePanel({coverage}:{coverage:Controller;allowCalibration?:boolean}) {
  const display=useDisplay()
  const {error,busy,read}=coverage
  const data=useMemo(()=>displayedCoverage(coverage.data),[coverage.data])
  const visits=data?.visitation
  const latest=visits?.cells.reduce((last,cell)=>Math.max(last,cell.last_visited_at),0)??0
  return <section className="native-sensor-panel" aria-label="Mower visit map">
    <div className="panel-heading"><div><span className="eyebrow">COVERAGE · MOWER VISITS</span>
      <h3>Time since last visit</h3><p>Every 25 cm tile shows when the mower was last there. Blade state is not used.</p>
    </div><button className="button secondary" disabled={busy} onClick={()=>void read()}>
      <RefreshCw size={14}/>Refresh visit map
    </button></div>
    {error&&<div className="notice error" role="alert">{error}</div>}
    <label><input type="checkbox" checked={coverage.showCells} onChange={e=>coverage.setShowCells(e.target.checked)}/>Show tile visit ages</label>
    <CuttingAgeLegend/>
    {visits&&<p>{visits.note}</p>}
    {visits?.status==='needs_registration'&&<p>Saved installation positions must match this map.</p>}
    {visits?.status==='needs_time_reference'&&<p>No dated position history is available yet. Tiles remain gray.</p>}
    {latest>0&&<p>{visits?.cells.length.toLocaleString()} dated tiles. Latest visit {display.date(new Date(latest).toISOString())}.</p>}
    {!!visits?.undated_samples&&<p>{visits.undated_samples.toLocaleString()} older samples have no clock reference and are not assigned invented dates.</p>}
    <p className="small-note">The whole visited tile is colored. Short continuous position tracks fill crossed tiles. Missing tracks remain gray. Updates automatically every 30 seconds.</p>
  </section>
}
