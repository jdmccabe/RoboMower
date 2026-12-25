import {buildContourPreview} from './contourPreview.ts'
import {buildStripePreview} from './stripePreview.ts'
import {prepareWorkArea} from './workAreaGeometry.ts'
import {areaClearance} from './routeClearance.ts'
import {motionChords} from './routeMotion.ts'
import type {MapFeature} from './SiteMapView'

type Point=[number,number]
export type Pattern='recorded'|'contours'|'stripes'
export type Yard={
  progress?:number;dock?:Point;entry?:Point;revision:number; features:MapFeature[]; speed:number|null; samples:number
  tiles:{x_mm:number;y_mm:number;slope_deg:number;quality:string;observations:number;downhill?:{bearing_deg:number}|null}[]
  cell_mm:number;tracks:[number,number,number][][]
}
// Travel start (after pivot), end, endpoints, heading, speed, slope and source flags.
export type Leg=[number,number,number,number,number,number,number,number,number|null,number]
export type GripEvent={x:number;y:number;time:number;phase:'drive'|'pivot';source:'measured'|'estimated'|'unknown'
  slope:number;load:number;command:number;requested:number;slip:number}
type Traction={
  ground:string;control:boolean;mu:number;unknown_slope:number;limited_pivots:number;limited_drives:number
  slip_pivots:number;slip_drives:number;peak_loss:number;slip_ms:number;slip_mm:number;slip_degrees:number
  spin_risk_pivots:number;spin_risk_drives:number;steep_spin_risks:number;unknown_spin_risks:number
  hotspots:GripEvent[];halt:null|GripEvent&({reason:'spin'}|{reason:'hold';hazard_x:number;hazard_y:number;lead_mm:number})
}
export type Detours={tiles:[number,number,'blocked'|'straight'][];shifted:[number,number,number,number][]
  diversions:number;backouts:number;crossings:number;deferred?:Point[][]}
export type Trial={detours?:Detours;followup?:Trial;deferred_only?:boolean;traction?:Traction|null;trace:Leg[];duration_ms:number;distance_mm:number;measured_mm?:number;estimated_mm?:number;unknown_mm?:number;
  runs:number;pivot_ms:number;turn_tenths:number;turns?:number;travel_mm?:number;cut_mm?:number
  trial_id?:string;complete?:boolean;saved_m2?:number;recut_m2?:number
  steep_turns?:number;unknown_turns?:number;steep_turn_tenths?:number
  returned?:boolean;passes?:number;cleanup_passes?:number;isolated_passes?:number;dock_overlap_mm?:number
  reachable_m2?:number;inaccessible_m2?:number;disconnected_m2?:number;missed_m2?:number;repeated_m2?:number}
export function testMap(yard:Yard,box:[number,number]|null):Yard {
  if(!box)return yard
  const [x,y]=box
  const zone:MapFeature={kind:'stay_out',id:'trial-box',label:'Test keep-out',shape:'polygon',
    points:[[x-1000,y-1000],[x+1000,y-1000],[x+1000,y+1000],[x-1000,y+1000]]}
  return {...yard,features:[...yard.features,zone]}
}

export const transit=16,docking=32,cleanup=64,returning=128,backing=1024
export function phase(flags:number,done=false){
  if(done)return 'At charger'
  if(flags&backing)return 'Backing up'
  if(flags&returning)return flags&docking?'Docking':'Returning'
  if(flags&docking)return 'Undocking'
  if(flags&transit)return 'Travelling'
  return flags&cleanup?'Finishing passes':'Mowing'
}
export const supplemental=(quality:string)=>['track','consensus','estimated','provisional'].includes(quality)

export function patternRuns(area:MapFeature,features:MapFeature[],pattern:Exclude<Pattern,'recorded'>,spacing:number,bearing:number) {
  if(!Number.isInteger(spacing)||spacing<150||spacing>1000||!Number.isFinite(bearing)||bearing<0||bearing>180)
    throw new Error('Choose 150–1000 mm spacing and a bearing between 0° and 180°.')
  if(pattern==='contours'){
    // Closed offset rings allow pivot turns. The host connects these passes with the blade off.
    const preview=buildContourPreview(area,features,400,spacing)
    if(preview.limited)throw new Error('Contour limit reached. Increase the spacing.')
    return {runs:preview.loops.map(loop=>[...loop,loop[0]]),skipped:0}
  }
  const {allowed,originX,originY}=prepareWorkArea(area,features)
  const stripes=buildStripePreview(allowed,spacing,bearing,{clearanceMm:395,turnRadiusMm:250})
  const runs=stripes.motion.map(motions=>{
    const run:Point[]=[]
    for(const motion of motions)for(const p of motionChords(motion).points){
      const x=Math.round(p.x+originX),y=Math.round(p.y+originY)
      if(run.at(-1)?.[0]!==x||run.at(-1)?.[1]!==y)run.push([x,y])
    }
    return run
  })
  return {runs,skipped:stripes.unfittedSpans}
}

export function recordedTrial(area:MapFeature,yard:Yard):Trial {
  const {allowed,originX,originY}=prepareWorkArea(area,yard.features)
  const geometry=areaClearance(allowed)
  const trace:Leg[]=[]
  let now=0,distance=0,runs=0,turns=0
  for (const track of yard.tracks) {
    let last:number|null=null
    for(let i=1;i<track.length;i++){
      const [x,y,t]=track[i-1],[u,v,end]=track[i],dt=end-t
      const a={x:x-originX,y:y-originY},b={x:u-originX,y:v-originY}
      if(dt<=0||!geometry.inside(a)||!geometry.inside(b)||!geometry.clear(a,b,0)){last=null;continue}
      const heading=Math.round(Math.atan2(u-x,v-y)*1800/Math.PI)
      const span=Math.hypot(u-x,v-y)
      if(last===null)runs++
      else turns+=Math.abs((heading-last+5400)%3600-1800)
      trace.push([now,now+dt,x,y,u,v,heading,Math.round(span*1000/dt),null,last===null?7:6])
      distance+=span;now+=dt;last=heading
    }
  }
  if(!trace.length)throw new Error('No continuous moving records in this area. Try a planned pattern.')
  return {trace,duration_ms:now,distance_mm:distance,runs,turn_tenths:turns,pivot_ms:0}
}

export function sampleAt(trace:Leg[],time:number) {
  let i=0,hi=trace.length-1
  while(i<hi){
    const mid=(i+hi)>>1
    if(trace[mid][1]<time)i=mid+1
    else hi=mid
  }
  const [start,end,x,y,u,v,heading,speed,slope,flags]=trace[i]
  const t=Math.max(0,Math.min(1,(time-start)/(end-start)))
  const prior=trace[i-1]
  const turn=prior?(heading-prior[6]+5400)%3600-1800:0
  const angle=time<start&&prior&&start>prior[1]?prior[6]+turn*(time-prior[1])/(start-prior[1]):heading
  return {i,x:x+(u-x)*t,y:y+(v-y)*t,heading:angle/10,speed:time<start?0:speed,slope:slope===null?null:slope/10,flags}
}

// Re-sample the trace at the onboard survey interval. Use a shared virtual
// clock and never interpolate across separate runs. Include run endpoints.
export function virtualVisits(trace:Leg[],size:number) {
  const visits=new Map<string,{x:number;y:number;times:number[]}>()
  let next=0,prev=0
  function record(x:number,y:number,time:number){
    const east=Math.floor(x/size)*size,north=Math.floor(y/size)*size
    const key=east+','+north
    let cell=visits.get(key)
    if(!cell){cell={x:east,y:north,times:[]};visits.set(key,cell)}
    cell.times.push(time)
  }
  for(let i=0;i<trace.length;i++){
    const [start,end,x,y,u,v,,,,flags]=trace[i]
    if(flags&1)next=prev
    while(next<=end){
      const t=Math.max(0,(next-start)/(end-start))
      record(x+t*(u-x),y+t*(v-y),next)
      next+=2500
    }
    if(!trace[i+1]||(trace[i+1][9]&1))record(u,v,end)
    prev=end
  }
  return [...visits.values()]
}

export function trackPath(trace:Leg[],end=trace.length,mode?:'cut'|'travel'|'home') {
  let pen=false
  let path=''
  for(let i=0;i<end;i++){
    const leg=trace[i]
    const kind=leg[9]&returning?'home':leg[9]&transit?'travel':'cut'
    if(mode&&mode!==kind){pen=false;continue}
    if((leg[9]&1)||!pen)path+='M'+leg[2]+' '+leg[3]
    pen=true
    path+='L'+leg[4]+' '+leg[5]
  }
  return path
}
