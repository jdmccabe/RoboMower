import type {MapFeature} from './SiteMapView'
import {prepareWorkArea} from './workAreaGeometry.ts'
import {areaClearance,length,MAP_ROUNDING_MARGIN_MM} from './routeClearance.ts'

type Point = [number,number]
type Pose = {point:Point;headingDeg:number;positionErrorMm:number;headingErrorDeg:number}
type ReplayFix = Pose & {reliable:boolean;sameFrame:boolean}
export type ReplayStep = {endMs:number;leftMmS:number|null;rightMmS:number|null;driverMmS:number|null;fix?:ReplayFix}
type ReplayModel = {
  wheelTrackMm:number;bodyRadiusMm:number;reactionMs:number;brakingMmS2:number;
  wheelErrorMmS:number;yawDriftDegS:number;turnErrorFraction:number;slipFraction:number;
  maxDisagreementMmS:number;maxWheelMmS:number;maxIntervalMs:number;maxElapsedMs:number;maxDistanceMm:number;
  maxPositionErrorMm:number;maxHeadingErrorDeg:number;
}
export type ReplayInput = {area:MapFeature;features:MapFeature[];anchor:Pose;clearRadiusMm:number;steps:ReplayStep[];model:ReplayModel}
type ReplayPoint = Pose & {elapsedMs:number;travelMm:number;stopRadiusMm:number}
type Reason = 'trace_complete'|'work_area_clearance'|'clearance_unknown'|'telemetry_gap'|'motion_unavailable'|
  'inconsistent_motion'|'time_limit'|'distance_limit'|'uncertainty_limit'|'fix_consistent'|'fix_inconsistent'
export type DeadReckoningReplay = {points:ReplayPoint[];last:ReplayPoint;reason:Reason;attemptedMs:number;clearRadiusMm:number;fix:ReplayFix|null}

// These assumptions define the PC fixture, not a measured vehicle profile.
export const SYNTHETIC_REPLAY_MODEL:ReplayModel = {
  wheelTrackMm:400,bodyRadiusMm:450,reactionMs:250,brakingMmS2:500,
  wheelErrorMmS:20,yawDriftDegS:1,turnErrorFraction:.12,slipFraction:.04,
  maxDisagreementMmS:120,maxWheelMmS:1500,maxIntervalMs:500,maxElapsedMs:10000,maxDistanceMm:6000,
  maxPositionErrorMm:1500,maxHeadingErrorDeg:65,
}

const RAD=Math.PI/180
const inRange=(value:number,min:number,max:number)=>Number.isFinite(value) && value>=min && value<=max
const normalized=(degrees:number)=>((degrees%360)+360)%360
export const signedHeadingDelta=(heading:number,reference:number)=>normalized(heading-reference+180)-180

export function validPose(pose:Pose) {
  return Array.isArray(pose.point) && pose.point.length===2 && pose.point.every(axis=>inRange(axis,-1e10,1e10)) &&
    inRange(pose.headingDeg,0,360) && inRange(pose.positionErrorMm,0,10000) && inRange(pose.headingErrorDeg,0,180)
}

function validate(input:ReplayInput) {
  if (!validPose(input.anchor) || !inRange(input.clearRadiusMm,0,100000) || input.steps.length>500) {
    throw new Error('Use a valid replay anchor, clear radius and at most 500 motion intervals.')
  }
  const m=input.model
  if (!inRange(m.wheelTrackMm,100,2000) || !inRange(m.bodyRadiusMm,50,2000) || !inRange(m.reactionMs,0,2000) ||
      !inRange(m.brakingMmS2,20,10000) || !inRange(m.wheelErrorMmS,0,500) || !inRange(m.yawDriftDegS,0,30) ||
      !inRange(m.turnErrorFraction,0,1) || !inRange(m.slipFraction,0,1) || !inRange(m.maxDisagreementMmS,0,1000) ||
      !inRange(m.maxWheelMmS,1,2000) || !inRange(m.maxIntervalMs,10,2000) || !inRange(m.maxElapsedMs,10,30000) ||
      !inRange(m.maxDistanceMm,1,50000) || !inRange(m.maxPositionErrorMm,1,10000) || !inRange(m.maxHeadingErrorDeg,1,180)) {
    throw new Error('The replay model has a missing or unsupported limit.')
  }
}

function agreesWithFix(estimate:ReplayPoint,fix:ReplayFix) {
  if (fix.sameFrame!==true || !validPose(fix)) return false
  const headingDelta=Math.abs(signedHeadingDelta(estimate.headingDeg,fix.headingDeg))
  const separation=Math.hypot(estimate.point[0]-fix.point[0],estimate.point[1]-fix.point[1])
  return separation<=estimate.positionErrorMm+fix.positionErrorMm && headingDelta<=estimate.headingErrorDeg+fix.headingErrorDeg
}

export function replayDeadReckoning(input:ReplayInput):DeadReckoningReplay {
  validate(input)
  const {area,features,anchor,clearRadiusMm,steps,model}=input
  const {allowed,originX,originY}=prepareWorkArea(area,features)
  const geometry=areaClearance(allowed)
  const seed={x:Math.round(anchor.point[0])-originX,y:Math.round(anchor.point[1])-originY}
  if (![seed.x,seed.y].every(axis=>Number.isSafeInteger(axis) && Math.abs(axis)<=1e7)) {
    throw new Error('The replay anchor is outside the supported map extent.')
  }
  let position=seed,theta=(90-anchor.headingDeg)*RAD
  let headingError=anchor.headingErrorDeg*RAD,positionError=anchor.positionErrorMm
  const footprint=model.bodyRadiusMm+MAP_ROUNDING_MARGIN_MM
  const points:ReplayPoint[]=[{...anchor,point:[seed.x+originX,seed.y+originY],elapsedMs:0,travelMm:0,stopRadiusMm:footprint+positionError}]
  let last=points[0]
  const finish=(reason:Reason,attemptedMs=last.elapsedMs,fix:ReplayFix|null=null):DeadReckoningReplay=>
    ({points,last,reason,attemptedMs,clearRadiusMm,fix})
  if (positionError>model.maxPositionErrorMm || anchor.headingErrorDeg>model.maxHeadingErrorDeg) return finish('uncertainty_limit')
  if (!geometry.inside(seed) || !geometry.clear(seed,seed,last.stopRadiusMm)) return finish('work_area_clearance')
  if (last.stopRadiusMm>=clearRadiusMm) return finish('clearance_unknown')

  for (const step of steps) {
    const startMs=last.elapsedMs,intervalMs=step.endMs-startMs
    if (!Number.isSafeInteger(step.endMs) || intervalMs<=0 || intervalMs>model.maxIntervalMs) {
      return finish('telemetry_gap',Number.isFinite(step.endMs)?Math.max(startMs,step.endMs):startMs)
    }
    const {leftMmS:left,rightMmS:right,driverMmS:driver}=step
    const max=model.maxWheelMmS
    if (left===null || right===null || driver===null || ![left,right,driver].every(speed=>inRange(speed,-max,max))) {
      return finish('motion_unavailable',step.endMs)
    }
    const speed=(left+right)/2
    if (Math.abs(speed-driver)>model.maxDisagreementMmS) return finish('inconsistent_motion',step.endMs)
    const yawRate=(right-left)/model.wheelTrackMm
    const yawErrorRate=2*model.wheelErrorMmS/model.wheelTrackMm+model.yawDriftDegS*RAD+Math.abs(yawRate)*model.turnErrorFraction
    const upperSpeed=Math.max(Math.abs(left),Math.abs(right))+model.wheelErrorMmS+Math.abs(speed)*model.slipFraction
    const brake=upperSpeed*model.reactionMs/1000+upperSpeed**2/(2*model.brakingMmS2)
    const parts=Math.ceil(Math.max(intervalMs/100,Math.abs(yawRate)*intervalMs/1000/(10*RAD)))
    const dt=intervalMs/parts/1000
    for (let part=1;part<=parts;part++) {
      const elapsedMs=startMs+intervalMs*part/parts
      if (elapsedMs>model.maxElapsedMs) return finish('time_limit',elapsedMs)
      const distance=Math.abs(speed)*dt,travelMm=last.travelMm+distance
      if (travelMm>model.maxDistanceMm) return finish('distance_limit',elapsedMs)
      const turn=yawRate*dt,nextTheta=theta+turn
      const nextHeadingError=Math.min(Math.PI,headingError+yawErrorRate*dt)
      const nextPositionError=positionError+model.wheelErrorMmS*dt+distance*(model.slipFraction+2*Math.sin(nextHeadingError/2))
      if (nextPositionError>model.maxPositionErrorMm || nextHeadingError/RAD>model.maxHeadingErrorDeg) {
        return finish('uncertainty_limit',elapsedMs)
      }

      const chordScale=Math.abs(turn)<1e-8 ? speed*dt : speed*dt*Math.sin(turn/2)/(turn/2)
      const midpoint=theta+turn/2
      const next={x:position.x+chordScale*Math.cos(midpoint),y:position.y+chordScale*Math.sin(midpoint)}
      // Check the full arc by padding its chord with the sagitta and the largest stopping radius.
      const sagitta=Math.abs(turn)<1e-8 ? 0 : 2*Math.abs(speed/yawRate)*Math.sin(turn/4)**2
      const stopRadius=footprint+nextPositionError+brake,sweep=stopRadius+sagitta
      if (!geometry.clear(position,next,sweep)) return finish('work_area_clearance',elapsedMs)
      if (Math.max(length(seed,position),length(seed,next))+sweep>=clearRadiusMm) return finish('clearance_unknown',elapsedMs)

      last={point:[next.x+originX,next.y+originY],headingDeg:normalized(90-nextTheta/RAD),positionErrorMm:nextPositionError,
        headingErrorDeg:nextHeadingError/RAD,elapsedMs,travelMm,stopRadiusMm:stopRadius}
      points.push(last)
      position=next;theta=nextTheta;positionError=nextPositionError;headingError=nextHeadingError
    }
    if (step.fix?.reliable===true) {
      return finish(agreesWithFix(last,step.fix)?'fix_consistent':'fix_inconsistent',last.elapsedMs,step.fix)
    }
  }
  return finish('trace_complete')
}
