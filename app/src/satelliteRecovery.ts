/** PC-only experiment. Synthetic sensor and charger observations, no control interface. */
import type {MapFeature} from './SiteMapView'
import {agreesWithFix,replayDeadReckoning,SYNTHETIC_REPLAY_MODEL} from './deadReckoningReplay.ts'
import type {ReplayFix,ReplayInput,ReplayStep} from './deadReckoningReplay'

export const scenarios={
  clear:'Persistent shadow',brief:'Brief dropout',known:'Known weak spot',reflection:'Reflected fix',
  blocked:'Blocked rear path',exclusion:'New keep-out zone',edge:'Too close to edge',
  slip:'Light slip on the return',spin:'Wheel spin with ground reference',blindSpin:'Undetected common wheel spin',
  noReference:'No independent motion check',slow:'Slow observations (735 ms)',blade:'Blades still turning',
  yaw:'Uneven wheel slip',gap:'Missing sample',restart:'Restart without history',
  stale:'Long wait by wall',lost:'No fix after retreat',low:'Low battery',stop:'STOP active',
  noCharge:'Dock without charge',falseReturn:'False fix after retreat',lateBlock:'Obstacle during retreat'
} as const
export type Scenario=keyof typeof scenarios
export type Objective='Home'|'Mow'|'Maintenance'
export type TrialOptions={scenario:Scenario;objective:Objective;depthMm:number}
export const defaultTrial:TrialOptions={scenario:'clear',objective:'Home',depthMm:400}
const stepMs=100, speed=200, deadlineMs=60000
const dockX=-3000
const traceModel={...SYNTHETIC_REPLAY_MODEL,wheelErrorMmS:6,yawDriftDegS:.75,
  maxDisagreementMmS:60,maxHeadingErrorDeg:32,maxPositionErrorMm:350,maxIntervalMs:250,
  maxElapsedMs:9500,maxDistanceMm:1800,imu:{maxResidualDegS:10,driftDegS:1}}
const box=(id:string,left:number,right:number,kind:MapFeature['kind']='work_area'):MapFeature=>
  ({id,label:id,kind,shape:'polygon',points:[[left,-1100],[right,-1100],[right,1100],[left,1100]]})
const fixAt=(x:number):ReplayFix=>({point:[x,0],headingDeg:90,positionErrorMm:30,headingErrorDeg:2,reliable:true,sameFrame:true})
const step=(endMs:number,v:number):ReplayStep=>({endMs,leftMmS:v,rightMmS:v,driverMmS:v,imuTurnDeg:0})

// An incoherent or stale burst must never turn a single fix into a restart.
export type Observation={timeMs:number;trusted:boolean;stopped:boolean;fix:ReplayFix}
export function confirmPosition(estimate:ReplayInput['anchor'],observations:Observation[],nowMs:number){
  const recent=observations.slice(-3)
  if(recent.length!==3||!Number.isSafeInteger(nowMs)||nowMs<recent[2].timeMs||nowMs-recent[2].timeMs>250)return false
  return recent.every(({timeMs,trusted,stopped,fix},i)=>{
    const dt=i?timeMs-recent[i-1].timeMs:500
    return Number.isSafeInteger(timeMs)&&timeMs>=0&&dt>=400&&dt<=750&&trusted===true&&stopped===true&&
      fix.positionErrorMm>0&&fix.positionErrorMm<=50&&fix.headingErrorDeg>0&&fix.headingErrorDeg<=3&&
      agreesWithFix(estimate,fix)&&recent.slice(0,i).every(prior=>agreesWithFix(prior.fix,fix))
  })
}

// Only motion evidence is passed here. Never use the hidden position or the
// cause of the simulated outage to decide that the lane is safe.
type Evidence={continuousHistory:boolean;ageMs:number;interlocked:boolean;bladeRpm:number|null;
  groundReference:boolean;rearClear:boolean;remainingWh:number}
export function recoveryHold(e:Evidence){
  if(e.interlocked!==false)return 'STOP active'
  if(e.bladeRpm!==0)return 'Blades not confirmed stopped'
  if(e.continuousHistory!==true)return 'No continuous position history'
  if(!Number.isFinite(e.ageMs)||e.ageMs<0||e.ageMs>=traceModel.maxElapsedMs)return 'Last trusted pose expired'
  if(e.groundReference!==true)return 'No independent motion check'
  if(e.rearClear!==true)return 'Rear path unverified'
  // Protect 4 Wh plus two minutes of docking at 30 W and a full retreat.
  if(!Number.isFinite(e.remainingWh)||e.remainingWh<4+1+30*traceModel.maxElapsedMs/3600000)return 'Preserve docking reserve'
  return null
}

// The virtual receiver sees the physical position. Only its observations
// reach the consistency check. Wheel integration never uses simulator truth.
function receive(scenario:Scenario,x:number,ms:number,index:number):Observation{
  const reflected=scenario==='reflection'||(scenario==='falseReturn'&&x<=0)
  const trusted=reflected||(scenario==='brief'&&ms>=500)||(x<=0&&scenario!=='lost')
  return {timeMs:ms,trusted,stopped:true,fix:fixAt(x+(reflected?900:0)+[4,-5,2][index])}
}

export function simulateRecovery(options:TrialOptions,policy:'recover'|'wait'='recover'){
  const {scenario,objective,depthMm}=options
  if(!Object.hasOwn(scenarios,scenario)||!['Home','Mow','Maintenance'].includes(objective)||
      !Number.isInteger(depthMm)||depthMm<100||depthMm>1000||depthMm%20)throw Error('Invalid signal-loss fixture')
  const wallX=scenario==='edge'?depthMm+480:1900
  const area=box('Lawn',-4000,wallX)
  const features=[area]
  if(scenario==='exclusion')features.push(box('Exclusion',-850,-600,'stay_out'))
  const anchor=fixAt(0)
  const trace=(steps:ReplayStep[])=>replayDeadReckoning({area,features,anchor,model:traceModel,steps,clearRadiusMm:1950})
  const timeline:{ms:number;phase:string}[]=[]
  const event=(phase:string)=>timeline.push({ms,phase})
  const inbound=Array.from({length:depthMm/20},(_,i)=>step((i+1)*stepMs,speed))
  let ms=0,x=0,reverseMm=0,attempts=0,spentWh=0,untrustedMs=0
  let fixes=0,positionVerified=false,completed=false,charging=false
  let errorMm:number|null=null
  let track=trace([])
  const battery=scenario==='low'?7:35
  // Comparison budgets only. The power figures and reserve are illustrative.
  const advance=(duration:number,watts:number)=>{
    ms+=duration;spentWh+=duration*watts/3600000
    if(!positionVerified)untrustedMs+=duration
  }
  const finish=(reason:string)=>{
    event(reason)
    // Minimum remaining margin along the accepted straight trace, including
    // the stopping envelope. The fixture is a rectangular lane with y=0.
    const marginMm=Math.min(...track.points.map((p,i)=>{
      const a=track.points[Math.max(0,i-1)].point[0],b=p.point[0]
      return Math.min(1100,wallX-Math.max(a,b),Math.min(a,b)+(scenario==='exclusion'?600:4000),
        track.clearRadiusMm-Math.max(Math.abs(a),Math.abs(b)))-p.stopRadiusMm
    }))
    return {reason,timeline,objective,policy,elapsedMs:ms,untrustedMs,spentWh,attempts,reverseMm,fixes,
      positionVerified,completed,charging,errorMm,track,battery,actualX:x,marginMm,wallX}
  }
  const resume=(verified:ReplayFix,avoided=false)=>{
    positionVerified=true
    event(avoided?'Avoided known reception shadow':'Three consistent fixes')
    if(objective!=='Home'){
      // This lab ends at handoff and never starts a blade or claims area coverage.
      return finish('Ready to resume '+objective)
    }
    // The fixture has a single straight home lane on the good side of the
    // shadow. Check it again with the current obstacles before simulating travel.
    let pose=verified
    for(let leg=0;leg<24&&pose.point[0]>dockX;leg++){
      // Only bound drift between successive trusted fixes. Each new
      // observation must agree with the propagated estimate before use.
      const distance=Math.min(200,pose.point[0]-dockX)
      const observed=fixAt(x-distance)
      const segment=Array.from({length:5},(_,i)=>step(100*(i+1),-distance*2))
      segment[4].fix=observed
      const home=replayDeadReckoning({area,features,anchor:pose,clearRadiusMm:1500,model:traceModel,steps:segment})
      if(home.reason!=='fix_consistent')return finish('Home route blocked')
      advance(home.last.elapsedMs,30)
      x-=distance
      pose=observed
    }
    if(Math.abs(x-dockX)>30)return finish('Dock not reached')
    event('Dock reached')
    advance(2000,8)
    charging=scenario!=='noCharge'
    completed=charging
    return finish(charging?'Charging confirmed':'Charge unconfirmed')
  }
  if(scenario==='known'&&policy==='recover')return resume(anchor,true)
  event('Position trust lost')
  const evidence:Evidence={continuousHistory:scenario!=='restart',ageMs:scenario==='stale'?22*60000:0,
    interlocked:scenario==='stop',bladeRpm:scenario==='blade'?1200:0,groundReference:scenario!=='noReference',
    rearClear:scenario!=='blocked',remainingWh:battery*.5}
  const initial=recoveryHold(evidence)
  if(initial)return finish(initial)
  if(scenario==='slow')inbound[0].endMs=735
  track=trace(inbound)
  x=speed*track.last.elapsedMs/1000
  advance(track.last.elapsedMs,30)
  if(track.reason!=='trace_complete')return finish('Approach rejected · '+track.reason)
  event('Stopped with blades off')
  // Give transient loss a chance to clear without spending a retreat attempt.
  const samples:Observation[]=[]
  const still=[...inbound]
  for(let i=0;i<15;i++){
    advance(stepMs,8)
    still.push(step(ms,0))
    if(i%5===4)samples.push(receive(scenario,x,ms,samples.length))
  }
  track=trace(still)
  if(track.reason!=='trace_complete')return finish('Estimate expired')
  if(confirmPosition(track.last,samples,ms)){
    fixes=3;errorMm=Math.abs(track.last.point[0]-samples[2].fix.point[0]);return resume(samples[2].fix)
  }
  if(samples.some(s=>s.trusted))return finish('Conflicting fixes')
  if(policy==='wait'){advance(deadlineMs-ms,8);return finish('Still searching')}
  const hold=recoveryHold({...evidence,ageMs:ms,remainingWh:evidence.remainingWh-spentWh})
  if(hold)return finish(hold)

  // Last trusted point x=0. The previously traversed clear lane extends
  // another 100 mm into good reception. Plan the entire sweep including
  // the stopped verification interval before admitting any reverse motion.
  const target=-100
  const count=Math.ceil((track.last.point[0]-target)/20)
  const planned=Array.from({length:count+15},(_,i)=>step(ms+(i+1)*stepMs,i<count?-speed:0))
  const plan=trace([...still,...planned])
  if(plan.reason!=='trace_complete')return finish('Hold · '+plan.reason)
  attempts++
  event('Reverse on inbound track')
  const measured=[...still]
  const checks:Observation[]=[]
  for(let i=0;i<planned.length;i++){
    const moving=i<count
    const read={...planned[i]}
    if(scenario==='lateBlock'&&i===3)return finish('Stop · path obstructed')
    if(i===2&&scenario==='gap')read.imuTurnDeg=null
    if(moving&&scenario==='yaw')read.imuTurnDeg=3
    if(moving){
      // In blindSpin even the reported driver speed follows the spinning
      // wheels. Heading cannot independently resolve translation.
      const progress=scenario==='spin'||scenario==='blindSpin'?0:scenario==='slip'?19.2:20
      if(scenario!=='blindSpin')read.driverMmS=-progress*1000/stepMs
      x-=progress
      reverseMm+=progress
    }
    advance(stepMs,moving?30:8)
    measured.push(read)
    track=trace(measured)
    if(track.reason!=='trace_complete')return finish('Stop · '+track.reason)
    if(i===count-1)event('Stopped for verification')
    if(!moving&&(i-count)%5===4){
      const obs=receive(scenario,x,ms,checks.length)
      checks.push(obs)
      if(obs.trusted&&agreesWithFix(track.last,obs.fix))fixes++
    }
  }
  if(!confirmPosition(track.last,checks,ms))return finish('No verified fix · stay stopped')
  errorMm=Math.abs(track.last.point[0]-checks[2].fix.point[0])
  return resume(checks[2].fix)
}
