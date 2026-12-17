import {useId} from 'react'
import {terrainGradient} from './terrainGradient'

export function TerrainTile({cell,size,kind,bearing=null,estimated=false}:{
  cell:{x_mm:number;y_mm:number;slope_deg:number|null;quality:string;observations:number};
  size:number;kind:'logged'|'measured';bearing?:number|null;estimated?:boolean;
}){
  const id=useId(),gradient=terrainGradient(cell.slope_deg,bearing,size)
  const direction=gradient?.direction
  const shade=gradient?Math.round((255+gradient.low)/2):174
  const fill=gradient?.flat?'#fff':direction?`url(#${id})`:`rgb(${shade} ${shade} ${shade})`
  const unknown=!!gradient&&!gradient.flat&&!direction
  return <g>
    {direction&&<defs><linearGradient id={id} gradientUnits="userSpaceOnUse"
      x1={cell.x_mm+direction.x1} y1={cell.y_mm+direction.y1}
      x2={cell.x_mm+direction.x2} y2={cell.y_mm+direction.y2}>
      <stop offset="0" stopColor="#fff"/><stop offset="1" stopColor={`rgb(${gradient.low} ${gradient.low} ${gradient.low})`}/>
    </linearGradient></defs>}
    <rect {...(kind==='logged'?{'data-logged-tilt-cell':cell.quality}:{'data-terrain-cell':cell.quality})}
      data-slope-direction={direction?bearing:unknown?'unknown':'flat'}
      x={cell.x_mm} y={cell.y_mm} width={size} height={size} fill={fill}
      stroke="#737373" strokeWidth={.35} strokeDasharray={estimated||unknown||!gradient?'2 2':undefined}
      vectorEffect="non-scaling-stroke">
      <title>{cell.slope_deg===null?'Conflicting tilt readings':`${cell.slope_deg}° incline`} · {cell.observations} readings · {direction?`downhill ${bearing}° from north`:gradient?.flat?'level':'slope direction unknown'}{estimated?' · '+({provisional:'unsteady travel',consensus:'majority estimate',track:'track estimate'}[cell.quality]??'neighbour estimate'):''}</title>
    </rect>
  </g>
}
