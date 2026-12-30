import {useMemo,useState} from 'react'
import {defaultTrial,scenarios,simulateRecovery,type Objective,type Scenario} from './satelliteRecovery'

const seconds=(ms:number)=>(ms/1000).toFixed(1)+' s'
const cm=(mm:number)=>(mm/10).toFixed(1)+' cm'
const descriptions:Record<string,string>={
  work_area_clearance:'insufficient clearance at boundary or exclusion',clearance_unknown:'outside verified space',
  uncertainty_limit:'position or heading too uncertain',inconsistent_motion:'wheel speed disagrees with ground speed',
  heading_conflict:'wheels and inertial heading disagree',telemetry_gap:'sample interval too long',
  motion_unavailable:'motion reading missing',time_limit:'time budget exhausted',distance_limit:'distance budget exhausted',
}
const explain=(s:string)=>s.split(' · ').map(part=>descriptions[part]??part).join(' · ')
type Trial=ReturnType<typeof simulateRecovery>

function DriftChart({result:r}:{result:Trial}){
  const {points,last}=r.track
  if(!last.elapsedMs)return null
  const x=(ms:number)=>28+414*ms/last.elapsedMs
  const high=Math.max(300,...points.map(p=>p.point[0]+p.positionErrorMm))
  const low=Math.min(-200,...points.map(p=>p.point[0]-p.positionErrorMm))
  const y=(mm:number)=>24+112*(high-mm)/(high-low)
  const line=(sign:number)=>points.map(p=>[x(p.elapsedMs),y(p.point[0]+sign*p.positionErrorMm)].join(','))
  return <>
    <svg viewBox="0 0 470 166" role="img" aria-label="Estimated distance into the reception shadow over time with position uncertainty">
      <rect width="470" height={y(0)} fill="#f7ecda"/>
      <rect y={y(0)} width="470" height={166-y(0)} fill="#e0f1e8"/>
      <path d={'M0 '+y(0)+'h470'} stroke="#647369" strokeDasharray="4 3"/>
      <polygon points={[...line(1),...line(-1).reverse()].join(' ')} fill="#176e92" opacity=".19"/>
      <polyline points={line(0).join(' ')} fill="none" stroke="#125c7e" strokeWidth="2.5"/>
      <circle cx="442" cy={y(last.point[0])} r="4" fill="#125c7e"/>
      <g fontSize="13" fill="#254136">
        <text x="16" y="17">Toward wall · weak reception</text>
        <text x="16" y="156">Toward last good signal</text>
        <text x="454" y="156" textAnchor="end">{seconds(last.elapsedMs)}</text>
      </g>
    </svg>
    <p>Blue shows estimated travel from the last good fix. The band shows position uncertainty. The dashed line marks the edge of the modelled signal loss.</p>
  </>
}

export function SatelliteRecoveryPanel(){
  const [trial,setTrial]=useState(defaultTrial)
  const [r,wait]=useMemo(()=>[simulateRecovery(trial),simulateRecovery(trial,'wait')],[trial])
  return <details className="panel sim-results recovery-lab">
    <summary><strong>Satellite loss and recovery</strong> · Simulation only</summary>
    <p>Compare waiting with one blade-off retreat along a recently cleared track. This straight lane and its charger are synthetic. No commands reach the mower.</p>
    <div className="recovery-controls">
      <label>Signal or motion scenario<select value={trial.scenario} onChange={e=>setTrial({...trial,scenario:e.target.value as Scenario})}>
        {Object.entries(scenarios).map(([id,name])=><option key={id} value={id}>{name}</option>)}
      </select></label>
      <label>Interrupted task<select value={trial.objective} onChange={e=>setTrial({...trial,objective:e.target.value as Objective})}>
        <option>Home</option><option>Mow</option><option>Maintenance</option>
      </select></label>
      <label>Depth into shadow · {trial.depthMm/10} cm<input type="range" min={100} max={1000} step={20} value={trial.depthMm}
        aria-label="Depth into shadow in millimetres" onChange={e=>setTrial({...trial,depthMm:+e.target.value})}/></label>
    </div>
    <div className="recovery-comparison" role="status">
      {[r,wait].map(t=><div key={t.policy} className="sim-summary">
        <span>{t.policy==='wait'?'Wait in place':'Recovery enabled'}</span>
        <strong>{explain(t.reason)}</strong>
        <p>{seconds(t.untrustedMs)} without trust · {seconds(t.elapsedMs)} total · {(t.spentWh*1000).toFixed(0)} mWh</p>
        <p>Estimated battery remaining {t.remainingPercent.toFixed(1)}%</p>
      </div>)}
    </div>
    <div className="recovery-comparison">
      <ol>{r.timeline.map(({ms,phase},i)=><li key={i}><span>{seconds(ms)}</span>{explain(phase)}</li>)}</ol>
      {r.track.last.elapsedMs>0&&<div>
        <DriftChart result={r}/>
        <p>Actual simulated retreat <b>{cm(r.reverseMm)}</b> · Minimum clearance during signal loss <b>{cm(r.marginMm)}</b> · Position uncertainty at end of trace <b>±{cm(r.track.last.positionErrorMm)}</b></p>
        {r.errorMm!==null&&<p>Estimate and verified fix differ by {cm(r.errorMm)}.</p>}
      </div>}
    </div>
    {trial.scenario==='blindSpin'&&<p><b>Sensor fault.</b> The motion reference follows the spinning wheels. The estimate can leave its error band while the mower stays still.</p>}
    {trial.scenario==='bias'&&<p>All three fixes shift 17 cm in the same direction. The simulator compares them with an independent estimate of travel along the lane.</p>}
    {trial.scenario.startsWith('home')&&trial.objective!=='Home'&&<p>Select Home to test the interruption on the return trip.</p>}
    {trial.objective!=='Home'&&<p>Simulation ends at handoff. Mowing and maintenance travel remain untested.</p>}
    <p>The model assumes 100 ms readings and independent ground speed accurate to ±6 mm/s. It budgets 8 W at rest and 30 W moving, plus two minutes to dock and an 8% reserve. Waiting ends at 60 s. These assumptions have no field qualification.</p>
  </details>
}
