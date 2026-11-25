import {getBounds, simplifyPath, trimCollinear} from 'clipper2-ts'
import type {Paths64, Point64, Rect64} from 'clipper2-ts'
import {areaClearance, length, MAP_ROUNDING_MARGIN_MM, overlaps, RouteGeometryLimit, samePoint} from './routeClearance.ts'
import {motionClear, secondDerivativeBound, tangentArc} from './routeMotion.ts'
import type {ClearanceCheck, RouteLine, RouteLink, RouteMotion} from './routeMotion.ts'

export type ContourTurnOptions = {turnRadiusMm:number; clearanceMm:number}
export type ContourRing = {level:number; points:Point64[]}
export type ContourRun = {loops:number; motion:RouteMotion[]}
export type ContourRunPlan = {origin:Point64; runs:ContourRun[]; unroutedLoops:number; limited:boolean}

type Leg = {line:RouteLine; index:number; direction:Point64; span:number}
type Port = {leg:Leg; offset:number; point:Point64}
type Pass = {level:number; motion:RouteMotion[]; legs:Leg[]; bounds:Rect64}

const MAX_PASSES = 256
const MAX_VERTICES = 8_000
const MAX_LINK_PAIRS = 200_000
const MIN_ALIGNMENT = Math.cos(5*Math.PI/180)

const subtract = (a:Point64,b:Point64) => ({x:a.x-b.x,y:a.y-b.y})
const advance = (a:Point64,direction:Point64,mm:number) => ({x:a.x+direction.x*mm,y:a.y+direction.y*mm})
const normal = (p:Point64) => ({x:-p.y,y:p.x})
const dot = (a:Point64,b:Point64) => a.x*b.x+a.y*b.y
function unit(a:Point64,b:Point64) {
  const span=length(a,b)
  return {x:(b.x-a.x)/span,y:(b.y-a.y)/span}
}

function roundedPass(ring:ContourRing,radiusMm:number,geometry:ReturnType<typeof areaClearance>,clearanceMm:number):Pass|null {
  const {points}=ring
  if (points.length<3) return null
  const directions=points.map((point,i)=>unit(point,points[(i+1)%points.length]))
  const corners=points.map((point,i)=>tangentArc(point,directions[(i+points.length-1)%points.length],directions[i],radiusMm))
  const first=corners[0].b
  if (!geometry.inside({x:Math.round(first.x),y:Math.round(first.y)})) return null
  const motion:RouteMotion[]=[], legs:Leg[]=[]
  for (let i=0;i<points.length;i++) {
    const arc=corners[(i+1)%points.length]
    const line:RouteLine={kind:'line',a:corners[i].b,b:arc.a}
    const direction=directions[i], span=dot(subtract(line.b,line.a),direction)
    if (!(span>0.00001) || !geometry.clear(line.a,line.b,clearanceMm)) return null
    legs.push({line,index:motion.length,direction,span})
    motion.push(line)
    if (!motionClear(arc,geometry.clear,clearanceMm)) return null
    motion.push(arc)
  }
  return {level:ring.level,motion,legs,bounds:getBounds(points)}
}

function portAt(leg:Leg,offset:number):Port {
  const point=offset===leg.span?leg.line.b:advance(leg.line.a,leg.direction,offset)
  return {leg,offset,point}
}

function forwardLink(from:Port,to:Port,runMm:number,radiusMm:number,clear:ClearanceCheck,clearanceMm:number):RouteLink|null {
  const {point:a,leg:{direction}}=from, {point:b}=to
  const control1=advance(a,direction,runMm/3), control2=advance(b,to.leg.direction,-runMm/3)
  const u=subtract(control1,a), v=subtract(control2,control1), w=subtract(b,control2)
  // The derivative lies in the convex hull of these three velocity vectors.
  const minForward=3*Math.min(dot(u,direction),dot(v,direction),dot(w,direction))
  const link:RouteLink={kind:'link',a,b,control1,control2}
  if (minForward<=0 || secondDerivativeBound(link)*radiusMm>minForward**2) return null
  return motionClear(link,clear,clearanceMm)?link:null
}

function appendLap(run:ContourRun,pass:Pass,start:Port) {
  const {index,line}=start.leg
  if (!samePoint(start.point,line.b)) run.motion.push({...line,a:start.point})
  run.motion.push(...pass.motion.slice(index+1),...pass.motion.slice(0,index))
  if (!samePoint(line.a,start.point)) run.motion.push({...line,b:start.point})
  run.loops++
}

export function buildContourRuns(allowed:Paths64,rings:ContourRing[],spacingMm:number,origin:Point64,
    {turnRadiusMm,clearanceMm}:ContourTurnOptions):ContourRunPlan {
  if (!Number.isInteger(turnRadiusMm) || turnRadiusMm<50 || turnRadiusMm>3000 ||
      !Number.isInteger(clearanceMm) || clearanceMm<50 || clearanceMm>3000) {
    throw new Error('Use a minimum turn radius and clearance of 0.05–3 m.')
  }
  const result:ContourRunPlan={origin,runs:[],unroutedLoops:rings.length,limited:false}
  if (rings.length>MAX_PASSES) return {...result,limited:true}
  // Remove offset quantization detail before fitting turns. The changed path must pass full clearance checks.
  const toleranceMm=Math.min(10,spacingMm/20)
  const simplified=rings.map(ring=>({...ring,points:trimCollinear(simplifyPath(ring.points,toleranceMm,true))}))
  if (simplified.reduce((count,ring)=>count+ring.points.length,0)>MAX_VERTICES) return {...result,limited:true}
  const geometry=areaClearance(allowed)
  const margin=clearanceMm+MAP_ROUNDING_MARGIN_MM
  const run=Math.ceil(Math.sqrt(6*spacingMm*turnRadiusMm)*1.15)
  const runLengths=[run,Math.ceil(run*1.5)]
  const maxLateral=1.5*spacingMm+MAP_ROUNDING_MARGIN_MM
  const reach=Math.ceil(Math.hypot(runLengths[1],maxLateral))
  const passes:Pass[]=[]
  const levels=new Map<number,Pass[]>()
  const visited=new Set<Pass>()
  let checked=0

  function nextLink(pass:Pass,entry:Port|null) {
    let best:{from:Port; to:Port; target:Pass; link:RouteLink}|null=null
    const {left,top,right,bottom}=pass.bounds
    const reachable={left:left-reach,top:top-reach,right:right+reach,bottom:bottom+reach}
    for (const target of levels.get(pass.level+1)??[]) {
      if (visited.has(target) || !overlaps(reachable,target.bounds)) continue
      for (const leg of entry?[entry.leg]:pass.legs) {
        for (const next of target.legs) {
          if (++checked>MAX_LINK_PAIRS) throw new RouteGeometryLimit()
          const alignment=dot(leg.direction,next.direction)
          if (alignment<MIN_ALIGNMENT) continue
          const targetStart=dot(subtract(next.line.a,leg.line.a),leg.direction)
          const from=entry??portAt(leg,Math.max(0,targetStart))
          if (from.offset>leg.span) continue
          for (const runMm of runLengths) {
            const offset=(from.offset+runMm-targetStart)/alignment
            if (offset<0 || offset>next.span) continue
            if (best && next.span-offset<=best.to.leg.span-best.to.offset) continue
            const to=portAt(next,offset)
            const lateral=Math.abs(dot(subtract(to.point,from.point),normal(leg.direction)))
            if (lateral>maxLateral) continue
            const link=forwardLink(from,to,runMm,turnRadiusMm,geometry.clear,margin)
            if (link) {
              best={from,to,target,link}
              break
            }
          }
        }
      }
    }
    return best
  }

  try {
    for (const ring of simplified) {
      const pass=roundedPass(ring,turnRadiusMm,geometry,margin)
      if (!pass) continue
      passes.push(pass)
      const level=levels.get(pass.level)??[]
      level.push(pass)
      levels.set(pass.level,level)
    }
    for (const seed of passes) {
      if (visited.has(seed)) continue
      const route:ContourRun={loops:0,motion:[]}
      result.runs.push(route)
      let pass=seed, entry:Port|null=null
      for (;;) {
        visited.add(pass)
        const link=nextLink(pass,entry)
        appendLap(route,pass,entry??link?.from??portAt(pass.legs[0],0))
        if (!link) break
        route.motion.push(link.link)
        pass=link.target
        entry=link.to
      }
    }
    result.unroutedLoops=rings.length-visited.size
    return result
  } catch (error) {
    if (error instanceof RouteGeometryLimit) return {...result,runs:[],unroutedLoops:rings.length,limited:true}
    throw error
  }
}
