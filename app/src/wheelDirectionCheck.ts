import {signedHeadingDelta,SYNTHETIC_REPLAY_MODEL,validPose} from './deadReckoningReplay.ts'
import type {ReplayInput,ReplayStep} from './deadReckoningReplay'

export type SavedMotionWindow = {
  id:string;sample_index:number;started_at:string;speed_read_span_ms:number;anchor:ReplayInput['anchor'];step:ReplayStep;
}

type Sign = -1|0|1
type Directions = {travel:Sign;turn:Sign}
type Agreement = 'agrees'|'conflicts'|'unclear'
type WheelSigns = {left:-1|1;right:-1|1}

const conventions = [
  {id:'reported',label:'As reported',left:1,right:1},
  {id:'left-inverted',label:'Left sign inverted',left:-1,right:1},
  {id:'right-inverted',label:'Right sign inverted',left:1,right:-1},
  {id:'both-inverted',label:'Both signs inverted',left:-1,right:-1},
] as const

const RAD=Math.PI/180
const MAX_TURN_DEG=90
const unknown:Directions={travel:0,turn:0}
const sign=(value:number,margin:number):Sign=>value>margin?1:value< -margin?-1:0
const validInterval=(ms:number)=>Number.isSafeInteger(ms)&&ms>0&&ms<=SYNTHETIC_REPLAY_MODEL.maxIntervalMs
const agreement=(observed:Sign,predicted:Sign):Agreement=>!observed||!predicted?'unclear':observed===predicted?'agrees':'conflicts'

function recordedDirections({anchor,step}:SavedMotionWindow):Directions {
  const fix=step.fix
  if (!validInterval(step.endMs) || !fix || fix.reliable!==true || fix.sameFrame!==true || !validPose(anchor) || !validPose(fix)) return unknown
  const turn=signedHeadingDelta(fix.headingDeg,anchor.headingDeg)
  const turnError=anchor.headingErrorDeg+fix.headingErrorDeg
  if (Math.abs(turn)+turnError>MAX_TURN_DEG) return unknown

  const east=fix.point[0]-anchor.point[0],north=fix.point[1]-anchor.point[1]
  const heading=(anchor.headingDeg+turn/2)*RAD
  const along=east*Math.sin(heading)+north*Math.cos(heading)
  // Rotate the projection axis within the heading margin and allow both position errors.
  const headingError=Math.max(anchor.headingErrorDeg,fix.headingErrorDeg)*RAD
  const alongError=anchor.positionErrorMm+fix.positionErrorMm+2*Math.hypot(east,north)*Math.sin(headingError/2)
  return {travel:sign(along,alongError),turn:sign(turn,turnError)}
}

function wheelDirections({step}:SavedMotionWindow,signs:WheelSigns):Directions {
  const {wheelErrorMmS,maxWheelMmS,wheelTrackMm}=SYNTHETIC_REPLAY_MODEL
  const {leftMmS,rightMmS}=step
  if (!validInterval(step.endMs) || leftMmS===null || rightMmS===null ||
      !Number.isInteger(leftMmS) || !Number.isInteger(rightMmS) ||
      Math.abs(leftMmS)>maxWheelMmS || Math.abs(rightMmS)>maxWheelMmS) return unknown
  const left=leftMmS*signs.left,right=rightMmS*signs.right
  const clockwise=left-right
  const maxTurn=(Math.abs(clockwise)+2*wheelErrorMmS)*step.endMs/1000/wheelTrackMm/RAD
  if (maxTurn>MAX_TURN_DEG) return unknown
  return {travel:sign((left+right)/2,wheelErrorMmS),turn:sign(clockwise,2*wheelErrorMmS)}
}

export function checkWheelDirection(window:SavedMotionWindow,signs:WheelSigns=conventions[0]) {
  const observed=recordedDirections(window),predicted=wheelDirections(window,signs)
  return {observed,predicted,agreement:{travel:agreement(observed.travel,predicted.travel),turn:agreement(observed.turn,predicted.turn)}}
}

export function compareWheelSigns(windows:SavedMotionWindow[]) {
  const timed=windows.flatMap(window=>{
    const start=Date.parse(window.started_at)
    // The browser rounds the start and duration to milliseconds.
    return Number.isFinite(start)&&validInterval(window.step.endMs)?[{start,end:start+window.step.endMs+1,window}]:[]
  })
  const separate=timed.filter((entry,index)=>!timed.some((other,otherIndex)=>
    index!==otherIndex && entry.start<other.end && other.start<entry.end))
  return {
    comparedWindows:separate.length,excludedWindows:windows.length-separate.length,
    conventions:conventions.map(convention=>{
      const travel={agrees:0,conflicts:0,unclear:0},turn={agrees:0,conflicts:0,unclear:0}
      for (const {window} of separate) {
        const check=checkWheelDirection(window,convention)
        travel[check.agreement.travel]++
        turn[check.agreement.turn]++
      }
      return {id:convention.id,label:convention.label,travel,turn}
    }),
  }
}
