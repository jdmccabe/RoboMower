import {difference,EndType,FillRule,getBoundsPaths,inflatePaths,JoinType} from 'clipper2-ts'
import type {Paths64,Point64,Rect64} from 'clipper2-ts'
import type {MapFeature} from './SiteMapView'
import type {TerrainCell} from './useTerrainSurvey'
import {prepareWorkArea} from './workAreaGeometry.ts'
import {MAX_DETOUR_CELLS_PER_SOURCE} from './faultReports.ts'
import {areaClearance,contains,edgeDistanceSquared,edges,extent,length,MAP_ROUNDING_MARGIN_MM,overlaps,RouteGeometryLimit,samePoint} from './routeClearance.ts'
import type {Edge} from './routeClearance'
import {fitForwardPolyline,motionChords,motionDirection} from './routeMotion.ts'
import type {ClearanceCheck,RouteMotion} from './routeMotion'

type Point = [number,number]
type Path = {points:Point64[];lengthMm:number}
type PathFailure = 'origin_clearance'|'endpoint_clearance'|'search_limit'
export type FittedApproach = {status:'fitted';points:Point[];lengthMm:number;turns:number}
type ApproachFit = FittedApproach | {status:'heading_needed'|'no_fit'|'search_limit'}
type ApproachTurnInput = {turnRadiusMm:number;headings:(Point64|null)[];departureHeading?:Point64}
type ApproachDeparture = {point:Point;heading:Point64}
export type ApproachRoute = {status:'clear';points:Point[];lengthMm:number;fit?:ApproachFit} | {status:PathFailure|'blocked'|'no_start'|'over_budget'}
type DirectionalSlope = {
  measuredMm:number;unknownMm:number;
  maxClimbDeg:number|null;maxDescentDeg:number|null;maxSideSlopeDeg:number|null;
}
type RouteTerrain = {nearbySteepCells:number;measuredMm:number;unknownMm:number;direction?:DirectionalSlope}
type SurveyTile = {bounds:Rect64;downhillGrade:Point|null}
type PreviewRoute = {
  points:Point[];lengthMm:number;nearbyCells:number;nearbyFaultCells:number;nearbyEpisodeCells:number;terrain:RouteTerrain|null;
}
export type DetourTerrainInput = {
  cells:TerrainCell[];cellSizeMm:number;referenceDeg:number;checkErrorDeg:number;limitDeg:number;directionReady?:boolean;
}
export type DetourGridInput = {cellSizeMm:number;origins:Point[]}
export type DetourPreview = {
  baseline:PreviewRoute|null; detour:PreviewRoute|null; flaggedCells:number;
  faults:DetourGridInput|null; episodes:DetourGridInput|null;
  terrain:{limitDeg:number;cellSizeMm:number;repeatCells:number;steepOrigins:Point[]}|null;
  status:'baseline_clear'|'detour_found'|'detour_blocked'|'baseline_blocked'|'endpoint_clearance'|'search_limit';
}

const MAX_NODES = 1024
const ARC_TOLERANCE_MM = 4
const MAX_TERRAIN_CELLS = 30000
const SLOPE_ROUNDING_MDEG = 100
const RAD_PER_DEG = Math.PI/180
const APPROACH_LEAD_SCALES = [.5,1,2,4]

const box = (r:Rect64)=>[{x:r.left,y:r.top},{x:r.right,y:r.top},{x:r.right,y:r.bottom},{x:r.left,y:r.bottom}]

function shortestPath(paths:Paths64,start:Point64,finish:Point64,clearance:number,geometry=areaClearance(paths)):Path|PathFailure|null {
  if (!paths.length) return null
  const clear=(a:Point64,b:Point64)=>geometry.clear(a,b,clearance)
  const inside=(point:Point64)=>geometry.inside(point) && clear(point,point)

  try {
    if (!inside(start)) return 'origin_clearance'
    if (!inside(finish)) return 'endpoint_clearance'
    if (samePoint(start,finish)) return {points:[start],lengthMm:0}
    if (clear(start,finish)) return {points:[start,finish],lengthMm:length(start,finish)}

    // Inset vertices supply possible bends. Every graph edge is checked against the original boundaries.
    const delta=-(clearance+ARC_TOLERANCE_MM+MAP_ROUNDING_MARGIN_MM)
    let inset=inflatePaths(paths,delta,JoinType.Round,EndType.Polygon,2,ARC_TOLERANCE_MM)
    if (inset.reduce((sum,ring)=>sum+ring.length,0)>MAX_NODES-2) {
      // Compact corners keep the candidate graph useful with many cells. The clearance checks stay the same.
      inset=inflatePaths(paths,delta,JoinType.Miter,EndType.Polygon,2)
    }
    const key=(p:Point64)=>`${p.x},${p.y}`
    const nodes=[start,finish],seen=new Set(nodes.map(key))
    for (const ring of inset) for (const point of ring) {
      const id=key(point)
      if (seen.has(id)) continue
      if (!inside(point)) continue
      if (nodes.length>=MAX_NODES) return 'search_limit'
      seen.add(id)
      nodes.push(point)
    }

    const distance=Array<number>(nodes.length).fill(Infinity)
    const heuristic=nodes.map(point=>length(point,finish))
    const previous=new Int32Array(nodes.length).fill(-1)
    const closed=new Uint8Array(nodes.length)
    distance[0]=0
    while (true) {
      let current=-1,best=Infinity
      for (let i=0;i<nodes.length;i++) {
        const cost=distance[i]+heuristic[i]
        if (!closed[i] && cost<best) {current=i;best=cost}
      }
      if (current<0) return null
      if (current===1) {
        const points:Point64[]=[]
        for (let i=1;i>=0;i=previous[i]) points.push(nodes[i])
        return {points:points.reverse(),lengthMm:distance[1]}
      }
      closed[current]=1
      for (let i=0;i<nodes.length;i++) {
        if (closed[i]) continue
        const candidate=distance[current]+length(nodes[current],nodes[i])
        if (candidate>=distance[i] || !clear(nodes[current],nodes[i])) continue
        distance[i]=candidate
        previous[i]=current
      }
    }
  } catch (error) {
    if (error instanceof RouteGeometryLimit) return 'search_limit'
    throw error
  }
}

function paddedClearance(clearanceMm:number) {
  if (!Number.isInteger(clearanceMm) || clearanceMm<50 || clearanceMm>10000) throw new Error('Use a clearance from 0.05 to 10 m.')
  return clearanceMm+MAP_ROUNDING_MARGIN_MM
}

function localPoint([x,y]:Point,originX:number,originY:number):Point64 {
  const point={x:Math.round(x)-originX,y:Math.round(y)-originY}
  if (!Object.values(point).every(axis=>Number.isSafeInteger(axis) && Math.abs(axis)<=10000000)) {
    throw new Error('The route endpoints are outside the supported map extent.')
  }
  return point
}

function fitApproach(points:Point[],finish:Point,heading:Point64|null,radiusMm:number,clearanceMm:number,
    clear:ClearanceCheck,originX:number,originY:number,departure?:ApproachDeparture):ApproachFit {
  const headingSpan=heading?Math.hypot(heading.x,heading.y):0
  const departureDirection=departure?motionDirection({kind:'line',a:{x:0,y:0},b:departure.heading}):null
  if (!heading || !Number.isFinite(headingSpan) || headingSpan===0 || (departure?!departureDirection:points.length<2)) {
    return {status:'heading_needed'}
  }
  const forward={x:heading.x/headingSpan,y:heading.y/headingSpan}
  const target={x:finish[0]-originX,y:finish[1]-originY}
  const prefix=points.slice(0,-1).map(([x,y])=>({x:x-originX,y:y-originY}))
  if (departure) prefix[0]={x:departure.point[0]-originX,y:departure.point[1]-originY}
  const origin=prefix[0]
  const last=prefix[prefix.length-1],dx=target.x-last.x,dy=target.y-last.y
  const candidates:Point64[][]=[]
  if (dx*forward.x+dy*forward.y>0 && Math.abs(dx*forward.y-dy*forward.x)<=1e-7*Math.hypot(dx,dy)) {
    candidates.push([...prefix,target])
  }
  for (const scale of APPROACH_LEAD_SCALES) {
    const lead={x:target.x-forward.x*radiusMm*scale,y:target.y-forward.y*radiusMm*scale}
    candidates.push([...prefix,lead,target])
    if (prefix.length>1) candidates.push([...prefix.slice(0,-1),lead,target])
    for (const side of [-1,1]) {
      const shift={x:lead.x-forward.y*side*3*radiusMm,y:lead.y+forward.x*side*3*radiusMm}
      candidates.push([...prefix,shift,lead,target])
    }
  }
  const leads:(Point64|null)[]=[null]
  if (departureDirection) {
    const {x,y}=departureDirection
    leads.push(...APPROACH_LEAD_SCALES.map(scale=>({x:origin.x+x*radiusMm*scale,y:origin.y+y*radiusMm*scale})))
  }
  let best:{motion:RouteMotion[];lengthMm:number}|null=null
  try {
    if (departureDirection && length(origin,target)<=1e-7) {
      return length(departureDirection,forward)<=1e-7 && clear(origin,origin,clearanceMm)?
        {status:'fitted',points:[finish],lengthMm:0,turns:0}:{status:'no_fit'}
    }
    for (const lead of leads) {
      for (const candidate of candidates) {
        const motion=fitForwardPolyline(lead?[origin,lead,...candidate.slice(1)]:candidate,radiusMm,clearanceMm,clear)
        if (!motion) continue
        const last=motion[motion.length-1],arrival=motionDirection(last,'end')
        if (length(last.b,target)>1e-7 || !arrival || length(arrival,forward)>1e-7) continue
        if (departureDirection) {
          const first=motion[0],leaving=motionDirection(first)
          if (length(first.a,origin)>1e-7 || !leaving || length(leaving,departureDirection)>1e-7) continue
        }
        const lengthMm=motion.reduce((sum,part)=>sum+(part.kind==='arc'?part.radiusMm*Math.abs(part.angle):length(part.a,part.b)),0)
        if (!best || lengthMm<best.lengthMm) best={motion,lengthMm}
      }
    }
  } catch (error) {
    if (error instanceof RouteGeometryLimit) return {status:'search_limit'}
    throw error
  }
  if (!best) return {status:'no_fit'}
  const route:Point[]=[]
  for (const part of best.motion) {
    const {points:chords}=motionChords(part)
    for (const {x,y} of chords.slice(route.length?1:0)) route.push([x+originX,y+originY])
  }
  if (departure) {
    route[0]=departure.point
    route[route.length-1]=finish
  }
  return {status:'fitted',lengthMm:best.lengthMm,points:route,turns:best.motion.filter(part=>part.kind==='arc').length}
}

export function buildApproachRoutes(workArea:MapFeature,features:MapFeature[],start:Point,finishes:(Point|null)[],
    clearanceMm:number,turnFit?:ApproachTurnInput,travelLimitMm?:number):ApproachRoute[] {
  if (travelLimitMm===undefined && finishes.length>4) throw new Error('Compare up to four starts at a time.')
  if (travelLimitMm!==undefined && (finishes.length>24 || !Number.isFinite(travelLimitMm) || travelLimitMm<0)) {
    throw new Error('Use a valid travel limit and up to 24 fitted starts.')
  }
  if (turnFit && (!Number.isInteger(turnFit.turnRadiusMm) || turnFit.turnRadiusMm<50 || turnFit.turnRadiusMm>3000 ||
      turnFit.headings.length!==finishes.length)) throw new Error('Use a turn radius from 0.05 to 3 m and a heading for each start.')
  const clearance=paddedClearance(clearanceMm)
  return planApproaches(prepareWorkArea(workArea,features),start,finishes,clearance,turnFit,travelLimitMm)
}

export function createForwardApproachPlanner(allowed:Paths64,[originX,originY]:Point,clearanceMm:number,turnRadiusMm:number) {
  const clearance=paddedClearance(clearanceMm)
  const geometry=areaClearance(allowed)
  const area={allowed,originX,originY}
  return (start:Point,departureHeading:Point64,finishes:(Point|null)[],headings:(Point64|null)[])=>
    planApproaches(area,start,finishes,clearance,{turnRadiusMm,headings,departureHeading},undefined,geometry)
}

function planApproaches({allowed,originX,originY}:ReturnType<typeof prepareWorkArea>,start:Point,finishes:(Point|null)[],
    clearance:number,turnFit?:ApproachTurnInput,travelLimitMm?:number,geometry?:ReturnType<typeof areaClearance>):ApproachRoute[] {
  const a=localPoint(start,originX,originY)
  const departure=turnFit?.departureHeading?{point:start,heading:turnFit.departureHeading}:undefined
  const sharedGeometry=geometry??(travelLimitMm!==undefined || departure?areaClearance(allowed):undefined)
  const turnClear=turnFit?(sharedGeometry??areaClearance(allowed)).clear:null
  const cached=new Map<string,ApproachRoute>()
  return finishes.map((finish,index)=>{
    if (!finish) return {status:'no_start'}
    const b=localPoint(finish,originX,originY)
    if (travelLimitMm!==undefined && Math.hypot(finish[0]-start[0],finish[1]-start[1])>travelLimitMm) {
      return {status:'over_budget'}
    }
    const key=`${b.x},${b.y}`
    let result=cached.get(key)
    if (!result) {
      const route=shortestPath(allowed,a,b,clearance,sharedGeometry)
      result=route && typeof route!=='string' ?
        {status:'clear',points:route.points.map(({x,y})=>[x+originX,y+originY]),lengthMm:route.lengthMm} :
        {status:route??'blocked'}
      cached.set(key,result)
    }
    return turnFit && turnClear && result.status==='clear' ? {...result,
      fit:fitApproach(result.points,finish,turnFit.headings[index],turnFit.turnRadiusMm,clearance,turnClear,originX,originY,departure)} : result
  })
}

function nearCell(path:Point64[],cell:Rect64,clearance:number) {
  let boundary:Edge[]|undefined
  for (let i=1;i<path.length;i++) {
    const a=path[i-1],b=path[i],bounds=extent(a,b)
    if (!overlaps(extent(a,b,clearance),cell)) continue
    if (contains(cell,a) || contains(cell,b)) return true
    boundary??=edges([box(cell)])
    if (boundary.some(edge=>edgeDistanceSquared(a,b,bounds,edge)<=clearance**2)) return true
  }
  return false
}

function downhillGrade(cell:TerrainCell,slope:number,referenceDeg:number):Point|null {
  const bearing=cell.downhill
  if (!bearing || slope<3 || slope>referenceDeg ||
      !Number.isFinite(bearing.bearing_deg) || bearing.bearing_deg<0 || bearing.bearing_deg>=360 ||
      !Number.isInteger(bearing.observations) || bearing.observations<2 || bearing.observations>cell.observations ||
      !Number.isFinite(bearing.spread_deg) || bearing.spread_deg<0 || bearing.spread_deg>15) return null
  const radians=bearing.bearing_deg*RAD_PER_DEG,magnitude=Math.tan(slope*RAD_PER_DEG)
  return [magnitude*Math.sin(radians),magnitude*Math.cos(radians)]
}

function slopeGrid(input:DetourTerrainInput,bounds:Rect64,originX:number,originY:number) {
  const {referenceDeg,checkErrorDeg,limitDeg,cellSizeMm}=input
  if (!Number.isFinite(referenceDeg) || referenceDeg<3 || referenceDeg>25 || !Number.isFinite(checkErrorDeg) ||
      checkErrorDeg<0 || checkErrorDeg>1.5 || !Number.isFinite(limitDeg) || limitDeg<.1 || limitDeg>referenceDeg) {
    throw new Error('Use a slope limit within the measured reference range.')
  }
  if (!Number.isInteger(cellSizeMm) || cellSizeMm<100 || cellSizeMm>5000 || input.cells.length>MAX_TERRAIN_CELLS) {
    throw new Error('The saved terrain grid exceeds the route preview limits.')
  }
  const directionReady=input.directionReady===true
  const seen=new Set<string>(),repeat:SurveyTile[]=[],steep:Rect64[]=[],steepOrigins:Point[]=[]
  for (const cell of input.cells) {
    const {x_mm:x,y_mm:y,slope_deg:slope,spread_deg:spread,quality,observations}=cell
    const key=`${x},${y}`
    if (![x,y].every(axis=>Number.isSafeInteger(axis) && axis%cellSizeMm===0) || seen.has(key)) {
      throw new Error('The saved terrain grid has invalid or duplicate cells.')
    }
    seen.add(key)
    if ((quality!=='repeated' && quality!=='cross_heading') || !Number.isInteger(observations) || observations<2 ||
        slope===null || !Number.isFinite(slope) || slope<0 || slope>referenceDeg+1.6 ||
        !Number.isFinite(spread) || spread<0 || spread>2) continue
    const left=x-originX,top=y-originY
    const tile={left,top,right:left+cellSizeMm,bottom:top+cellSizeMm}
    if (!overlaps(tile,bounds)) continue
    repeat.push({bounds:tile,downhillGrade:directionReady?downhillGrade(cell,slope,referenceDeg):null})
    const upper=Math.round(slope*1000)+Math.round(spread*1000)+Math.round(checkErrorDeg*1000)+SLOPE_ROUNDING_MDEG
    if (upper>Math.round(limitDeg*1000)) {
      steep.push(tile)
      steepOrigins.push([x,y])
    }
  }
  return {repeat,steep,directionReady,metadata:{limitDeg,cellSizeMm,repeatCells:repeat.length,steepOrigins}}
}

function inCellFraction(a:Point64,b:Point64,r:Rect64) {
  const dx=b.x-a.x,dy=b.y-a.y
  // A line on a grid seam has no uniquely supported cell.
  if (!dx && (a.x<=r.left || a.x>=r.right) || !dy && (a.y<=r.top || a.y>=r.bottom)) return 0
  const x0=dx?(r.left-a.x)/dx:-Infinity,x1=dx?(r.right-a.x)/dx:Infinity
  const y0=dy?(r.top-a.y)/dy:-Infinity,y1=dy?(r.bottom-a.y)/dy:Infinity
  return Math.max(0,Math.min(1,Math.max(x0,x1),Math.max(y0,y1))-Math.max(0,Math.min(x0,x1),Math.min(y0,y1)))
}

function routeTerrain(path:Path,terrain:ReturnType<typeof slopeGrid>,clearanceMm:number):RouteTerrain {
  let covered=0,directed=0,climb=0,descent=0,side=0
  for (let i=1;i<path.points.length;i++) {
    const a=path.points[i-1],b=path.points[i],bounds=extent(a,b),span=length(a,b)
    const dx=b.x-a.x,dy=b.y-a.y
    for (const {bounds:cell,downhillGrade:grade} of terrain.repeat) {
      if (!overlaps(bounds,cell)) continue
      const inside=span*inCellFraction(a,b,cell)
      covered+=inside
      if (!grade || inside<=0) continue
      directed+=inside
      const [east,north]=grade
      const along=(dx*east+dy*north)/span
      climb=Math.max(climb,-along)
      descent=Math.max(descent,along)
      side=Math.max(side,Math.abs(dx*north-dy*east)/span)
    }
  }
  const totalMm=Math.round(path.lengthMm),measuredMm=Math.min(totalMm,Math.round(covered))
  const result:RouteTerrain={nearbySteepCells:terrain.steep.filter(cell=>nearCell(path.points,cell,clearanceMm)).length,
    measuredMm,unknownMm:totalMm-measuredMm}
  if (terrain.directionReady) {
    const knownMm=Math.min(measuredMm,Math.round(directed))
    const angle=(grade:number)=>knownMm>0?Math.round(Math.atan(grade)/RAD_PER_DEG*10)/10:null
    result.direction={measuredMm:knownMm,unknownMm:totalMm-knownMm,maxClimbDeg:angle(climb),
      maxDescentDeg:angle(descent),maxSideSlopeDeg:angle(side)}
  }
  return result
}

function validGrid(origins:Point[],size:number,maximum:number) {
  return Number.isInteger(size) && size>=100 && size<=10000 && Array.isArray(origins) && origins.length<=maximum &&
    origins.every(point=>Array.isArray(point) && point.length===2 && point.every(axis=>Number.isSafeInteger(axis) && axis%size===0))
}

function gridCells(origins:Point[],size:number,bounds:Rect64,originX:number,originY:number) {
  const cells=new Map<string,Rect64>()
  for (const [x,y] of origins) {
    const left=x-originX,top=y-originY
    const cell={left,top,right:left+size,bottom:top+size}
    if (overlaps(cell,bounds)) cells.set(`${x},${y}`,cell)
  }
  return [...cells.values()]
}

export function buildDetourPreview(workArea:MapFeature,features:MapFeature[],start:Point,finish:Point,
  clearanceMm:number,flagged:Point[],cellSizeMm:number,terrainInput?:DetourTerrainInput,
  faultInput?:DetourGridInput,episodeInput?:DetourGridInput):DetourPreview {
  const clearance=paddedClearance(clearanceMm)
  if (!validGrid(flagged,cellSizeMm,MAX_DETOUR_CELLS_PER_SOURCE)) {
    throw new Error('The saved search cells have invalid dimensions or coordinates.')
  }
  if (faultInput && !validGrid(faultInput.origins,faultInput.cellSizeMm,MAX_DETOUR_CELLS_PER_SOURCE)) {
    throw new Error('The selected fault-report cells exceed the limit or have invalid dimensions or coordinates.')
  }
  if (episodeInput && !validGrid(episodeInput.origins,episodeInput.cellSizeMm,MAX_DETOUR_CELLS_PER_SOURCE)) {
    throw new Error('The selected episode cells exceed the limit or have invalid dimensions or coordinates.')
  }
  const {allowed,originX,originY}=prepareWorkArea(workArea,features)
  const a=localPoint(start,originX,originY),b=localPoint(finish,originX,originY)
  if (samePoint(a,b)) throw new Error('Choose two different points for the route.')
  const bounds=getBoundsPaths(allowed)
  const flags=gridCells(flagged,cellSizeMm,bounds,originX,originY)
  const reported=faultInput ? gridCells(faultInput.origins,faultInput.cellSizeMm,bounds,originX,originY) : []
  const observed=episodeInput ? gridCells(episodeInput.origins,episodeInput.cellSizeMm,bounds,originX,originY) : []
  const terrain=terrainInput ? slopeGrid(terrainInput,bounds,originX,originY) : null
  const result:DetourPreview={baseline:null,detour:null,flaggedCells:flags.length,status:'baseline_blocked',terrain:terrain?.metadata??null,
    faults:faultInput?{cellSizeMm:faultInput.cellSizeMm,origins:reported.map(cell=>[cell.left+originX,cell.top+originY])}:null,
    episodes:episodeInput?{cellSizeMm:episodeInput.cellSizeMm,origins:observed.map(cell=>[cell.left+originX,cell.top+originY])}:null}
  function display(path:Path):PreviewRoute {
    return {points:path.points.map(({x,y})=>[x+originX,y+originY]),lengthMm:path.lengthMm,
      nearbyCells:flags.filter(cell=>nearCell(path.points,cell,clearanceMm)).length,
      nearbyFaultCells:reported.filter(cell=>nearCell(path.points,cell,clearanceMm)).length,
      nearbyEpisodeCells:observed.filter(cell=>nearCell(path.points,cell,clearanceMm)).length,
      terrain:terrain?routeTerrain(path,terrain,clearanceMm):null}
  }
  const clearsSelectedCells=(route:PreviewRoute)=>!route.nearbyCells && !route.nearbyFaultCells &&
    !route.nearbyEpisodeCells && !route.terrain?.nearbySteepCells

  const baseline=shortestPath(allowed,a,b,clearance)
  if (!baseline || typeof baseline==='string') {
    if (baseline==='origin_clearance' || baseline==='endpoint_clearance') result.status='endpoint_clearance'
    if (baseline==='search_limit') result.status='search_limit'
    return result
  }
  result.baseline=display(baseline)
  if (clearsSelectedCells(result.baseline)) {
    return {...result,status:'baseline_clear'}
  }

  const detourArea=difference(allowed,[...flags,...reported,...observed,...(terrain?.steep??[])].map(box),FillRule.NonZero)
  const detour=shortestPath(detourArea,a,b,clearance)
  if (detour==='search_limit') return {...result,status:'search_limit'}
  if (detour && typeof detour!=='string') {
    const route=display(detour)
    if (clearsSelectedCells(route)) {
      return {...result,detour:route,status:'detour_found'}
    }
  }
  return {...result,status:'detour_blocked'}
}
