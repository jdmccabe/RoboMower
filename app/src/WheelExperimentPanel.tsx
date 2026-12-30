import {useState} from 'react'
import {borderRetreat,compareEscape,rockIncident,tactics,type Patch} from './wheelExperiment'

export function BorderExperimentPanel(){
  const [angle,setAngle]=useState(0),[overrun,setOverrun]=useState(30.5)
  const [evidence,setEvidence]=useState('recorded'),[patch,setPatch]=useState<Patch>('firm')
  const recorded=evidence==='recorded'
  const result=borderRetreat({angle,patch,slope:2,left:0,right:0,...(recorded?rockIncident:{
    overrun:overrun/100,clearTrack:evidence!=='blocked',safetyClear:evidence!=='stop',
    permittedMargin:evidence==='outside'?-overrun/100:.8,uncertainty:.05})})
  const end=result.path[result.path.length-1]
  return <details className="panel sim-results border-trial">
    <summary><strong>Rock border by the house</strong> · Simulation only</summary>
    {recorded?<p>The mower was found about a foot beyond the grass. The three moving samples reported {rockIncident.speeds.join(', ')} mm/s with zero blade RPM. All three fixes were unreliable, with reported uncertainty of {rockIncident.accuracyMm.map(mm=>(mm/1000).toFixed(2)).join(', ')} m. Error 161 followed {(rockIncident.errorDelayMs/1000).toFixed(1)} s later. Heading, rear clearance and the permitted route are unknown.</p>:
      <p>Synthetic trial with a 5 cm position bound. Only the interior trial assumes the grass edge lies inside the existing permitted area, with 80 cm of clearance around the mower. No boundary is moved.</p>}
    <div className="sim-line">
      <label>Evidence<select value={evidence} onChange={e=>setEvidence(e.target.value)}>
        <option value="recorded">Recorded incident · December 28</option>
        <option value="outside">Outside permitted area</option>
        <option value="clear">Interior grass edge · verified clear track</option>
        <option value="blocked">Interior · rear path blocked</option>
        <option value="stop">Interior · STOP active</option>
      </select></label>
      {!recorded&&<>
      <label>Grip<select value={patch} onChange={e=>setPatch(e.target.value as Patch)}>
        <option value="firm">Firm</option><option value="mud">Soft mud</option><option value="hung">Chassis caught</option>
      </select></label>
      <label>Beyond grass · {overrun} cm<input aria-label="Beyond grass in cm" type="range" min="0" max="60" step=".5" value={overrun} onChange={e=>setOverrun(+e.target.value)}/></label>
      <label>Angle from wall normal · {angle}°<input aria-label="Angle from wall normal" type="range" min="-120" max="120" step="5" value={angle} onChange={e=>setAngle(+e.target.value)}/></label>
      </>}
    </div>
    <p role="status"><strong>{result.outcome}</strong> · {Math.round(result.travel*100)} cm simulated travel · {result.seconds.toFixed(1)} s</p>
    {!recorded&&<><svg viewBox="-70 -70 140 140" style={{width:'100%',maxHeight:260}} role="img" aria-label="Simulated front edge track across the grass and rock border">
      <rect x="-70" y="-70" width="70" height="140" fill="#cde9d4"/>
      <rect x="0" y="-70" width="70" height="140" fill="#e6dfd2"/>
      <path d="M0 -70V70" stroke="#6b5636" strokeDasharray="3 2"/>
      <g fill="#19342c" fontSize="7" textAnchor="middle"><text x="-35" y="-60">Grass</text><text x="35" y="-60">Rock border</text></g>
      <polyline fill="none" stroke="#145c79" strokeWidth="2" points={result.path.map(([x,y])=>[x*100,y*100].join(',')).join(' ')}/>
      <circle cx={overrun} r="3" stroke="#145c79" fill="white"/>
      <circle cx={end[0]*100} cy={end[1]*100} r="2" fill="#103747"/>
    </svg>
    <p>Open dot marks the starting edge of the mower. The model assumes a 2° slope and adds 1 cm of uncertainty per 10 cm travelled. The model limits reverse to 55 cm along the starting heading or 4 seconds. Reaching the grass does not guarantee signal recovery. No restart is simulated.</p>
    </>}
  </details>
}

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
