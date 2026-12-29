import {memo,useEffect,useMemo,useRef,useState} from 'react'
import {NavLink} from 'react-router-dom'
import {ArrowLeft,FastForward,Pause,Play,RefreshCw,RotateCcw} from 'lucide-react'
import {api} from './api'
import {fitBounds,includePoints,zoomCamera} from './mapGeometry'
import type {MapFeature} from './SiteMapView'
import {ageBands,day} from './visitAge'
import {CuttingAgeLegend} from './CuttingCoverage'
import {TerrainTile} from './TerrainTile'
import {testMap,phase,transit,returning,patternRuns,recordedTrial,sampleAt,supplemental,trackPath,virtualVisits} from './yardSimulation'
import type {Trial,Yard,Pattern,GripEvent} from './yardSimulation'
import './simulation.css'
import {BorderExperimentPanel,WheelExperimentPanel} from './WheelExperimentPanel'
import {SatelliteRecoveryPanel} from './SatelliteRecoveryPanel'
import {StationRecoveryPanel} from './StationRecoveryPanel'

const names={recorded:'Recorded tracks',stripes:'Parallel stripes',contours:'Concentric contours'}
const clock=(ms:number)=>[Math.floor(ms/3600000),Math.floor(ms/60000)%60,Math.floor(ms/1000)%60].map(n=>String(n).padStart(2,'0')).join(':')
const distance=(n:number)=>(n/1000).toLocaleString(undefined,{maximumFractionDigits:0})+' m'
const sqm=(n?:number)=>n===undefined?'—':(n>0&&n<.01?'<0.01':n.toLocaleString(undefined,{maximumFractionDigits:2}))+' m²'
const inks={cut:'#086656',travel:'#6055ae',home:'#c7501b'}
const pct=(mm:number|undefined,total:number)=>total?Math.round(100*(mm??0)/total)+'%':'—'
type Edit={place?:(pt:[number,number])=>void}
type Result={label:string;trial:Trial;skipped:number;recorded:boolean;estimates:boolean}
const terrainPath=(area:MapFeature)=>'M'+area.points.map(p=>p.join(' ')).join('L')+'Z'

const Ground=memo(function Ground({area,yard,estimates,tilt,visits}:{area:MapFeature;yard:Yard;estimates:boolean;tilt:boolean;visits:boolean}){
  const holes=yard.features.filter(f=>f.kind==='stay_out')
  const outline=terrainPath(area)
  return <>
    {yard.features.filter(f=>f.kind==='work_area'&&f.id!==area.id).map(f=>
      <path key={f.id} d={terrainPath(f)} fill="#edf1f2" stroke="#c5d2d6" strokeWidth="1" vectorEffect="non-scaling-stroke"/>)}
    <defs><clipPath id="sim-lawn"><path d={outline} clipRule="evenodd"/></clipPath></defs>
    <path d={outline} fill={visits?'#aeb4b8':tilt?'#c6cfcf':'#e3efe2'} stroke="#6c9381" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
    <g clipPath="url(#sim-lawn)">
      {tilt&&yard.tiles.map(c=>!estimates&&supplemental(c.quality)?null:
        <TerrainTile key={c.x_mm+','+c.y_mm} cell={c} kind="logged" size={yard.cell_mm}
          bearing={c.downhill?.bearing_deg} estimated={supplemental(c.quality)}/>)}
    </g>
    <g>
      {holes.map(f=><path key={f.id} d={terrainPath(f)} fill={f.id==='trial-box'?'#ffd2ad':'#f6f8f8'} stroke="#b58c6a" strokeWidth="1" vectorEffect="non-scaling-stroke"/>)}
    </g>
  </>
})

function SimVisits({trial,now,size}:{trial:Trial;now:number;size:number}){
  const visits=useMemo(()=>virtualVisits(trial.trace,size),[trial,size])
  const bands=ageBands.map(()=>[] as string[])
  for(const {x,y,times} of visits){
    const last=times.findLast(t=>t<=now)
    if(last===undefined)continue
    const band=ageBands.findIndex(b=>now-last<b.limit*day)
    bands[band].push(`M${x} ${y}h${size}v${size}h-${size}Z`)
  }
  return <g clipPath="url(#sim-lawn)">{bands.map((d,i)=>d.length>0&&<path data-sim-age={i} key={i} fill={ageBands[i].color} d={d.join(' ')}/>)}</g>
}

const detail=(p:GripEvent)=>{
  const rate=p.phase==='pivot'?p.command/10+'°/s':p.command+' mm/s'
  const grade=p.source==='unknown'?'assumed':p.source
  return clock(p.time)+' · '+p.phase+' · '+p.slope+'° '+grade+' · '+rate+' · '+Math.round(100*p.slip)+'% slip'
}

function Course({area,yard,trial,now,estimates,place,jump}:Edit&{jump:(time:number)=>void;area:MapFeature;yard:Yard;trial?:Trial;now:number;estimates:boolean}){
  const grip=trial?.traction,halt=grip?.halt,reroute=trial?.detours
  const [layer,setLayer]=useState(grip?'traction':'terrain')
  const tilt=layer==='terrain'||layer==='traction'
  const home=useMemo(()=>{
    const box=includePoints([Infinity,Infinity,-Infinity,-Infinity],area.points)
    if(trial?.returned===undefined)return fitBounds(box)
    for(const [, ,x,y] of trial.trace){
      box[0]=Math.min(box[0],x);box[1]=Math.min(box[1],y)
      box[2]=Math.max(box[2],x);box[3]=Math.max(box[3],y)
    }
    return fitBounds(box)
  },[area,trial])
  const [camera,setCamera]=useState(home)
  const drag=useRef<{x:number;y:number}|null>(null)
  const pose=trial?sampleAt(trial.trace,now):null
  const path=useMemo(()=>trial?trackPath(trial.trace):'',[trial])
  const chunk=pose?pose.i-pose.i%512:0
  const past=useMemo(()=>(['cut','travel','home'] as const).map(mode=>({
    mode,d:trial?trackPath(trial.trace,chunk,mode):''
  })),[trial,chunk])
  const tail=trial&&pose?trial.trace.slice(chunk,pose.i):[]
  const partial=trial&&pose?'M'+trial.trace[pose.i][2]+' '+trial.trace[pose.i][3]+'L'+pose.x+' '+pose.y:''
  const current=pose&&pose.flags&returning?'home':pose&&pose.flags&transit?'travel':'cut'
  const radius=Math.max(camera.height,camera.width)*.011
  const zoom=(factor:number)=>setCamera(c=>zoomCamera(c,Math.max(.04*home.width/c.width,Math.min(home.width/c.width,factor))))
  return <div className="sim-map">
    <div className="sim-tools"><select aria-label="Simulation layer" value={layer} onChange={e=>setLayer(e.target.value)}>
        <option value="terrain">Terrain</option><option value="course">Path only</option>
        {grip&&<option value="traction">Traction</option>}
        {trial&&<option value="visits">Visit age</option>}</select>
      <button aria-label="Zoom in" onClick={()=>zoom(.65)}>+</button><button aria-label="Zoom out" onClick={()=>zoom(1.5)}>−</button>
      <button onClick={()=>setCamera(home)}>Fit</button></div>
    <svg aria-label="Simulated yard" viewBox={`${camera.x} ${-camera.y-camera.height} ${camera.width} ${camera.height}`}
      style={{cursor:place?'crosshair':undefined}}
      onPointerDown={e=>{
        if(place){
          const transform=e.currentTarget.getScreenCTM()
          if(!transform)return
          const pt=new DOMPoint(e.clientX,e.clientY).matrixTransform(transform.inverse())
          place([Math.round(pt.x),Math.round(-pt.y)])
          return
        }
        e.currentTarget.setPointerCapture(e.pointerId);drag.current={x:e.clientX,y:e.clientY}
      }}
      onLostPointerCapture={()=>{drag.current=null}}
      onPointerMove={e=>{
        const last=drag.current,scale=e.currentTarget.getScreenCTM()?.a
        if(!last||!scale)return
        const dx=e.clientX-last.x,dy=e.clientY-last.y
        drag.current={x:e.clientX,y:e.clientY}
        setCamera(c=>({...c,x:c.x-dx/scale,y:c.y+dy/scale}))
      }}>
      <g transform="scale(1 -1)">
        <Ground area={area} yard={yard} estimates={estimates} tilt={tilt} visits={layer==='visits'}/>
        {layer==='visits'&&trial&&<>
          <SimVisits trial={trial} now={now} size={yard.cell_mm}/>
          <g clipPath="url(#sim-lawn)">{yard.features.filter(f=>f.kind==='stay_out').map(f=><path key={f.id} d={terrainPath(f)} fill="#f6f8f8"/>)}</g>
        </>}
        {layer==='traction'&&reroute&&<g pointerEvents="none" data-sim-detours="">
          {reroute.tiles.map(([x,y,type])=><rect key={x+','+y} x={x} y={y} width={yard.cell_mm} height={yard.cell_mm}
            fill={type==='blocked'?'#c83543':'#008786'} opacity=".25"/>)}
          {!!reroute.deferred?.length&&<path data-deferred="" fill="#9f1655" fillRule="evenodd"
            d={reroute.deferred.map(ring=>'M'+ring.map(p=>p.join(' ')).join('L')+'Z').join(' ')}/>}
        </g>}
        <g fill="none" strokeLinecap="round" strokeLinejoin="round">
          <path d={path} stroke="#65879e" opacity=".56" strokeWidth="1" vectorEffect="non-scaling-stroke"/>
          {past.map(({mode,d})=><g key={mode} data-sim-progress={mode} stroke={inks[mode]} opacity={layer==='visits' ? .18 : 1}>
            <path d={d} strokeWidth="1.6" vectorEffect="non-scaling-stroke"/>
            <path d={trackPath(tail,tail.length,mode)+(current===mode?partial:'')} strokeWidth="1.6" vectorEffect="non-scaling-stroke"/>
          </g>)}
        </g>
        {grip&&layer==='traction'&&<g stroke="white" strokeWidth={radius*.1}>
          {grip.hotspots.map((p,i)=><circle key={i} data-grip={p.phase} cx={p.x} cy={p.y} r={radius*.62}
            fill={p.slip?'#b52638':'#ce7900'} style={{cursor:'pointer'}}
            onPointerDown={e=>{if(!place){e.stopPropagation();jump(p.time+1)}}}><title>{detail(p)}</title></circle>)}
          {halt&&<circle data-grip="halt" cx={halt.reason==='hold'?halt.hazard_x:halt.x}
            cy={halt.reason==='hold'?halt.hazard_y:halt.y} r={radius*1.8} stroke="#ad1c33" strokeWidth={radius*.44}
            fill="none"><title>{detail(halt)}</title></circle>}
        </g>}
        {layer==='traction'&&reroute?.shifted.map(([x,y,u,v],i)=><g key={i} stroke="#1645c2" strokeWidth={radius*.15} pointerEvents="none">
          <line x1={x} y1={y} x2={u} y2={v}/><circle cx={u} cy={v} r={radius*.55} fill="white"/>
        </g>)}
        {yard.dock&&<g transform={`translate(${yard.dock.join(' ')}) scale(${radius})`} aria-label="Charging station">
          <rect x="-1.55" y="-1.55" width="3.1" height="3.1" rx=".5" fill="#24374d" stroke="#fff" strokeWidth=".2"/>
          <path d="M.2 1.1 L-.8 -.2 H-.1 L-.2 -1.1 L.8 .2 H.1Z" fill="white"/>
        </g>}
        {pose&&<g transform={`translate(${pose.x} ${pose.y}) rotate(${-pose.heading}) scale(${radius})`}>
          <circle r="1.2" fill="#fff" stroke="#133e38" strokeWidth=".17"/>
          <path d="M0 1 L-.75 -.72 L0 -.4 L.75 -.72Z" fill="#d45621"/>
        </g>}
      </g>
    </svg>
    {layer==='traction'&&<div className="sim-key"><b>{grip?.hotspots.length?'Click a marker to jump':'No slowed or slipping segments'}</b><span style={{color:'#985500'}}>● Slowed</span><span style={{color:'#b52638'}}>● Slip</span>{halt&&<span>◯ Blocking grade</span>}</div>}
    {layer==='traction'&&reroute&&<div className="sim-key">
      {!!reroute.shifted.length&&<span style={{color:'#1645c2'}}>○ Relocated turn</span>}
      {!!reroute.tiles.length&&<><span>Pink · bypass</span><span>Teal · straight only</span></>}
      {!!reroute.deferred?.length&&<strong style={{color:'#9f1655'}}>Berry · still uncut after return</strong>}
    </div>}
    {layer==='visits'&&<div className="sim-key"><CuttingAgeLegend/>Virtual visits sampled every 2.5 s and at run endpoints</div>}
    <div className="sim-key"><span>North ↑</span><span>Gray blue · remaining</span>{trial?.returned!==undefined?<><span style={{color:inks.cut}}>Green · cutting</span><span style={{color:inks.travel}}>Purple · blade off</span><span style={{color:inks.home}}>Orange · return</span></>:<span>Green · travelled</span>}{tilt&&<span>Gray · unknown terrain</span>}</div>
  </div>
}

function Playback({result,area,yard,estimates,place,save}:Edit&{save?:(key:string,until:number)=>void;result:Result|null;area:MapFeature;yard:Yard;estimates:boolean}){
  const trial=result?.trial
  const [now,setNow]=useState(0),[rate,setRate]=useState(300),[running,setRunning]=useState(false)
  const grip=trial?.traction,halt=grip?.halt,worst=halt??grip?.hotspots[0]
  function jump(time:number){setRunning(false);setNow(time)}
  const duration=trial?.duration_ms??0
  const playing=running&&now<duration
  const state=now<duration?(playing?'Playing':'Paused'):
    !halt?'Finished':halt.reason==='spin'?'Wheel spin':'Held before hazard'
  useEffect(()=>{
    if(!playing)return
    let last=performance.now()
    const timer=setInterval(()=>{
      const t=performance.now(),dt=t-last
      last=t
      setNow(value=>Math.min(duration,value+dt*rate))
    },65)
    return ()=>clearInterval(timer)
  },[playing,rate,duration])
  const pose=trial?sampleAt(trial.trace,now):null
  return <div className="sim-view panel">
    <Course jump={jump} place={place} area={area} yard={yard} trial={trial} now={now} estimates={estimates}/>
    {trial&&pose?<div className="sim-play">
      <div className="sim-line"><strong>{result.label}</strong><output>{clock(now)} / {clock(duration)}</output></div>
      <input type="range" min="0" max={duration} step="1" value={now} aria-label="Simulation time" onChange={e=>{setRunning(false);setNow(+e.target.value)}}/>
      <div className="sim-line">
        <button className="button primary" onClick={()=>{if(now>=duration)setNow(0);setRunning(!playing)}}>{playing?<Pause size={15}/>:<Play size={15}/>}{playing?'Pause':'Play'}</button>
        <button className="button secondary" onClick={()=>{setRunning(false);setNow(0)}}><RotateCcw size={15}/>Reset</button>
        <button className="button secondary" onClick={()=>{setRunning(false);setNow(duration)}}><FastForward size={15}/>Finish</button>
        {trial.trial_id&&<button className="button secondary" disabled={!now||!save}
          onClick={()=>{setRunning(false);save?.(trial.trial_id!,Math.floor(now))}}>Save progress here</button>}
        <select aria-label="Playback speed" value={rate} onChange={e=>setRate(+e.target.value)}>{[1,10,60,300,1000,3600].map(n=><option key={n} value={n}>{n}×</option>)}</select>
      </div>
      <p>{state}{!result.recorded&&!(halt&&now===duration)&&' · '+phase(pose.flags,now===duration)}
        {!result.recorded&&(now===duration||pose.flags&transit?' · blade off':' · blade on')} · {now===duration?0:pose.speed} mm/s · {Math.round((pose.heading+360)%360)}° heading
        {!result.recorded&&(' · '+(pose.slope===null?'Unknown tilt':pose.slope+'° '+(pose.flags&8?'estimated':'measured')+' incline'))}</p>
      {grip&&<div className="sim-grip">
        <strong>{halt?halt.reason==='spin'?'Stalled during '+halt.phase:'Held '+(halt.lead_mm/1000).toFixed(2)+' m before '+halt.phase:'Returned to charger'} · {sqm(trial.missed_m2)} missed</strong>
        {trial.detours&&<p>{trial.detours.diversions} transfer detours · {trial.detours.crossings} straight crossings · {trial.detours.shifted.length} relocated turns · {trial.detours.backouts} backing maneuvers</p>}
        <p>{grip.limited_pivots} turns slowed · {grip.limited_drives} drive segments slowed · Slip affected {grip.slip_pivots} turns and {grip.slip_drives} drive segments. Peak loss while moving was {(grip.peak_loss*100).toFixed(1)}%.</p>
        {worst&&<button type="button" className="button secondary" onClick={()=>jump(worst.time+1)}>{halt?'Show stop':'Show highest demand'} · {detail(worst)}</button>}
      </div>}
    </div>:<p className="sim-hint">Choose a pattern to see motion and travel time.</p>}
  </div>
}

function Lab({yard:source}:{yard:Yard}){
  const [progress,setProgress]=useState(source.progress??0)
  const [strategy,setStrategy]=useState(progress?'resume':'fresh')
  const [box,setBox]=useState<[number,number]|null>(null),[placing,setPlacing]=useState(false)
  const [notice,setNotice]=useState('')
  const yard=useMemo(()=>testMap(source,box),[source,box])
  const areas=yard.features.filter(f=>f.kind==='work_area'&&f.shape==='polygon')
  const [id,setId]=useState(areas[0]?.id)
  const area=areas.find(a=>a.id===id)
  const [pattern,setPattern]=useState<Pattern>('stripes')
  const [bearing,setBearing]=useState(0),[spacing,setSpacing]=useState(220),[speed,setSpeed]=useState(yard.speed??300)
  const [ground,setGround]=useState('damp'),[control,setControl]=useState(true),[unknown,setUnknown]=useState(8)
  const [detours,setDetours]=useState(true),[follow,setFollow]=useState(false)
  const reroute=detours&&control&&ground!=='ideal'&&strategy!=='baseline'
  const [estimates,setEstimates]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const [results,setResults]=useState<Result[]>([]),[selected,setSelected]=useState(0)
  const [version,setVersion]=useState(0)
  if(!area)return <p>No saved work areas.</p>
  const active=results[selected]??null
  function changeBox(pt:[number,number]|null){
    setBox(pt);setPlacing(false);setSelected(0);setResults([]);setError('');setNotice('')
  }
  async function save(key:string,until:number){
    setBusy(true);setError('');setNotice('')
    try{
      const saved=await api<{progress:number}>('simulation/save',{trial_id:key,until_ms:until})
      setProgress(saved.progress);setStrategy('resume');setResults([]);setSelected(0)
      setNotice('Saved through '+clock(until)+'. You can change areas or keep-outs and continue the remaining cut.')
    }catch(e){setError(e instanceof Error?e.message:'Could not save progress.')}
    finally{setBusy(false)}
  }
  async function run(target:MapFeature){
    setBusy(true);setError('');setNotice('');setPlacing(false)
    try{
      const recorded=pattern==='recorded'
      const plan=pattern==='recorded'?null:patternRuns(target,yard.features,pattern,spacing,bearing)
      if(plan&&!plan.runs.length)throw new Error('No fitted paths. Try another pattern.')
      const trial=plan?await api<Trial>('simulation/run',{revision:yard.revision,area:target.id,pattern,runs:plan.runs,speed,estimates,
        ground,grip_control:control,unknown_slope:unknown,detours:reroute,finish_on_damp:reroute&&ground==='slick'&&follow,
        optimized:strategy!=='baseline',history:strategy==='baseline'?'fresh':strategy,progress,keepout:box}):recordedTrial(target,yard)
      if(trial.deferred_only){
        setResults([]);setNotice('No new grass reachable on this plan. '+sqm(trial.missed_m2)+' remains. Try better grip or a different pattern.')
        return
      }
      if(trial.complete){
        setResults([]);setNotice('All '+sqm(trial.saved_m2)+' of reachable grass is already cut. No new trip needed.')
        return
      }
      const method=strategy==='baseline'?'Baseline':strategy==='fresh'?'Optimized':strategy==='resume'?'Resumed':'Oldest first'
      const label=(recorded?'':method+' · ')+names[pattern]+(recorded?'':(pattern==='stripes'?' '+bearing+'°':'')+' · '+spacing+' mm · '+speed+' mm/s'+(estimates?' · estimates':'')
        +' · '+ground+(ground==='ideal'?'':(control?' controlled':' uncontrolled')+' · gaps '+unknown+'°'))
      const first={label:label+(trial.detours?' · detours':''),trial,recorded,estimates,skipped:plan?.skipped??0}
      const entries=[first]
      if(trial.followup){
        entries.push({...first,label:first.label.replace(' · slick',' · damp')+' · second trip',trial:trial.followup})
        setNotice('Slick trip left '+sqm(trial.missed_m2)+'. The simulated damp trip left '+sqm(trial.followup.missed_m2)+
          '. Combined driving time '+clock(trial.duration_ms+trial.followup.duration_ms)+'. Select either trip below. Saving the second includes the first.')
      }
      setResults(prev=>[...entries,...prev].slice(0,6))
      setSelected(0);setVersion(v=>v+1)
    }catch(e){setError(e instanceof Error?e.message:'Simulation failed.')}
    finally{setBusy(false)}
  }
  return <>
    <div className="sim-grid">
      <form className="panel sim-input" onSubmit={e=>{e.preventDefault();void run(area)}}>
        <fieldset disabled={busy}>
          <label>Work area<select value={id} onChange={e=>{setId(e.target.value);setResults([]);setSelected(0);setError('')}}>
            {areas.map(a=><option key={a.id} value={a.id}>{a.label||a.id}</option>)}</select></label>
          <label>Pattern<select value={pattern} onChange={e=>setPattern(e.target.value as Pattern)}>
            {Object.entries(names).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
          {pattern!=='recorded'?<>
            <label>Route<select value={strategy} onChange={e=>setStrategy(e.target.value)}>
              {!!progress&&<option value="resume">Continue saved cut</option>}
              <option value="fresh">Optimized · fresh trial</option>
              {!!progress&&<option value="next">New cycle · oldest first</option>}
              <option value="baseline">Original route</option>
            </select></label>
            {pattern==='stripes'&&<label>Bearing from north (°)<input type="number" required min={0} max={180} value={bearing} onChange={e=>setBearing(+e.target.value)}/></label>}
            <label>Pass spacing (mm)<input type="number" required min={150} max={1000} value={spacing} onChange={e=>setSpacing(+e.target.value)}/></label>
            <label>Target speed (mm/s)<input type="number" required min={100} max={800} value={speed} onChange={e=>setSpeed(+e.target.value)}/></label>
            <label>Ground grip<select aria-label="Ground grip" value={ground} onChange={e=>setGround(e.target.value)}>
              <option value="firm">Firm</option><option value="damp">Damp</option><option value="slick">Slick</option>
              <option value="ideal">Ideal · no slip</option>
            </select></label>
            {ground!=='ideal'&&<>
              <label className="sim-check"><input type="checkbox" checked={control} onChange={e=>setControl(e.target.checked)}/> Traction control</label>
              {control&&strategy!=='baseline'&&<label className="sim-check"><input type="checkbox" checked={detours} onChange={e=>setDetours(e.target.checked)}/> Automatic detours</label>}
              {reroute&&ground==='slick'&&<label className="sim-check"><input type="checkbox" checked={follow} onChange={e=>setFollow(e.target.checked)}/> Finish remaining grass on a second, damp trip</label>}
              <label>Assumed slope in gaps (°)<input type="number" required min={0} max={30} value={unknown} onChange={e=>setUnknown(+e.target.value)}/></label>
              <p>Grip is hypothetical. Detours use saved slopes to choose turns and avoid poor grip. Sideways drift is excluded.</p>
            </>}
            <label className="sim-check"><input type="checkbox" checked={estimates} onChange={e=>setEstimates(e.target.checked)}/> Use provisional terrain</label>
            <button type="button" className="button secondary" onClick={()=>box?changeBox(null):setPlacing(!placing)}>
              {box?'Remove test keep-out':placing?'Cancel placement':'Place test keep-out'}</button>
            {placing&&<p>Click the map to center a 2 × 2 m keep-out. This only affects simulation.</p>}
            <p>{strategy==='resume'?'A new trip from the charger skips saved swaths and prioritizes the oldest remaining passes.':
              strategy==='next'?'Cut the whole area again, prioritizing never-cut and then older grass.':
              'Trips start at the charger. Save progress during playback to test a map edit.'}
              {' '}Saving a fresh trial or new cycle replaces the active cut. Battery stops are excluded.</p>
          </>:<p>Moving observations only. Gaps and time between recordings are skipped. Each segment stays inside this work area.</p>}
          <button className="button primary" disabled={placing&&pattern!=='recorded'} type="submit">{busy?'Calculating…':pattern==='recorded'?'Load recorded tracks':'Run simulation'}</button>
        </fieldset>
        {notice&&<p role="status">{notice}</p>}
        {error&&<p role="alert">{error}</p>}
        <p>{yard.samples.toLocaleString()} saved samples · {yard.tiles.filter(t=>!supplemental(t.quality)).length.toLocaleString()} steady tiles across the yard{yard.speed?' · median moving speed '+yard.speed+' mm/s':''}</p>
      </form>
      <Playback place={placing&&!busy&&pattern!=='recorded'?changeBox:undefined} save={busy?undefined:save} key={area.id+':'+version+':'+selected} result={active} area={area} yard={yard} estimates={active&&!active.recorded?active.estimates:estimates}/>
    </div>
    {!!results.length&&<section className="panel sim-results">
      <h2>Compare runs</h2>
      {active&&active.trial.returned!==undefined&&<div className="sim-summary">
        <strong>{active.trial.returned?'Charger to charger':'Incomplete trip'} · {sqm(active.trial.reachable_m2)} reachable · {sqm(active.trial.missed_m2)} missed</strong>
        {active.trial.traction&&<p>Assumed grip {active.trial.traction.mu}. At unrestricted speeds the entire plan has {active.trial.traction.spin_risk_pivots} potential pivot stalls
          {' '}({active.trial.traction.steep_spin_risks} on measured slopes ≥10°) and {active.trial.traction.spin_risk_drives} drive risks.
          {' '}{active.trial.traction.unknown_spin_risks} risks use the assumed {active.trial.traction.unknown_slope}° slope.
          {' '}Slip cost on completed movements was {(active.trial.traction.slip_ms/1000).toFixed(1)} s, {(active.trial.traction.slip_mm/1000).toFixed(2)} m of excess wheel travel and {Math.round(active.trial.traction.slip_degrees)}° of lost rotation.</p>}
        {!!active.trial.saved_m2&&<p>{sqm(active.trial.saved_m2)} already cut. The new sweep overlaps {sqm(active.trial.recut_m2)} of the saved cut.</p>}
        <p>{active.trial.steep_turns} sharp pivots on slopes ≥10° · {active.trial.unknown_turns} on unknown terrain.</p>
        <p>{sqm(active.trial.inaccessible_m2)} outside modeled reach, including {sqm(active.trial.disconnected_m2)} disconnected.
          {' '}{active.trial.passes} passes, including {active.trial.cleanup_passes} finishing passes.
          {' '}{active.trial.isolated_passes} planned passes isolated.</p>
        {!!active.trial.dock_overlap_mm&&<p className="sim-dock">Station inside a stay-out zone. Only the registered docking line crosses it, for {(active.trial.dock_overlap_mm/1000).toFixed(2)} m each way with the blade off.</p>}
      </div>}
      <table><thead><tr>{['Trial','Outcome','Slowed turns','Slip delay','Elapsed','Total','Blade off','Missed','Repeat cut','Pivots ≥30°','On ≥10°','On unknown','Total turning','Measured','Estimated','Unknown'].map(t=><th key={t}>{t}</th>)}</tr></thead>
        <tbody>{results.map(({label,trial:t,skipped,recorded},i)=><tr key={i} aria-current={i===selected}>
          <td><button onClick={()=>setSelected(i)}>{label}</button>{skipped>0&&<small> · {skipped} initial spans unfitted</small>}</td>
          <td>{recorded?'Replay':t.returned?(t.missed_m2?'Grass deferred':'Returned'):t.traction?.halt?.reason==='hold'?'Held':'Stalled'}</td>
          <td>{t.traction?.limited_pivots??'—'}</td><td>{t.traction?(t.traction.slip_ms/1000).toFixed(1)+' s':'—'}</td>
          <td>{clock(t.duration_ms)}</td><td>{distance(t.distance_mm)}</td><td>{t.travel_mm===undefined?'—':distance(t.travel_mm)}</td>
          <td>{sqm(t.missed_m2)}</td><td>{sqm(t.repeated_m2)}</td><td>{t.turns?.toLocaleString()??'—'}</td><td>{t.steep_turns??'—'}</td><td>{t.unknown_turns??'—'}</td><td>{Math.round(t.turn_tenths/10).toLocaleString()}°</td>
          {[t.measured_mm,t.estimated_mm,t.unknown_mm].map((n,k)=><td key={k}>{recorded?'—':pct(n,t.distance_mm)}</td>)}
        </tr>)}</tbody></table>
      <p>Missed grass uses a 240 mm simulated cutter and a 400 mm planning inset. Repeat cut counts each additional sweep. Total turning includes small steering changes. Terrain percentages use distance. Recorded tracks can span multiple sessions.</p>
    </section>}
  </>
}

export default function Simulation(){
  const [yard,setYard]=useState<Yard|null>(null),[error,setError]=useState(''),[generation,setGeneration]=useState(0)
  useEffect(()=>{
    let active=true
    void api<Yard>('simulation/yard').then(y=>{if(active)setYard(y)}).catch(e=>{if(active)setError(e.message)})
    return ()=>{active=false}
  },[generation])
  return <main className="simulator">
    <div className="sim-line"><NavLink to="/overview"><ArrowLeft size={16}/> RoboMower</NavLink><span className="eyebrow">SIMULATION ONLY · NO MOWER COMMANDS</span></div>
    <div className="sim-line"><h1>Yard simulator</h1>
      <button className="button secondary" disabled={!yard&&!error} onClick={()=>{setYard(null);setError('');setGeneration(n=>n+1)}}><RefreshCw size={15}/>Reload yard</button></div>
    <p>Saved EPOS geometry and tilt · Experimental ARM pattern controller and logger · Husqvarna navigation is not emulated.</p>
    <SatelliteRecoveryPanel/>
    <StationRecoveryPanel/>
    <WheelExperimentPanel/>
    <BorderExperimentPanel/>
    {error?<p role="alert">{error}</p>:yard?<Lab yard={yard}/>:<p role="status">Reading saved tracks and terrain…</p>}
  </main>
}
