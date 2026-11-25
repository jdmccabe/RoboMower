import type {Point64} from 'clipper2-ts'
import {length} from './routeClearance.ts'

export type RouteLine = {kind:'line'; a:Point64; b:Point64}
export type RouteArc = {kind:'arc'; a:Point64; b:Point64; center:Point64; radiusMm:number; angle:number}
export type RouteLink = {kind:'link'; a:Point64; b:Point64; control1:Point64; control2:Point64}
export type RouteMotion = RouteLine | RouteArc | RouteLink
export type ClearanceCheck = (a:Point64,b:Point64,radiusMm:number)=>boolean

const EPS=1e-7
const dot=(a:Point64,b:Point64)=>a.x*b.x+a.y*b.y
const cross=(a:Point64,b:Point64)=>a.x*b.y-a.y*b.x

function direction(x:number,y:number):Point64|null {
  const span=Math.hypot(x,y)
  return Number.isFinite(span) && span>EPS ? {x:x/span,y:y/span} : null
}

export function motionDirection(motion:RouteMotion,endpoint:'start'|'end'='start'):Point64|null {
  const {a,b}=motion
  if (motion.kind==='arc') {
    const point=endpoint==='start'?a:b
    const sign=Math.sign(motion.angle)
    return direction((motion.center.y-point.y)*sign,(point.x-motion.center.x)*sign)
  }
  const from=motion.kind==='link' && endpoint==='end'?motion.control2:a
  const to=motion.kind==='link' && endpoint==='start'?motion.control1:b
  return direction(to.x-from.x,to.y-from.y)
}

export function tangentArc(point:Point64,incoming:Point64,outgoing:Point64,radiusMm:number):RouteArc {
  const angle=Math.atan2(cross(incoming,outgoing),dot(incoming,outgoing))
  const setback=radiusMm*Math.tan(Math.abs(angle)/2),sign=Math.sign(angle)
  const a={x:point.x-incoming.x*setback,y:point.y-incoming.y*setback}
  const b={x:point.x+outgoing.x*setback,y:point.y+outgoing.y*setback}
  return {kind:'arc',a,b,center:{x:a.x-incoming.y*sign*radiusMm,y:a.y+incoming.x*sign*radiusMm},radiusMm,angle}
}

export function fitForwardPolyline(points:Point64[],radiusMm:number,clearanceMm:number,clear:ClearanceCheck):RouteMotion[]|null {
  const vertices=points.filter((point,index)=>index===0 || length(point,points[index-1])>EPS)
  const directions:Point64[]=[]
  for (let i=1;i<vertices.length;i++) {
    const a=vertices[i-1],b=vertices[i],unit=direction(b.x-a.x,b.y-a.y)
    if (!unit) return null
    directions.push(unit)
  }
  const arcs:(RouteArc|null)[]=[null]
  for (let i=1;i<directions.length;i++) {
    const arc=tangentArc(vertices[i],directions[i-1],directions[i],radiusMm)
    arcs.push(Math.abs(arc.angle)<=EPS?null:arc)
  }
  arcs.push(null)
  const motion:RouteMotion[]=[]
  for (const [i,unit] of directions.entries()) {
    const arc=arcs[i+1],a=arcs[i]?.b??vertices[i],b=arc?.a??vertices[i+1]
    const forward=dot({x:b.x-a.x,y:b.y-a.y},unit)
    if (forward<-EPS) return null
    if (forward>EPS) {
      if (!clear(a,b,clearanceMm)) return null
      motion.push({kind:'line',a,b})
    }
    if (arc) {
      if (!motionClear(arc,clear,clearanceMm)) return null
      motion.push(arc)
    }
  }
  return motion.length?motion:null
}

export function secondDerivativeBound(motion:RouteArc|RouteLink) {
  if (motion.kind==='arc') return motion.radiusMm*motion.angle**2
  const {a,b,control1:p,control2:q}=motion
  return 6*Math.max(Math.hypot((q.x-p.x)-(p.x-a.x),(q.y-p.y)-(p.y-a.y)),
    Math.hypot((b.x-q.x)-(q.x-p.x),(b.y-q.y)-(q.y-p.y)))
}

function curvePoint(motion:RouteArc|RouteLink,t:number) {
  const {a,b}=motion
  if (motion.kind==='arc') {
    const {center,radiusMm,angle}=motion
    const heading=Math.atan2(a.y-center.y,a.x-center.x)+t*angle
    return {x:center.x+Math.cos(heading)*radiusMm,y:center.y+Math.sin(heading)*radiusMm}
  }
  const {control1:p,control2:q}=motion, s=1-t
  return {
    x:s**3*a.x+3*s*s*t*p.x+3*s*t*t*q.x+t**3*b.x,
    y:s**3*a.y+3*s*s*t*p.y+3*s*t*t*q.y+t**3*b.y,
  }
}

export function motionChords(motion:RouteMotion) {
  const {a,b}=motion
  if (motion.kind==='line') return {points:[a,b],paddingMm:0}
  // A bound on the second derivative keeps each curve within 1 mm of its chords.
  const bound=secondDerivativeBound(motion)
  const pieces=Math.max(1,Math.ceil(Math.sqrt(bound/8)))
  const points=[a]
  for (let i=1;i<pieces;i++) points.push(curvePoint(motion,i/pieces))
  points.push(b)
  return {points,paddingMm:bound/(8*pieces**2)}
}

export function motionClear(motion:RouteMotion,clear:ClearanceCheck,radiusMm:number) {
  const {points,paddingMm}=motionChords(motion)
  return points.every((point,index)=>index===0 || clear(points[index-1],point,radiusMm+paddingMm))
}
