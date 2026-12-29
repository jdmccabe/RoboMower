/** PC simulation only. No command, authentication or mower-state interface. */
import {areaClearance,MAP_ROUNDING_MARGIN_MM,length,edgeDistanceSquared,extent} from './routeClearance.ts'
import {prepareWorkArea} from './workAreaGeometry.ts'
import {confirmPosition,type Observation} from './satelliteRecovery.ts'
import {agreesWithFix,SYNTHETIC_REPLAY_MODEL as model,type ReplayFix} from './deadReckoningReplay.ts'
import type {MapFeature} from './SiteMapView'

export const stationCases={
  observed:'Evening stop · charger interface interruption',
  unreliable:'Earlier stop · unreliable fix',
  isolated:'Verified docking-only loss',
  direct:'Yard example · straight shortcut',
  detour:'Yard example · verified detour',
  restored:'Signal returns and fault clears',
  near:'Route enters docking zone',
  wire:'Wire-dependent installation',
  home:'Travelling home',
  mowing:'Mowing interrupted',
  low:'Insufficient docking reserve',
  stop:'Physical STOP active',
  blade:'Blade turning',
  blocked:'Keep-out across route',
  stale:'Stale position reports',
  reflected:'Inconsistent fixes',
  drift:'Position lost during travel',
  obstacle:'Obstacle during travel',
  repeated:'Second fault during travel',
  stalled:'Wheels turn without progress',
  lateStop:'STOP during travel',
  slow:'Slow progress past deadline',
  arrival:'Arrival unconfirmed',
} as const
export type StationCase=keyof typeof stationCases
type Evidence={
  objective:'Maintenance'|'Home'|'Mow'; boundary:'virtual'|'wire'|'unknown'
  fault:number; station:'dockOnly'|'restored'|'unknown'|'chargerInterruption'; priorAttempts:number
  interlocksClear:boolean; bladeRpm:number; clearPath:boolean; remainingWh:number
}
const speed=200, tick=250, maxTravelMs=50000, dockZone=6000
const reserveWh=5, watts=30
const radius=model.bodyRadiusMm+MAP_ROUNDING_MARGIN_MM+50+
  speed*model.reactionMs/1000+speed**2/(2*model.brakingMmS2)

// A green station LED or a position fix does not classify the cause.
// "dockOnly" is a synthetic independent diagnosis, unavailable on the mower.
export function stationHold(e:Evidence) {
  if(e.objective!=='Maintenance')return 'Only maintenance transit is eligible'
  if(e.station==='chargerInterruption')return 'Charger interface interrupted · station fault not isolated'
  if(e.interlocksClear!==true)return 'STOP or interlock unresolved'
  if(e.bladeRpm!==0)return 'Blade stop unverified'
  if(e.priorAttempts!==0)return 'Attempt already used'
  if(e.boundary!=='virtual')return 'Independent virtual boundary required'
  if(e.clearPath!==true)return 'Path obstructed or unknown'
  if(!Number.isFinite(e.remainingWh)||e.remainingWh<reserveWh+watts*maxTravelMs/3600000)return 'Preserve docking reserve'
  if(e.fault===161&&e.station==='dockOnly')return null
  if(e.fault===0&&e.station==='restored')return null
  return e.fault===161?'Station fault not isolated':'Fault and station evidence disagree'
}

const fix=(x:number):ReplayFix=>({point:[x,0],headingDeg:90,headingErrorDeg:1,
  positionErrorMm:31,sameFrame:true,reliable:true})
const box=(id:string,kind:MapFeature['kind'],a:number,b:number):MapFeature=>
  ({id,label:id,kind,shape:'polygon',points:[[a,-1100],[b,-1100],[b,1100],[a,1100]]})

type Point=[number,number]
export type StationLayout={area:MapFeature;features:MapFeature[];path:Point[];dock:Point;headingDeg:number}
export function stationRoute({area,features,path,dock,headingDeg}:StationLayout){
  if(path.length<2||!Number.isFinite(headingDeg)||Math.abs(headingDeg)>180||![...path,dock].every(p=>p.length===2&&p.every(Number.isSafeInteger))){
    throw Error('Invalid station route geometry')
  }
  const {allowed,originX,originY}=prepareWorkArea(area,features)
  const geometry=areaClearance(allowed)
  const local=([x,y]:Point)=>({x:x-originX,y:y-originY})
  const tower=local(dock)
  const legs:{start:number;end:number;turnMs:number}[]=[]
  let distance=0,turnMs=0,hold:string|null=null
  for(let i=1;i<path.length;i++){
    const a=local(path[i-1]),b=local(path[i])
    if(!length(a,b))throw Error('Station route has a duplicate point')
    const heading=Math.atan2(b.y-a.y,b.x-a.x)*180/Math.PI
    const turn=Math.abs((heading-headingDeg+540)%360-180)
    const pivot=Math.ceil(turn/30*1000)
    legs.push({start:distance,end:distance+length(a,b),turnMs:pivot})
    headingDeg=heading
    distance+=length(a,b)
    turnMs+=pivot
    if(edgeDistanceSquared(a,b,extent(a,b),{a:tower,b:tower,bounds:extent(tower,tower)})<=(dockZone+radius)**2){
      hold='Route too close to dock'
    }
    if(!geometry.inside(a)||!geometry.clear(a,b,radius))hold='Route crosses boundary or exclusion'
  }
  const travelMs=legs.reduce((total,l)=>total+Math.ceil((l.end-l.start)*1000/speed),turnMs)
  if(!hold&&travelMs>maxTravelMs)hold='Route exceeds time budget'
  return {hold,legs,distance,travelMs}
}

function fixture(scenario:StationCase):StationLayout{
  // Straight synthetic transport lane, independent of the private yard map.
  // For the near case both endpoints are outside the zone but its middle intersects it.
  const yardExample=scenario==='direct'||scenario==='detour'
  const end:Point=[yardExample?9309:9300,0]
  const path:Point[]=scenario==='detour'?[[0,0],[6516,600],end]:[[0,0],end]
  const area=box('Transit','work_area',-1200,end[0]+1200)
  const features:MapFeature[]=[]
  if(scenario==='blocked')features.push(box('Exclusion','stay_out',4500,4600))
  if(yardExample){
    area.points=[[-1200,-1800],[10500,-1800],[10500,1800],[-1200,1800]]
    features.push({...box('Keep-out','stay_out',6800,6900),points:[[6800,-1200],[6900,-1200],[6900,-256],[6800,-256]]})
  }
  return {area,features,path,dock:scenario==='near'?[4650,5200]:[0,34000],headingDeg:yardExample?57.5:0}
}

export function simulateStationRecovery(scenario:StationCase,policy:'conditional'|'wait'='conditional',layout=fixture(scenario)){
  if(!Object.hasOwn(stationCases,scenario))throw Error('Unknown station fault scenario')
  const evidence:Evidence={
    objective:scenario==='home'?'Home':scenario==='mowing'?'Mow':'Maintenance',
    boundary:scenario==='wire'?'wire':'virtual',fault:161,
    station:scenario==='observed'?'chargerInterruption':
      scenario==='unreliable'||scenario==='restored'?'unknown':'dockOnly',
    priorAttempts:0,interlocksClear:scenario!=='stop',bladeRpm:scenario==='blade'?2200:0,
    clearPath:true,remainingWh:scenario==='low'?5.1:20,
  }
  const route=stationRoute(layout)
  // x is distance along the accepted polyline, including partial last steps.
  const goal=route.distance
  let ms=0,x=0,attempts=0,spentWh=0
  const timeline:{ms:number;phase:string}[]=[]
  const note=(phase:string)=>timeline.push({ms,phase})
  const finish=(reason:string,completed=false)=>{
    note(reason)
    return {reason,completed,ms,x,goal,attempts,spentWh,timeline,policy,objective:evidence.objective}
  }
  const advance=(time:number,power:number)=>{
    ms+=time
    spentWh+=power*time/3600000
  }
  note('Fault 161 · stopped')
  if(policy==='wait'){
    advance(60000,8)
    return finish('Waiting for local action')
  }
  const verify=(at:number,arrival=false)=>{
    const obs:Observation[]=[]
    for(const offset of [3,-4,2]){
      advance(500,8)
      const sample=fix(at+offset+(scenario==='reflected'&&offset===-4?900:0))
      sample.reliable=scenario!=='unreliable'
      obs.push({timeMs:ms-(scenario==='stale'?1000:0),trusted:sample.reliable,
        stopped:!(arrival&&scenario==='arrival'),fix:sample})
    }
    return confirmPosition(fix(at),obs,ms)
  }
  if(scenario==='observed'){
    note('Trusted fix at stop · 79 mm reported accuracy')
    return finish(stationHold(evidence)??'Missing cause evidence')
  }
  if(!verify(0))return finish('No fresh, consistent stopped fixes')
  note('Three consistent stationary fixes')
  if(scenario==='restored'){
    advance(2000,8)
    evidence.station='restored'
    evidence.fault=0
    note('Station signal recovered and fault cleared')
    if(!verify(0))return finish('Position unconfirmed after wait')
  }
  const hold=stationHold(evidence)??route.hold
  if(hold)return finish(hold)
  attempts++
  note('One blade-off transit attempt')
  const started=ms
  for(const leg of route.legs){
    if(leg.turnMs){
      if(ms-started+leg.turnMs>maxTravelMs)return finish('Travel timeout')
      note(leg.start?'Turn around keep-out':'Align with route')
      advance(leg.turnMs,watts)
    }
    while(x<leg.end){
      const velocity=scenario==='slow'?100:speed
      const dt=Math.min(tick,Math.ceil((leg.end-x)*1000/velocity))
      if(ms-started+dt>maxTravelMs)return finish('Travel timeout')
      if(evidence.remainingWh-spentWh-watts*dt/3600000<reserveWh)return finish('Preserve docking reserve')
      const late=x>=3000
      if(late&&scenario==='obstacle')evidence.clearPath=false
      if(late&&scenario==='lateStop')evidence.interlocksClear=false
      if(late&&scenario==='repeated')evidence.priorAttempts=attempts
      const interrupted=stationHold(evidence)
      if(interrupted)return finish(interrupted)
      const next=Math.min(x+velocity*dt/1000,leg.end)
      const measurement=fix(late&&scenario==='stalled'?x:next)
      if(late&&scenario==='drift')measurement.reliable=false
      advance(dt,watts)
      if(!agreesWithFix(fix(next),measurement))return finish('Position lost · hold')
      if(measurement.point[0]<=x)return finish('No forward progress')
      x=measurement.point[0]
    }
  }
  note('Stopped at projected endpoint')
  if(!verify(goal,true))return finish('Arrival unconfirmed')
  return finish('Parked at maintenance point',true)
}
