import assert from 'node:assert/strict'
import {test} from 'node:test'
import type {MapFeature} from '../src/SiteMapView'
import * as routePreview from '../src/detourPreview.ts'
import * as routeMotion from '../src/routeMotion.ts'
import type {DetourTerrainInput} from '../src/detourPreview'

const {buildDetourPreview}=routePreview

type Point = [number,number]
const work:MapFeature = {id:'work',label:'Main lawn',kind:'work_area',shape:'polygon',points:[[0,0],[12000,0],[12000,10000],[0,10000]]}
const start:Point = [1000,5000]
const finish:Point = [11000,5000]

function stayOut(points:Point[]):MapFeature {
  return {id:'stay',label:'Stay out',kind:'stay_out',shape:'polygon',points}
}

function inspectSegments(points:Point[], check:(point:Point)=>void) {
  for (let i=1;i<points.length;i++) {
    const [x0,y0]=points[i-1], [x1,y1]=points[i]
    const steps=Math.ceil(Math.hypot(x1-x0,y1-y0)/10)
    for (let step=0;step<=steps;step++) check([x0+(x1-x0)*step/steps,y0+(y1-y0)*step/steps])
  }
}

test('compares a direct baseline with a longer route clear of a flagged cell',()=>{
  const result=buildDetourPreview(work,[work],start,finish,500,[[4000,4000],[4000,4000],[20000,20000]],2000)
  assert.equal(result.status,'detour_found')
  assert.equal(result.flaggedCells,1)
  assert.deepEqual(result.baseline?.points,[start,finish])
  assert.equal(result.baseline?.lengthMm,10000)
  assert.equal(result.baseline?.nearbyCells,1)
  assert.equal(result.detour?.nearbyCells,0)
  assert.ok(result.detour && result.detour.lengthMm>10000)
  inspectSegments(result.detour.points,([x,y])=>{
    const dx=Math.max(4000-x,0,x-6000),dy=Math.max(4000-y,0,y-6000)
    assert.ok(Math.hypot(dx,dy)>=500,'A detour segment entered the flagged cell margin')
    assert.ok(x>=500&&x<=11500&&y>=500&&y<=9500,'A detour segment violated the work boundary')
  })
})

test('the baseline bends around a stay-out zone and never crosses it between vertices',()=>{
  const exclusion=stayOut([[5000,3000],[7000,3000],[7000,7000],[5000,7000]])
  const result=buildDetourPreview(work,[work,exclusion],start,finish,400,[],2000)
  assert.equal(result.status,'baseline_clear')
  assert.ok(result.baseline && result.baseline.points.length>2)
  assert.ok(result.baseline.lengthMm>10000)
  inspectSegments(result.baseline.points,([x,y])=>{
    assert.ok(Math.hypot(Math.max(5000-x,0,x-7000),Math.max(3000-y,0,y-7000))>=400)
  })
})

test('signed concave geometry cannot be shortcut across a missing corner',()=>{
  const l:MapFeature={...work,points:[[-6000,-6000],[6000,-6000],[6000,-2000],[-2000,-2000],[-2000,6000],[-6000,6000]]}
  const result=buildDetourPreview(l,[l],[4000,-4000],[-4000,4000],300,[],2000)
  assert.ok(result.baseline && result.baseline.points.length>2)
  inspectSegments(result.baseline.points,([x,y])=>{
    assert.ok(x>=-5700&&x<=5700&&y>=-5700&&y<=5700)
    assert.ok(Math.hypot(Math.max(-2000-x,0),Math.max(-2000-y,0))>=300)
  })
})

test('keeps the baseline when flagged cells close the only passage',()=>{
  const narrow:MapFeature={...work,points:[[0,0],[12000,0],[12000,2600],[0,2600]]}
  const result=buildDetourPreview(narrow,[narrow],[1000,1200],[11000,1200],350,[[4000,0]],2000)
  assert.equal(result.status,'detour_blocked')
  assert.equal(result.baseline?.nearbyCells,1)
  assert.equal(result.detour,null)
})

test('compares a route with many distinct flagged cells within the preview budget',()=>{
  const large:MapFeature={...work,points:[[0,0],[80000,0],[80000,80000],[0,80000]]}
  const flags=Array.from({length:60},(_,i):Point=>[10000+6000*(i%10),20000+6000*Math.floor(i/10)])
  const result=buildDetourPreview(large,[large],[1000,45000],[79000,45000],500,flags,2000)
  assert.equal(result.status,'detour_found')
  assert.equal(result.flaggedCells,60)
  assert.equal(result.baseline?.nearbyCells,10)
  assert.equal(result.detour?.nearbyCells,0)
})

test('reports disconnected areas and invalid endpoints without drawing a route',()=>{
  const wall=stayOut([[5000,-500],[6000,-500],[6000,10500],[5000,10500]])
  const split=buildDetourPreview(work,[work,wall],start,finish,500,[],2000)
  assert.equal(split.status,'baseline_blocked')
  assert.equal(split.baseline,null)
  const edge=buildDetourPreview(work,[work],[200,5000],finish,500,[],2000)
  assert.equal(edge.status,'endpoint_clearance')
  assert.equal(edge.baseline,null)
})

test('compares four approaches with the same origin and keeps clear zero travel',()=>{
  const exclusion=stayOut([[5000,3000],[7000,3000],[7000,7000],[5000,7000]])
  const near:Point=[2000,5000]
  const [direct,bent,already,missing]=routePreview.buildApproachRoutes(work,[work,exclusion],start,[near,finish,start,null],400)
  assert.deepEqual(direct,{status:'clear',points:[start,near],lengthMm:1000})
  assert.ok(bent.status==='clear' && bent.lengthMm>10000 && bent.points.length>2)
  assert.deepEqual([bent.points[0],bent.points.at(-1)],[start,finish])
  inspectSegments(bent.points,([x,y])=>{
    assert.ok(Math.hypot(Math.max(5000-x,0,x-7000),Math.max(3000-y,0,y-7000))>=400)
    assert.ok(x>=400 && x<=11600 && y>=400 && y<=9600)
  })
  assert.deepEqual(already,{status:'clear',points:[start],lengthMm:0})
  assert.deepEqual(missing,{status:'no_start'})
})

test('keeps blocked approaches and failed clearance distinct and bounds the request',()=>{
  const wall=stayOut([[5000,-500],[6000,-500],[6000,10500],[5000,10500]])
  const bad:Point=[200,5000]
  assert.deepEqual(routePreview.buildApproachRoutes(work,[work,wall],start,[finish,bad],500),[
    {status:'blocked'},{status:'endpoint_clearance'},
  ])
  assert.deepEqual(routePreview.buildApproachRoutes(work,[work],bad,[finish,bad],500),[
    {status:'origin_clearance'},{status:'origin_clearance'},
  ])
  assert.throws(()=>routePreview.buildApproachRoutes(work,[work],start,Array(5).fill(finish),500),/four starts/)
})

test('rounds a forward corner with the selected radius and refuses overlapping setbacks',()=>{
  const clear=()=>true
  const points=[{x:1000,y:3000},{x:8000,y:3000},{x:8000,y:7000}]
  const motion=routeMotion.fitForwardPolyline(points,500,400,clear)
  assert.ok(motion && motion.length===3)
  const [incoming,turn,outgoing]=motion
  assert.equal(turn.kind,'arc')
  assert.equal(turn.radiusMm,500)
  assert.equal(turn.angle,Math.PI/2)
  assert.deepEqual(incoming.b,turn.a)
  assert.deepEqual(turn.b,outgoing.a)
  assert.deepEqual(outgoing.b,points[2])
  const arrival=routeMotion.motionDirection(turn,'end')
  assert.ok(arrival && Math.abs(arrival.x)<1e-12 && arrival.y===1)
  const closeCorners=[{x:0,y:0},{x:1000,y:0},{x:1000,y:750},{x:2000,y:750}]
  assert.equal(routeMotion.fitForwardPolyline(closeCorners,500,400,clear),null)
})

test('fits straight and turned approaches into the pass heading and retains an at-start state',()=>{
  const [straight,turn,already]=routePreview.buildApproachRoutes(work,[work],start,[finish,[8000,7000],start],400,{
    turnRadiusMm:500,headings:[{x:1,y:0},{x:0,y:1},{x:1,y:0}],
  })
  assert.ok(straight.status==='clear' && straight.fit?.status==='fitted')
  assert.equal(straight.fit.lengthMm,10000)
  assert.equal(straight.fit.turns,0)
  assert.ok(turn.status==='clear' && turn.fit?.status==='fitted' && turn.fit.turns>=1)
  assert.ok(turn.fit.lengthMm>turn.lengthMm)
  assert.deepEqual([turn.fit.points[0],turn.fit.points.at(-1)],[start,[8000,7000]])
  const [before,last]=turn.fit.points.slice(-2)
  assert.ok(last[1]>before[1] && Math.atan2(Math.abs(last[0]-before[0]),last[1]-before[1])<=Math.acos(1-1/500))
  inspectSegments(turn.fit.points,([x,y])=>assert.ok(x>=400 && x<=11600 && y>=400 && y<=9600))
  assert.ok(already.status==='clear' && already.fit?.status==='heading_needed' && already.lengthMm===0)
})

test('keeps the geometric distance when there is no room to align forward',()=>{
  const narrow:MapFeature={...work,points:[[0,0],[12000,0],[12000,1400],[0,1400]]}
  const route=(area:MapFeature)=>routePreview.buildApproachRoutes(area,[area],[1000,700],[[8000,700]],400,
    {turnRadiusMm:1000,headings:[{x:-1,y:0}]})[0]
  const wide=route(work),result=route(narrow)
  assert.ok(wide.status==='clear' && wide.fit?.status==='fitted' && wide.fit.turns>=2)
  assert.ok(result.status==='clear' && result.fit?.status==='no_fit')
  assert.equal(result.lengthMm,wide.lengthMm)
})

test('fits a forward approach with both departure and arrival headings',()=>{
  const finish:Point=[8000,7000]
  const [result]=routePreview.buildApproachRoutes(work,[work],start,[finish],400,{
    turnRadiusMm:500,headings:[{x:0,y:1}],departureHeading:{x:1,y:0},
  })
  assert.ok(result.status==='clear' && result.fit?.status==='fitted')
  const {points}=result.fit
  assert.deepEqual([points[0],points.at(-1)],[start,finish])
  assert.ok(points[1][0]>start[0] && Math.abs(points[1][1]-start[1])<1)
  const before=points.at(-2)!
  assert.ok(before[1]<finish[1] && Math.atan2(Math.abs(before[0]-finish[0]),finish[1]-before[1])<=Math.acos(1-1/500))
  inspectSegments(points,([x,y])=>assert.ok(x>=400 && x<=11600 && y>=400 && y<=9600))
})

test('a shared endpoint counts only when the two headings already agree',()=>{
  const [aligned,opposite]=routePreview.buildApproachRoutes(work,[work],start,[start,start],400,{
    turnRadiusMm:500,headings:[{x:3,y:0},{x:-1,y:0}],departureHeading:{x:1,y:0},
  })
  assert.ok(aligned.status==='clear' && aligned.fit?.status==='fitted')
  assert.equal(aligned.fit.lengthMm,0)
  assert.ok(opposite.status==='clear' && opposite.fit?.status==='no_fit')
})

test('rejects ambiguous boundaries, malformed evidence and identical endpoints',()=>{
  const unknown:MapFeature={...work,id:'unknown',kind:'other_boundary'}
  assert.throws(()=>buildDetourPreview(work,[work,unknown],start,finish,500,[],2000),/unclassified boundary/i)
  assert.throws(()=>buildDetourPreview(work,[work],start,finish,500,[[4200,4000]],2000),/search cell/i)
  assert.throws(()=>buildDetourPreview(work,[work],start,start,500,[],2000),/different points/i)
})

type SlopeCell = DetourTerrainInput['cells'][number]
const cell=(x:number,y:number,slope:number|null,quality:SlopeCell['quality']='repeated',spread=0):SlopeCell=>({
  x_mm:x,y_mm:y,slope_deg:slope,quality,spread_deg:spread,observations:quality==='single'?1:2,
})
const terrain=(cells:SlopeCell[],limitDeg=10):DetourTerrainInput=>({cells,cellSizeMm:1000,referenceDeg:12,checkErrorDeg:.4,limitDeg})
const directedCell=(x:number,y:number,slope:number,bearing:number,quality:SlopeCell['quality']='cross_heading'):SlopeCell=>({
  ...cell(x,y,slope,quality),downhill:{bearing_deg:bearing,observations:2,spread_deg:4},
})
const directionalTerrain=(cells:SlopeCell[],limitDeg=10):DetourTerrainInput=>({...terrain(cells,limitDeg),directionReady:true})

test('avoids a repeated steep cell and reports how much route terrain is unknown',()=>{
  const slope=terrain([
    cell(2000,5000,4),cell(3000,5000,4,'single'),cell(4000,5000,8.9,'repeated',.7),
    cell(5000,5000,null,'conflicting',3),cell(9000,5000,6,'cross_heading'),cell(10000,5000,12,'single'),
  ])
  const result=buildDetourPreview(work,[work],[1000,5500],[11000,5500],400,[],2000,slope)
  assert.equal(result.status,'detour_found')
  assert.deepEqual(result.terrain?.steepOrigins,[[4000,5000]])
  assert.equal(result.terrain?.repeatCells,3)
  assert.deepEqual(result.baseline?.terrain,{nearbySteepCells:1,measuredMm:3000,unknownMm:7000})
  assert.ok(result.detour?.terrain)
  assert.equal(result.detour.terrain.nearbySteepCells,0)
  assert.ok(result.detour.terrain.unknownMm>0)
  inspectSegments(result.detour.points,([x,y])=>{
    assert.ok(Math.hypot(Math.max(4000-x,0,x-5000),Math.max(5000-y,0,y-6000))>=400)
  })
})

test('a detour can clear measured slopes and search cells together',()=>{
  const slope=terrain([cell(4000,5000,11)])
  const result=buildDetourPreview(work,[work],[1000,5500],[11000,5500],400,[[8000,4000]],2000,slope)
  assert.equal(result.status,'detour_found')
  assert.equal(result.baseline?.nearbyCells,1)
  assert.equal(result.baseline?.terrain?.nearbySteepCells,1)
  assert.equal(result.detour?.nearbyCells,0)
  assert.equal(result.detour?.terrain?.nearbySteepCells,0)
})

test('detours around report, search, episode and slope cells with separate counts',()=>{
  const wide:MapFeature={...work,points:[[0,0],[20000,0],[20000,18000],[0,18000]]}
  const from:Point=[1000,7500],to:Point=[19000,7500]
  const slope=terrain([cell(12000,7000,11)])
  const result=buildDetourPreview(wide,[wide],from,to,400,[[6000,6000]],2000,slope,
    {cellSizeMm:5000,origins:[[5000,5000],[5000,5000],[40000,40000]]},
    {cellSizeMm:2000,origins:[[10000,6000],[10000,6000],[42000,42000]]})
  assert.equal(result.status,'detour_found')
  assert.deepEqual(result.faults?.origins,[[5000,5000]])
  assert.deepEqual(result.episodes?.origins,[[10000,6000]])
  assert.equal(result.baseline?.nearbyCells,1)
  assert.equal(result.baseline?.nearbyFaultCells,1)
  assert.equal(result.baseline?.nearbyEpisodeCells,1)
  assert.equal(result.baseline?.terrain?.nearbySteepCells,1)
  assert.equal(result.detour?.nearbyCells,0)
  assert.equal(result.detour?.nearbyFaultCells,0)
  assert.equal(result.detour?.nearbyEpisodeCells,0)
  assert.equal(result.detour?.terrain?.nearbySteepCells,0)
  assert.ok(result.detour)
  inspectSegments(result.detour.points,([x,y])=>{
    assert.ok(Math.hypot(Math.max(5000-x,0,x-10000),Math.max(5000-y,0,y-10000))>=400)
    assert.ok(Math.hypot(Math.max(10000-x,0,x-12000),Math.max(6000-y,0,y-8000))>=400)
  })
})

test('an episode cell alone can change the route and preserve a blocked baseline',()=>{
  const reroute=buildDetourPreview(work,[work],start,finish,500,[],2000,undefined,undefined,
    {cellSizeMm:2000,origins:[[4000,4000]]})
  assert.equal(reroute.status,'detour_found')
  assert.equal(reroute.baseline?.nearbyEpisodeCells,1)
  assert.equal(reroute.detour?.nearbyEpisodeCells,0)
  const narrow:MapFeature={...work,points:[[0,0],[12000,0],[12000,2600],[0,2600]]}
  const from:Point=[1000,1200],to:Point=[11000,1200]
  const blocked=buildDetourPreview(narrow,[narrow],from,to,350,[],2000,undefined,undefined,
    {cellSizeMm:2000,origins:[[4000,0]]})
  assert.equal(blocked.status,'detour_blocked')
  assert.deepEqual(blocked.baseline?.points,[from,to])
  assert.equal(blocked.detour,null)
})

test('episode cells require aligned geometry within the input budget',()=>{
  const invalid=[{cellSizeMm:2000,origins:[[1000,0]] as Point[]},
    {cellSizeMm:2000,origins:Array.from({length:201},(_,index):Point=>[index*2000,0])}]
  for (const grid of invalid) {
    assert.throws(()=>buildDetourPreview(work,[work],start,finish,500,[],2000,undefined,undefined,grid),/episode cells/i)
  }
})

test('keeps the baseline if report cells close a passage and refuses malformed report geometry',()=>{
  const narrow:MapFeature={...work,points:[[0,0],[12000,0],[12000,2600],[0,2600]]}
  const from:Point=[1000,1200],to:Point=[11000,1200]
  const result=buildDetourPreview(narrow,[narrow],from,to,350,[],2000,undefined,{cellSizeMm:5000,origins:[[5000,0]]})
  assert.equal(result.status,'detour_blocked')
  assert.deepEqual(result.baseline?.points,[from,to])
  assert.equal(result.baseline?.nearbyFaultCells,1)
  assert.equal(result.detour,null)
  assert.throws(()=>buildDetourPreview(narrow,[narrow],from,to,350,[],2000,undefined,{cellSizeMm:5000,origins:[[1000,0]]}),/report cells/i)
})

test('a route on a survey grid seam receives no measured distance',()=>{
  const slope=terrain([cell(2000,4000,3),cell(2000,5000,3),cell(3000,5000,12,'single')])
  const result=buildDetourPreview(work,[work],start,finish,500,[],2000,slope)
  assert.equal(result.status,'baseline_clear')
  assert.equal(result.terrain?.repeatCells,2)
  assert.deepEqual(result.baseline?.terrain,{nearbySteepCells:0,measuredMm:0,unknownMm:10000})
})

test('reversing a route swaps climb and descent and preserves side slope',()=>{
  const slope=directionalTerrain([
    directedCell(2000,5000,6,90),directedCell(3000,5000,8,270),directedCell(4000,5000,7,0),
    cell(5000,5000,4),directedCell(6000,5000,4,90,'single'),directedCell(7000,5000,4,360),
  ])
  const from:Point=[1000,5500],to:Point=[11000,5500]
  const east=buildDetourPreview(work,[work],from,to,400,[],2000,slope)
  const west=buildDetourPreview(work,[work],to,from,400,[],2000,slope)
  assert.equal(east.baseline?.terrain?.measuredMm,5000)
  assert.deepEqual(east.baseline?.terrain?.direction,{measuredMm:3000,unknownMm:7000,
    maxClimbDeg:8,maxDescentDeg:6,maxSideSlopeDeg:7})
  assert.deepEqual(west.baseline?.terrain?.direction,{measuredMm:3000,unknownMm:7000,
    maxClimbDeg:6,maxDescentDeg:8,maxSideSlopeDeg:7})
})

test('projects an oblique northbound segment using the grade components',()=>{
  const result=buildDetourPreview(work,[work],[5500,1000],[5500,9000],400,[],2000,
    directionalTerrain([directedCell(5000,3000,10,45)],12))
  assert.deepEqual(result.baseline?.terrain?.direction,{measuredMm:1000,unknownMm:7000,
    maxClimbDeg:0,maxDescentDeg:7.1,maxSideSlopeDeg:7.1})
})

test('slope-only cells and grid seams leave direction unknown',()=>{
  const from:Point=[1000,5000],to:Point=[11000,5000]
  const slope=directionalTerrain([directedCell(2000,4000,4,90),directedCell(2000,5000,5,270)])
  const result=buildDetourPreview(work,[work],from,to,400,[],2000,slope)
  assert.deepEqual(result.baseline?.terrain?.direction,{measuredMm:0,unknownMm:10000,
    maxClimbDeg:null,maxDescentDeg:null,maxSideSlopeDeg:null})
  const stale=buildDetourPreview(work,[work],[1000,5500],[11000,5500],400,[],2000,{...slope,directionReady:false})
  assert.equal(stale.baseline?.terrain?.measuredMm,1000)
  assert.equal(stale.baseline?.terrain?.direction,undefined)
})

test('direction estimates are computed for both routes without changing their clearance',()=>{
  const from:Point=[1000,5500],to:Point=[11000,5500]
  const slope=directionalTerrain([directedCell(4000,5000,11,0)])
  const result=buildDetourPreview(work,[work],from,to,400,[],2000,slope)
  const magnitudeOnly=buildDetourPreview(work,[work],from,to,400,[],2000,{...slope,directionReady:false})
  assert.equal(result.status,'detour_found')
  assert.deepEqual(result.baseline?.points,magnitudeOnly.baseline?.points)
  assert.deepEqual(result.detour?.points,magnitudeOnly.detour?.points)
  assert.equal(result.baseline?.terrain?.direction?.maxSideSlopeDeg,11)
  assert.ok(result.detour?.terrain)
  assert.deepEqual(result.detour.terrain.direction,{measuredMm:0,unknownMm:Math.round(result.detour.lengthMm),
    maxClimbDeg:null,maxDescentDeg:null,maxSideSlopeDeg:null})
})

test('keeps the baseline if steep cells block the passage',()=>{
  const narrow:MapFeature={...work,points:[[0,0],[12000,0],[12000,2000],[0,2000]]}
  const result=buildDetourPreview(narrow,[narrow],[1000,1000],[11000,1000],300,[],2000,
    terrain([cell(4000,0,12),cell(4000,1000,12)]))
  assert.equal(result.status,'detour_blocked')
  assert.equal(result.baseline?.terrain?.nearbySteepCells,2)
  assert.equal(result.detour,null)
})

test('refuses a slope limit outside the calibration and duplicate survey cells',()=>{
  assert.throws(()=>buildDetourPreview(work,[work],start,finish,500,[],2000,terrain([],13)),/within the measured reference/i)
  assert.throws(()=>buildDetourPreview(work,[work],start,finish,500,[],2000,
    terrain([cell(2000,4000,3),cell(2000,4000,11)])),/terrain grid/i)
})
