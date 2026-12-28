import {useState} from 'react'
import {compareEscape,tactics,type Patch} from './wheelExperiment'

export function WheelExperimentPanel(){
  const [scene,setScene]=useState({slope:11.4,left:0,right:0,patch:'grass' as Patch,margin:.25})
  const [selected,select]=useState(0)
  const rows=tactics.map(t=>compareEscape(scene,t)),trial=rows[selected]
  const cm=(x:number)=>Math.round(x*100)
  return <details className="panel sim-results wheel-lab">
    <summary><strong>Downhill turns and escape maneuvers</strong> · Independent rear wheels</summary>
    <p>Compare a stopped, downhill-facing mower with blades off. All five trials must finish facing uphill at least 75 cm behind the start. The edge includes body clearance.</p>
    <div className="sim-line">
      <label>Ground <select value={scene.patch} onChange={e=>setScene({...scene,patch:e.target.value as Patch})}>
        <option value="firm">Firm</option><option value="grass">Tall grass ahead</option><option value="mud">Soft mud</option>
        <option value="rut">Soft ruts</option><option value="hung">Chassis caught</option>
      </select></label>
      {(['slope','left','right','margin'] as const).map((k,i)=><label key={k}>{['Slope','Left tread packed','Right tread packed','Edge ahead'][i]} · {k==='slope'?scene[k]+'°':cm(scene[k])+(k==='margin'?' cm':'%')}
        <input aria-label={['Slope in degrees','Left packing','Right packing','Boundary margin'][i]} type="range" min={0} max={k==='slope'?25:1} step={k==='slope'?.1:.05} value={scene[k]} onChange={e=>setScene({...scene,[k]:+e.target.value})}/></label>)}
    </div>
    <p>Choose a maneuver to see its track. Downhill is to the right. The vertical line marks the edge. The arrow shows final heading.</p>
    <svg viewBox="-125 -48 240 96" style={{width:'100%',maxHeight:245,background:'#eff6f1'}} role="img" aria-label={trial.tactic+' simulated track'}>
      <path d="M-125 0H115" stroke="#afc9c3" strokeDasharray="2 2"/>
      <path d={`M${cm(scene.margin)} -48v96`} stroke="#a94320" strokeWidth="1.5"/>
      <polyline fill="none" stroke="#156f61" strokeWidth="2.2" points={trial.path.map(([x,y])=>[x*100,y*100].join(',')).join(' ')}/>
      <circle r={3} fill="white" stroke="#156f61"/>
      <path d="M8 0L-5 -4L-3 0L-5 4Z" fill="#152f38" transform={`translate(${trial.x*100} ${trial.y*100}) rotate(${trial.yaw})`}/>
    </svg>
    <div className="table-scroll"><table><thead><tr>{['Maneuver','Outcome','Uphill gain','Left spin','Right spin','Final packing L / R','Slide','Time'].map(k=><th key={k}>{k}</th>)}</tr></thead>
      <tbody>{rows.map((r,i)=><tr key={r.tactic} aria-current={selected===i}><td><button onClick={()=>select(i)}>{r.tactic}</button></td><td>{r.outcome}</td>
        <td>{cm(-r.x)} cm</td><td>{cm(r.L.spin)} cm</td><td>{cm(r.R.spin)} cm</td><td>{cm(r.L.fill)}% / {cm(r.R.fill)}%</td><td>{cm(r.sliding)} cm</td><td>{r.time.toFixed(1)} s</td></tr>)}</tbody></table></div>
    <p>Experimental local model. Spin is wasted wheel travel. Each tread picks up mud on soft ground and sheds it on firm ground. The assumed traction, grass resistance and rut depth need field calibration. These trials do not change yard routes or control the mower.</p>
  </details>
}
