import {area as signedArea,areaPaths,EndType,FillRule,getBoundsPaths,inflatePaths,intersect,JoinType,pointInPolygon,PointInPolygonResult,union} from 'clipper2-ts'
import type {Paths64,Point64} from 'clipper2-ts'
import {includePoints} from './mapGeometry.ts'
import {areaClearance,length,MAP_ROUNDING_MARGIN_MM,RouteGeometryLimit} from './routeClearance.ts'
import {fitForwardPolyline,motionChords,motionDirection} from './routeMotion.ts'
import type {RouteMotion} from './routeMotion.ts'
import {measureCutSwaths,validCutWidth} from './patternComparison.ts'
import {buildStripePreview} from './stripePreview.ts'
import {createForwardApproachPlanner} from './detourPreview.ts'
import type {ApproachRoute} from './detourPreview'
import {estimateCorridorVisit} from './corridorVisit.ts'
import type {CorridorApproachSearch,CorridorEnd,CorridorExitTarget,CorridorVisit} from './corridorVisit'
import type {ContourTurnOptions} from './contourRuns'
import type {MapFeature} from './SiteMapView'

type Point = [number,number]
type Issue = 'stay_out'|'unclassified_boundary'|'installation_point'|'waypoint_budget'
type FittedForward = {status:'fitted';points:Point[];lengthMm:number;turns:number;insetMm:number}
type ForwardIssue = {status:'conflict'|'width'|'length'|'turn_room'|'clearance'|'limit'}
type CoverageOptions = {cutWidthMm:number;stripeBearingDeg?:number;approachFrom?:CorridorEnd;estimateVisit?:boolean;finishAt?:CorridorEnd}
type CorridorOptions = ContourTurnOptions & {coverage?:CoverageOptions}
export type CorridorCut = {cutMm2:number;remainingMm2:number;passes:number;runs:number;swath:Point[][]}
export type CorridorOverlay = 'forward'|'stripes'|'visit'|'visit-exit'
type StripeCut = CorridorCut & {starts:Point[];unfittedSpans:number}
type CorridorApproach = {status:'ready';origin:Point;forward:ApproachRoute|null;stripes:ApproachRoute[]} | {status:'entry_clearance'}
type CorridorAccess = {approach?:CorridorApproach;visit?:CorridorVisit}
type CorridorCoverage = ({status:'ready';bearingDeg:number;forward:CorridorCut|null;stripeLimited:boolean;
  stripes:StripeCut|null} & CorridorAccess) | {status:'conflict'|'cutter_width'|'bearing'|'limit'}
export type GrassCorridor = {
  pathId:string;fromMm:number;throughMm:number;lengthMm:number;widthMm:number;areaMm2:number;outsideWorkAreasMm2:number;
  centerline:Point[];boundary:Point[];stayOutOverlap:Point[][];issues:Issue[];shortEdges:number;
  forward?:FittedForward|ForwardIssue;coverage?:CorridorCoverage;
}

const MAX_PATH_POINTS=4000
const MAX_CONTEXT_POINTS=10000
const MAX_OUTLINE_POINTS=2400
const ROUNDING_ALLOWANCE_MM=2
const WAYPOINT_REVIEW_SPACING_MM=300
const AREA_WAYPOINT_LIMIT=800
const MAX_FORWARD_POINTS=20_000
const MAX_STRIPE_START_MARKERS=50
const MAX_STRIPE_APPROACHES=8
const rule=FillRule.NonZero

function pathLength(points:Point[]) {
  let length=0
  for (let i=1;i<points.length;i++) length+=Math.hypot(points[i][0]-points[i-1][0],points[i][1]-points[i-1][1])
  return length
}

export function transportLengthMm(path:MapFeature) {
  return Math.round(pathLength(path.points))
}

function sliceLine(points:Point[],from:number,through:number) {
  const result:Point[]=[]
  let distance=0
  for (let i=1;i<points.length && distance<through;i++) {
    const [x,y]=points[i-1], [nextX,nextY]=points[i]
    const length=Math.hypot(nextX-x,nextY-y)
    if (!length) continue
    const first=Math.max(from,distance), last=Math.min(through,distance+length)
    if (first<last) {
      const at=(offset:number):Point=>[x+(nextX-x)*offset/length,y+(nextY-y)*offset/length]
      if (!result.length) result.push(at(first-distance))
      result.push(at(last-distance))
    }
    distance+=length
  }
  return result
}

function insetVertices(line:Point64[],insetMm:number) {
  const centerline=line.map(({x,y}):Point=>[x,y])
  return sliceLine(centerline,insetMm,pathLength(centerline)-insetMm).map(([x,y])=>({x,y}))
}

function fitCorridorForward(line:Point64[],outline:Paths64,widthMm:number,{clearanceMm,turnRadiusMm}:ContourTurnOptions,
    world:(point:Point64)=>Point):(FittedForward & {motion:RouteMotion[]})|ForwardIssue {
  const clearance=clearanceMm+MAP_ROUNDING_MARGIN_MM
  if (widthMm<=2*clearance) return {status:'width'}
  const insetMm=clearance+1
  const vertices=insetVertices(line,insetMm)
  if (vertices.length<2) return {status:'length'}
  const geometry=areaClearance(outline)
  if (!geometry.inside(vertices[0])) return {status:'clearance'}
  let boundaryFailed=false
  try {
    const motion=fitForwardPolyline(vertices,turnRadiusMm,clearance,(a,b,padding)=>{
      const clear=geometry.clear(a,b,padding)
      if (!clear) boundaryFailed=true
      return clear
    })
    if (!motion) return {status:boundaryFailed?'clearance':'turn_room'}
    const points:Point[]=[]
    let lengthMm=0,turns=0
    for (const part of motion) {
      const chords=motionChords(part).points.slice(points.length?1:0)
      if (points.length+chords.length>MAX_FORWARD_POINTS) return {status:'limit'}
      points.push(...chords.map(world))
      if (part.kind==='arc') {
        lengthMm+=part.radiusMm*Math.abs(part.angle)
        turns++
      } else lengthMm+=length(part.a,part.b)
    }
    return {status:'fitted',points,lengthMm,turns,insetMm,motion}
  } catch (error) {
    if (error instanceof RouteGeometryLimit) return {status:'limit'}
    throw error
  }
}

function corridorBearing(line:Point64[]) {
  let longest=0,bearing=0
  for (let i=1;i<line.length;i++) {
    const a=line[i-1],b=line[i],span=length(a,b)
    if (span<=longest) continue
    longest=span
    bearing=(Math.atan2(b.x-a.x,b.y-a.y)*180/Math.PI+360)%360
  }
  return bearing
}

function exitTarget(line:Point64[],end:CorridorEnd,insetMm:number,geometry:ReturnType<typeof areaClearance>):CorridorExitTarget {
  const section=line.map(({x,y}):Point=>[x,y]),span=pathLength(section)
  const outward=end==='start'?sliceLine(section,0,insetMm).reverse():sliceLine(section,span-insetMm,span)
  if (outward.length<2) return {end,target:null}
  const [[x,y],[nextX,nextY]]=outward
  const a={x,y},b={x:nextX,y:nextY}
  const fits=length(a,b)>0 && geometry.inside(a) && geometry.clear(a,a,insetMm-1)
  return {end,target:fits?{kind:'line',a,b}:null}
}

function compareCorridorAccess(line:Point64[],outline:Paths64,forward:RouteMotion[],stripes:RouteMotion[][],
    turns:ContourTurnOptions,from:CorridorEnd,world:(point:Point64)=>Point,visit?:{cutWidthMm:number;areaMm2:number;finishAt?:CorridorEnd}):CorridorAccess {
  const clearance=turns.clearanceMm+MAP_ROUNDING_MARGIN_MM
  const vertices=insetVertices(line,clearance+1)
  if (vertices.length<2) return {approach:{status:'entry_clearance'}}
  const last=vertices.length-1
  const [a,b]=from==='start'?[vertices[0],vertices[1]]:[vertices[last],vertices[last-1]]
  const departureHeading=motionDirection({kind:'line',a,b})
  const geometry=areaClearance(outline)
  if (!departureHeading || !geometry.inside(a) || !geometry.clear(a,a,clearance)) return {approach:{status:'entry_clearance'}}

  const origin=world(a)
  const plan=createForwardApproachPlanner(outline,world({x:0,y:0}),turns.clearanceMm,turns.turnRadiusMm)
  const search:CorridorApproachSearch=(point,heading,starts)=>plan(point,heading,starts.map(motion=>motion?world(motion.a):null),
    starts.map(motion=>motion?motionDirection(motion):null))
  const checked=stripes.slice(0,MAX_STRIPE_APPROACHES)
  const [toForward,...toStripes]=search(origin,departureHeading,[forward[0]??null,...checked.map(run=>run[0])])
  const result:CorridorAccess={approach:{status:'ready',origin,forward:forward.length?toForward:null,stripes:toStripes}}
  if (visit && checked.length) {
    try {
      const {cutWidthMm,areaMm2,finishAt}=visit
      const exit=finishAt?exitTarget(line,finishAt,clearance+1,geometry):undefined
      result.visit=estimateCorridorVisit({cutWidthMm,areaMm2,allowed:outline,runs:checked,entries:toStripes,origin,heading:departureHeading,
        search,turnRadiusMm:turns.turnRadiusMm,world,exit})
    } catch (error) {
      if (!(error instanceof RouteGeometryLimit)) throw error
      result.visit={status:'search_limit'}
    }
  }
  return result
}

function compareCorridorCoverage(line:Point64[],outline:Paths64,areaMm2:number,forwardMotion:RouteMotion[],
    turns:ContourTurnOptions,options:CoverageOptions,world:(point:Point64)=>Point):CorridorCoverage {
  const {cutWidthMm}=options
  if (!validCutWidth(cutWidthMm,turns.clearanceMm)) return {status:'cutter_width'}
  const bearingDeg=options.stripeBearingDeg??corridorBearing(line)
  if (!Number.isFinite(bearingDeg) || bearingDeg<0 || bearingDeg>=360) return {status:'bearing'}

  function measure(runs:RouteMotion[][],linkKind:'arc'|null):CorridorCut|null {
    if (!runs.length) return null
    const {cutMm2,passes,swath}=measureCutSwaths(outline,runs,linkKind,cutWidthMm)
    return {cutMm2,remainingMm2:Math.max(0,areaMm2-cutMm2),passes,runs:runs.length,swath:swath.map(ring=>ring.map(world))}
  }

  let forward:CorridorCut|null=null
  try {
    if (forwardMotion.length) forward=measure([forwardMotion],null)
  } catch (error) {
    if (error instanceof RouteGeometryLimit) return {status:'limit'}
    throw error
  }
  let stripes:StripeCut|null=null,stripeLimited=false
  let stripeMotion:RouteMotion[][]=[]
  try {
    const stripe=buildStripePreview(outline,cutWidthMm,bearingDeg,turns)
    const cut=measure(stripe.motion,'arc')
    const starts=stripe.motion.slice(0,MAX_STRIPE_START_MARKERS).map(run=>world(run[0].a))
    stripes=cut?{...cut,starts,unfittedSpans:stripe.unfittedSpans}:null
    stripeMotion=stripe.motion
  } catch (error) {
    if (!(error instanceof RouteGeometryLimit)) throw error
    stripeLimited=true
  }
  const access=options.approachFrom && (forward||stripes)?
    compareCorridorAccess(line,outline,forwardMotion,stripeMotion,turns,options.approachFrom,world,
      options.estimateVisit?{cutWidthMm,areaMm2,finishAt:options.finishAt}:undefined):null
  return {status:'ready',bearingDeg,forward,stripes,stripeLimited,...access}
}

export function buildGrassCorridor(path:MapFeature,features:MapFeature[],fromMm:number,throughMm:number,widthMm:number,
  installationPoints:Point[],turns?:CorridorOptions):GrassCorridor {
  if (path.kind!=='transport_path' || path.shape!=='polyline') throw new Error('Select a recognized transport path.')
  if (path.points.length>MAX_PATH_POINTS) throw new Error('This path exceeds the corridor preview complexity limit.')
  if (!Number.isInteger(widthMm) || widthMm<500 || widthMm>10000) throw new Error('Use a corridor width from 0.50 to 10 m.')
  if (turns && (!Number.isInteger(turns.turnRadiusMm) || turns.turnRadiusMm<50 || turns.turnRadiusMm>3000 ||
      !Number.isInteger(turns.clearanceMm) || turns.clearanceMm<50 || turns.clearanceMm>3000)) {
    throw new Error('Use a minimum turn radius and clearance of 0.05–3 m.')
  }
  const total=pathLength(path.points)
  if (!Number.isFinite(total) || !Number.isInteger(fromMm) || !Number.isInteger(throughMm) || fromMm<0 ||
      throughMm>Math.round(total) || throughMm-fromMm<500) {
    throw new Error('Choose a section of at least 0.50 m within the transport path.')
  }
  const section=sliceLine(path.points,fromMm,Math.min(throughMm,total))
  const originX=Math.round(section[0][0]), originY=Math.round(section[0][1])
  function local([x,y]:Point):Point64 {
    const point={x:Math.round(x)-originX,y:Math.round(y)-originY}
    if (!Object.values(point).every(axis=>Number.isSafeInteger(axis) && Math.abs(axis)<=10000000)) {
      throw new Error('The proposed corridor is outside the supported map extent.')
    }
    return point
  }
  const world=({x,y}:Point64):Point=>[x+originX,y+originY]
  const line=section.map(local).filter((p,i,points)=>i===0 || p.x!==points[i-1].x || p.y!==points[i-1].y)
  const outline=inflatePaths([line],widthMm/2,JoinType.Round,EndType.Butt,2,20)
  if (outline.length!==1 || outline[0].length<3 || Math.abs(signedArea(outline[0]))===0) {
    throw new Error('This section does not form one work-area boundary. Choose a shorter or different section.')
  }
  if (outline[0].length>MAX_OUTLINE_POINTS) throw new Error('The draft boundary exceeds the corridor preview complexity limit.')
  const bounds=getBoundsPaths(outline)
  const relevant=features.filter(feature=>{
    if (feature.kind!=='work_area' && feature.kind!=='stay_out' && feature.kind!=='other_boundary') return false
    const [left,top,right,bottom]=includePoints([Infinity,Infinity,-Infinity,-Infinity],feature.points)
    return left<=bounds.right+originX+ROUNDING_ALLOWANCE_MM && right>=bounds.left+originX-ROUNDING_ALLOWANCE_MM &&
      top<=bounds.bottom+originY+ROUNDING_ALLOWANCE_MM && bottom>=bounds.top+originY-ROUNDING_ALLOWANCE_MM
  })
  if (relevant.reduce((count,feature)=>count+feature.points.length,0)>MAX_CONTEXT_POINTS) {
    throw new Error('The map objects near this draft exceed the corridor preview complexity limit.')
  }
  function polygons(kind:'stay_out'|'work_area') {
    return union(relevant.filter(feature=>feature.kind===kind).flatMap(feature=>{
      const paths=union([feature.points.map(local)],FillRule.EvenOdd)
      if (!paths.length) throw new Error('A nearby work boundary or stay-out zone has no usable interior.')
      return paths
    }),rule)
  }
  const stayOut=polygons('stay_out')
  const paddedStayOut=inflatePaths(stayOut,ROUNDING_ALLOWANCE_MM,JoinType.Square,EndType.Polygon)
  const overlap=intersect(outline,paddedStayOut,rule)
  const areaMm2=Math.abs(areaPaths(outline))
  const currentArea=intersect(outline,polygons('work_area'),rule)
  const outsideWorkAreasMm2=Math.max(0,areaMm2-Math.abs(areaPaths(currentArea)))
  const issues:Issue[]=[]
  if (Math.abs(areaPaths(overlap))>0) issues.push('stay_out')
  if (relevant.some(feature=>feature.kind==='other_boundary')) issues.push('unclassified_boundary')
  if (installationPoints.some(([x,y])=>{
    const point={x:Math.round(x)-originX,y:Math.round(y)-originY}
    return point.x>=bounds.left && point.x<=bounds.right && point.y>=bounds.top && point.y<=bounds.bottom &&
      pointInPolygon(point,outline[0])!==PointInPolygonResult.IsOutside
  })) issues.push('installation_point')
  if (outline[0].length>AREA_WAYPOINT_LIMIT) issues.push('waypoint_budget')

  const clockwise=signedArea(outline[0])<0 ? outline[0] : [...outline[0]].reverse()
  const start=line[0]
  let first=0,closest=Infinity,shortEdges=0
  for (const [i,point] of clockwise.entries()) {
    const distance=Math.hypot(point.x-start.x,point.y-start.y)
    if (distance<closest) {first=i;closest=distance}
    const next=clockwise[(i+1)%clockwise.length]
    if (Math.hypot(point.x-next.x,point.y-next.y)<WAYPOINT_REVIEW_SPACING_MM) shortEdges++
  }
  const boundary=[...clockwise.slice(first),...clockwise.slice(0,first)].map(world)
  const draft:GrassCorridor={pathId:path.id,fromMm,throughMm,lengthMm:throughMm-fromMm,widthMm,areaMm2,outsideWorkAreasMm2,
    centerline:line.map(world),boundary,stayOutOverlap:overlap.map(ring=>ring.map(world)),issues,shortEdges}
  if (turns) {
    let forwardMotion:RouteMotion[]=[]
    const fit=issues.length?{status:'conflict'} as const:fitCorridorForward(line,outline,widthMm,turns,world)
    if (fit.status==='fitted') {
      const {motion,...forward}=fit
      forwardMotion=motion
      draft.forward=forward
    } else draft.forward=fit
    if (turns.coverage) draft.coverage=issues.length?{status:'conflict'}:
      compareCorridorCoverage(line,outline,areaMm2,forwardMotion,turns,turns.coverage,world)
  }
  return draft
}

export function makeCorridorDraft(corridor:GrassCorridor,path:MapFeature,mapSha:string,registeredAt:string,confirmed:boolean) {
  if (corridor.issues.length) throw new Error('Resolve the corridor conflicts before exporting a work-area draft.')
  if (confirmed!==true) throw new Error('Confirm the grass inside the shown boundary before exporting.')
  if (corridor.pathId!==path.id || path.kind!=='transport_path' || !/^[a-f0-9]{64}$/.test(mapSha) || !Number.isFinite(Date.parse(registeredAt))) {
    throw new Error('The draft needs the selected transport path and registered map.')
  }
  return {format:'robomower-grass-corridor-draft-v1',purpose:'appdrive_work_area_review',source_map_sha256:mapSha,
    registered_at:registeredAt,source_path:{id:path.id,label:path.label},coordinate_frame:'epos_east_north_mm',
    section_mm:{from:corridor.fromMm,through:corridor.throughMm},width_mm:corridor.widthMm,
    area_mm2:corridor.areaMm2,outside_existing_work_areas_mm2:corridor.outsideWorkAreasMm2,
    clockwise_waypoints_mm:corridor.boundary,edges_under_300_mm:corridor.shortEdges,grass_confirmed:true}
}
