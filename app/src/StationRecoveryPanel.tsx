import {useState} from 'react'
import {simulateStationRecovery,stationCases,type StationCase} from './stationRecovery'

export function StationRecoveryPanel(){
  const [scenario,setScenario]=useState<StationCase>('observed')
  const trial=simulateStationRecovery(scenario)
  const wait=simulateStationRecovery(scenario,'wait')
  return <details className="panel sim-results recovery-lab">
    <summary><strong>Charging station signal · Error 161</strong> · Simulation only</summary>
    <p>During the evening trip the charger interface briefly dropped out. The mower switched to preparing to undock while driving. About 100 seconds later it stopped 34 m from the dock with 9.3 m remaining.</p>
    <div className="recovery-comparison">
      <label className="sim-input">Station fault scenario
        <select style={{width:'100%'}} value={scenario} onChange={event=>setScenario(event.target.value as StationCase)}>
          {Object.entries(stationCases).map(([id,name])=><option key={id} value={id}>{name}</option>)}
        </select>
      </label>
        <p>Try <b>Yard example · verified detour</b> to model an independently verified docking-only fault. That evidence is missing from the real stop.</p>
    </div>
    <div className="recovery-comparison" role="status">
      {[trial,wait].map(run=><div key={run.policy} className="sim-summary">
        <span>{run.policy==='wait'?'Wait in place':'Conditional recovery'} · {run.objective}</span>
        <strong>{run.reason}</strong>
        <p>{(run.x/1000).toFixed(2)} m travelled · {(run.ms/1000).toFixed(2)} s · {run.attempts} of 1 attempts</p>
      </div>)}
    </div>
    <div className="recovery-comparison">
      <ol>{trial.timeline.map(({ms,phase})=><li key={phase}><span>{(ms/1000).toFixed(2)} s</span>{phase}</li>)}</ol>
      <div>
        {(scenario==='direct'||scenario==='detour')&&<>
          <svg viewBox="-900 -1900 11200 3650" role="img" aria-label="Illustrative shortcut and alternative around a keep-out zone">
            <rect x="-900" y="-1900" width="11200" height="3650" fill="#eef5f1"/>
            <rect x="6800" y="256" width="100" height="944" stroke="#f0b487" strokeWidth="1184" strokeLinejoin="round"/>
            <rect x="6800" y="256" width="100" height="944" fill="#913b10"/>
            <path d="M0 0H9309" stroke="#a23c16" strokeWidth="65" strokeDasharray="140 100"/>
            {scenario==='detour'&&<path d="M0 0L6516 -600L9309 0" stroke="#006348" strokeWidth="90" fill="none"/>}
            <g fill="#21493b" fontSize="350">
              <circle r="130"/><circle cx="9309" r="130"/>
              <text x="-450" y="650">Stop</text><text x="9800" y="650" textAnchor="end">Park</text>
              <text x="5500" y="-1100" textAnchor="middle">{scenario==='detour'?'Detour':'Shortcut blocked'}</text>
              <text x="5400" y="1150" textAnchor="end">Keep-out + margin</text>
            </g>
          </svg>
          <p>Illustrative layout. Orange includes the mower footprint, position uncertainty and stopping distance.</p>
        </>}
        <p><b>Maintenance transit only.</b> The trial checks the full route with a stopping margin and requires three consistent fixes before travel and after parking.</p>
        <p>Synthetic lane, 6 m dock exclusion, blades off, 30°/s turns and up to 0.2 m/s for 50 seconds of travel. No real commands or fault acknowledgements.</p>
      </div>
    </div>
  </details>
}
