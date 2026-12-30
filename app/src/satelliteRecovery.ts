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
  noCharge:'Dock without charge',falseReturn:'False fix after retreat',lateBlock:'Obstacle during retreat',
  bias:'Three reflected fixes after retreat',lateStop:'STOP during retreat',lateLift:'Lift during fix verification',
  homeLost:'EPOS lost again on way home',homeBias:'Reflected fix on way home',
  homePoor:'Poor accuracy on way home',
  homeStop:'STOP on way home',homeObstacle:'Obstacle on way home',homeReserve:'Battery falls on way home'
} as const
export type Scenario=keyof typeof scenarios
export type Objective='Home'|'Mow'|'Maintenance'
export type TrialOptions={scenario:Scenario;objective:Objective;depthMm:number}
export const defaultTrial:TrialOptions={scenario:'clear',objective:'Home',depthMm:400}
const stepMs=100, speed=200, deadlineMs=60000
const dockX=-3000
const speedHome=400,capacityWh=50
const traceModel={...SYNTHETIC_REPLAY_MODEL,wheelErrorMmS:6,yawDriftDegS:.75,
  maxDisagreementMmS:60,maxHeadingErrorDeg:32,maxPositionErrorMm:350,maxIntervalMs:250,
  maxElapsedMs:9500,maxDistanceMm:1800,imu:{maxResidualDegS:10,driftDegS:1}}
const box=(id:string,left:number,right:number,kind:MapFeature['kind']='work_area'):MapFeature=>
  ({id,label:id,kind,shape:'polygon',points:[[left,-1100],[right,-1100],[right,1100],[left,1100]]})
const fixAt=(x:number):ReplayFix=>({point:[x,0],headingDeg:90,positionErrorMm:30,headingErrorDeg:2,reliable:true,sameFrame:true})
const step=(endMs:number,v:number):ReplayStep=>({endMs,leftMmS:v,rightMmS:v,driverMmS:v,imuTurnDeg:0})

// An incoherent or stale burst must never turn a single fix into a restart.
export type Observation={timeMs:number;trusted:boolean;stopped:boolean;fix:ReplayFix}
type TravelBound={minX:number;maxX:number}
const accurate=(fix:ReplayFix)=>fix.positionErrorMm>0&&fix.positionErrorMm<=50&&
  fix.headingErrorDeg>0&&fix.headingErrorDeg<=3
export function confirmPosition(estimate:ReplayInput['anchor'],observations:Observation[],nowMs:number,
  ground?:TravelBound){
  const recent=observations.slice(-3)
  if(recent.length!==3||!Number.isSafeInteger(nowMs)||nowMs<recent[2].timeMs||nowMs-recent[2].timeMs>250)return false
  return recent.every(({timeMs,trusted,stopped,fix},i)=>{
    const dt=i?timeMs-recent[i-1].timeMs:500
    return Number.isSafeInteger(timeMs)&&timeMs>=0&&dt>=400&&dt<=750&&trusted===true&&stopped===true&&
      accurate(fix)&&
      agreesWithFix(estimate,fix)&&(!ground||(fix.point[0]+fix.positionErrorMm>=ground.minX&&
        fix.point[0]-fix.positionErrorMm<=ground.maxX))&&
      recent.slice(0,i).every(prior=>agreesWithFix(prior.fix,fix))
  })
}

// Independent longitudinal check for this east-facing straight lane. Use the
// initial heading bound and accumulated inertial drift for the speed projection.
// The virtual ground sensor has a separate +/-6 mm/s error assumption. Never
// substitute a speed calculated from the two drive wheels on real hardware.
export function groundEstimate(anchor:ReplayInput['anchor'],steps:ReplayStep[]):TravelBound|null{
  if(anchor.headingDeg!==90||!steps.length)return null
  let last=0,minX=anchor.point[0]-anchor.positionErrorMm,maxX=anchor.point[0]+anchor.positionErrorMm
  for(const {endMs,driverMmS,imuTurnDeg} of steps){
    const interval=endMs-last
    if(driverMmS==null||!Number.isFinite(driverMmS)||Math.abs(driverMmS)>traceModel.maxWheelMmS||
        !Number.isSafeInteger(endMs)||interval<=0||interval>traceModel.maxIntervalMs||
        endMs>traceModel.maxElapsedMs||imuTurnDeg!==0)return null
    const angle=anchor.headingErrorDeg+traceModel.imu.driftDegS*endMs/1000
    if(!Number.isFinite(angle)||angle<0||angle>traceModel.maxHeadingErrorDeg)return null
    const cos=Math.cos(angle*Math.PI/180)
    const lo=driverMmS-6,hi=driverMmS+6
    minX+=Math.min(lo,lo*cos)*interval/1000
    maxX+=Math.max(hi,hi*cos)*interval/1000
    last=endMs
  }
  return {minX,maxX}
}

// Only motion evidence is passed here. Never use the hidden position or the
// cause of the simulated outage to decide that the lane is safe.
type Evidence={continuousHistory:boolean;ageMs:number;interlocked:boolean;bladeRpm:number|null;
  groundReference:boolean;rearClear:boolean;remainingWh:number}
export function recoveryHold(e:Evidence,homeDistanceMm=0){
  if(e.interlocked!==false)return 'STOP active'
  if(e.bladeRpm!==0)return 'Blades not confirmed stopped'
  if(e.continuousHistory!==true)return 'No continuous position history'
  if(!Number.isFinite(e.ageMs)||e.ageMs<0||e.ageMs>=traceModel.maxElapsedMs)return 'Last trusted pose expired'
  if(e.groundReference!==true)return 'No independent motion check'
  if(e.rearClear!==true)return 'Rear path unverified'
  // Reserve 8% of the fixture pack, two minutes of docking, the retreat
  // budget and the remaining home leg at half nominal speed.
  if(!Number.isFinite(homeDistanceMm)||homeDistanceMm<0)return 'Home distance unverified'
  const required=capacityWh*.08+1+30*(traceModel.maxElapsedMs/1000+2*homeDistanceMm/speedHome)/3600
  if(!Number.isFinite(e.remainingWh)||e.remainingWh<required)return 'Preserve docking reserve'
  return null
}

// The virtual receiver sees the physical position. Only its observations
// reach the consistency check. Wheel integration never uses simulator truth.
function receive(scenario:Scenario,x:number,ms:number,index:number):Observation{
  const reflected=scenario==='reflection'||(scenario==='falseReturn'&&x<=0)
  const trusted=reflected||(scenario==='brief'&&ms>=500)||(x<=0&&scenario!=='lost')
  const bias=reflected?900:scenario==='bias'&&x<=0?170:0
  return {timeMs:ms,trusted,stopped:true,fix:fixAt(x+bias+[4,-5,2][index])}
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
  const evidence:Evidence={continuousHistory:scenario!=='restart',ageMs:scenario==='stale'?22*60000:0,
    interlocked:scenario==='stop',bladeRpm:scenario==='blade'?1200:0,groundReference:scenario!=='noReference',
    rearClear:scenario!=='blocked',remainingWh:battery*capacityWh/100}
  // Observations belong to the simulated sensors. The policy never sees
  // actual position, the selected failure case or the hidden traction state.
  const check=(phase:'approach'|'retreat'|'verify'|'home',tick:number,remainingMm:number)=>{
    const home=phase==='home'
    if(phase==='retreat'&&tick===3&&scenario==='lateBlock')evidence.rearClear=false
    if(phase==='retreat'&&tick===3&&scenario==='lateStop')evidence.interlocked=true
    if(phase==='verify'&&tick===4&&scenario==='lateLift')evidence.interlocked=true
    if(home&&tick===7){
      if(scenario==='homeStop')evidence.interlocked=true
      if(scenario==='homeObstacle')evidence.rearClear=false
      if(scenario==='homeReserve')evidence.remainingWh=capacityWh*.09
    }
    const reason=recoveryHold({...evidence,ageMs:home?0:Math.max(ms,evidence.ageMs),
      remainingWh:evidence.remainingWh-spentWh},remainingMm)
    return reason==='STOP active'&&scenario==='lateLift'?'Lift active':reason
  }
  const approachBound=depthMm-dockX+traceModel.maxPositionErrorMm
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
      positionVerified,completed,charging,errorMm,track,battery,actualX:x,marginMm,wallX,
      remainingPercent:100*(evidence.remainingWh-spentWh)/capacityWh}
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
      const remaining=pose.point[0]-dockX
      const distance=Math.min(speedHome*.5,remaining)
      const segment=Array.from({length:5},(_,i)=>step(stepMs*(i+1),-distance*2))
      const input={area,features,anchor:pose,clearRadiusMm:1500,model:traceModel,steps:segment}
      if(replayDeadReckoning(input).reason!=='trace_complete')return finish('Home route blocked')
      for(let i=0;i<segment.length;i++){
        const reason=check('home',leg*segment.length+i,remaining+pose.positionErrorMm)
        if(reason)return finish('Home held · '+reason)
        advance(stepMs,30)
        x-=distance/segment.length
      }
      // Generate reception after simulated travel. A missing or contradictory
      // report cannot undo travel already spent or authorize another leg.
      const observed=fixAt(x+(leg===1&&scenario==='homeBias'?900:0))
      if(leg===1&&scenario==='homeLost')observed.reliable=false
      if(leg===1&&scenario==='homePoor')observed.positionErrorMm=120
      if(!accurate(observed)){
        positionVerified=false
        return finish('Home held · insufficient fix accuracy')
      }
      segment[4].fix=observed
      if(replayDeadReckoning(input).reason!=='fix_consistent'){
        positionVerified=false
        return finish(observed.reliable?'Home held · conflicting fix':'Home held · EPOS lost again')
      }
      pose=observed
    }
    if(Math.abs(pose.point[0]-dockX)>30)return finish('Dock not reached')
    event('Dock reached')
    advance(2000,8)
    charging=scenario!=='noCharge'
    completed=charging
    return finish(charging?'Charging confirmed':'Charge unconfirmed')
  }
  const initial=check('approach',0,approachBound)
  if(initial)return finish(initial)
  if(scenario==='known'&&policy==='recover')return resume(anchor,true)
  event('Position trust lost')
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
  const stationaryBound=groundEstimate(anchor,still)
  if(stationaryBound&&confirmPosition(track.last,samples,ms,stationaryBound)){
    fixes=3;errorMm=Math.abs(track.last.point[0]-samples[2].fix.point[0]);return resume(samples[2].fix)
  }
  if(samples.some(s=>s.trusted))return finish('Conflicting fixes')
  if(policy==='wait'){advance(deadlineMs-ms,8);return finish('Still searching')}
  const hold=check('retreat',0,approachBound)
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
    const reason=check(moving?'retreat':'verify',moving?i:i-count,approachBound)
    if(reason)return finish('Stop · '+reason)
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
  const bound=groundEstimate(anchor,measured)
  if(!bound||!confirmPosition(track.last,checks,ms,bound)){
    if(bound&&confirmPosition(track.last,checks,ms))return finish('Fix conflicts with measured ground travel')
    return finish('No verified fix · stay stopped')
  }
  errorMm=Math.abs(track.last.point[0]-checks[2].fix.point[0])
  return resume(checks[2].fix)
}
