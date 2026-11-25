import assert from 'node:assert/strict'
import {test} from 'node:test'
import type {MapFeature} from '../src/SiteMapView'
import {buildGrassCorridor,makeCorridorDraft,transportLengthMm} from '../src/grassCorridor.ts'
import {areaClearance} from '../src/routeClearance.ts'

type Point = [number,number]
const route:MapFeature={id:'grass-route',label:'West path',kind:'transport_path',shape:'polyline',points:[[0,0],[10000,0]]}
const polygon=(id:string,kind:MapFeature['kind'],points:Point[]):MapFeature=>({id,label:id,kind,shape:'polygon',points})
const existing=polygon('lawn','work_area',[[1000,-2000],[5000,-2000],[5000,2000],[1000,2000]])
const sha='a'.repeat(64),readAt='2026-11-10T12:30:00Z'
const footprint={turnRadiusMm:400,clearanceMm:450}

test('selects only the requested section and reports the new grass area',()=>{
  const draft=buildGrassCorridor(route,[route,existing],2000,8000,2000,[])
  assert.deepEqual(draft.centerline,[[2000,0],[8000,0]])
  assert.equal(draft.lengthMm,6000)
  assert.equal(draft.areaMm2,12000000)
  assert.equal(draft.outsideWorkAreasMm2,6000000)
  assert.deepEqual(draft.issues,[])
  const twiceArea=draft.boundary.reduce((sum,[x,y],i)=>{
    const [nextX,nextY]=draft.boundary[(i+1)%draft.boundary.length]
    return sum+x*nextY-y*nextX
  },0)
  assert.ok(twiceArea<0,'The draft waypoints must be clockwise in east/north coordinates')
  assert.ok(draft.boundary.every(([x,y])=>x>=2000&&x<=8000&&Math.abs(y)<=1000),'The draft extended past the selected endpoints')
})

test('interpolates across a bend in signed coordinates and skips duplicate points',()=>{
  const bend:MapFeature={...route,points:[[-4000,-2000],[-4000,-2000],[0,-2000],[0,2000]]}
  assert.equal(transportLengthMm(bend),8000)
  const draft=buildGrassCorridor(bend,[bend],1000,6000,1200,[])
  assert.deepEqual(draft.centerline,[[-3000,-2000],[0,-2000],[0,0]])
  assert.equal(draft.lengthMm,5000)
  assert.ok(draft.boundary.length>4)
  assert.equal(draft.outsideWorkAreasMm2,draft.areaMm2)
})

test('a stay-out overlap or contact blocks export without reducing the requested corridor',()=>{
  for (const low of [500,1000]) {
    const stay=polygon('trees','stay_out',[[4800,low],[5700,low],[5700,1600],[4800,1600]])
    const draft=buildGrassCorridor(route,[route,stay],2000,8000,2000,[])
    assert.equal(draft.areaMm2,12000000)
    assert.ok(draft.issues.includes('stay_out'))
    assert.ok(draft.stayOutOverlap.length>0)
    assert.throws(()=>makeCorridorDraft(draft,route,sha,readAt,true),/resolve the corridor/i)
  }
})

test('blocks installation points and unclassified boundaries in the proposed area',()=>{
  const unknown=polygon('unknown','other_boundary',[[3000,-200],[3200,-200],[3200,200],[3000,200]])
  const draft=buildGrassCorridor(route,[route,unknown],2000,8000,2000,[[6500,0],[10000,3000]])
  assert.deepEqual(draft.issues,['unclassified_boundary','installation_point'])
})

test('exports a confirmed draft bound to the selected route and registered map',()=>{
  const preview=buildGrassCorridor(route,[route,existing],2000,8000,2000,[])
  assert.throws(()=>makeCorridorDraft(preview,route,sha,readAt,false),/confirm the grass/i)
  assert.throws(()=>makeCorridorDraft(preview,{...route,id:'other'},sha,readAt,true),/registered map/i)
  const draft=makeCorridorDraft(preview,route,sha,readAt,true)
  assert.equal(draft.format,'robomower-grass-corridor-draft-v1')
  assert.equal(draft.source_map_sha256,sha)
  assert.equal(draft.source_path.id,route.id)
  assert.deepEqual(draft.section_mm,{from:2000,through:8000})
  assert.deepEqual(draft.clockwise_waypoints_mm,preview.boundary)
})

test('rejects unclassified paths and impossible distances or widths',()=>{
  assert.throws(()=>buildGrassCorridor({...route,kind:'connection'},[route],0,8000,2000,[]),/transport path/i)
  assert.throws(()=>buildGrassCorridor(route,[route],7000,6000,2000,[]),/section/i)
  assert.throws(()=>buildGrassCorridor(route,[route],0,10001,2000,[]),/section/i)
  assert.throws(()=>buildGrassCorridor(route,[route],2000,8000,100,[]),/width/i)
})

test('fits a straight pass inside both flat ends without changing the export',()=>{
  const draft=buildGrassCorridor(route,[route,existing],2000,8000,2000,[],footprint)
  assert.ok(draft.forward?.status==='fitted')
  assert.equal(draft.forward.insetMm,453)
  assert.equal(draft.forward.lengthMm,5094)
  assert.equal(draft.forward.turns,0)
  assert.deepEqual(draft.forward.points,[[2453,0],[7547,0]])
  const original=buildGrassCorridor(route,[route,existing],2000,8000,2000,[])
  assert.deepEqual(makeCorridorDraft(draft,route,sha,readAt,true),makeCorridorDraft(original,route,sha,readAt,true))
})

test('fits a forward bend and checks the whole pass against the corridor',()=>{
  const bend:MapFeature={...route,points:[[-4000,-2000],[0,-2000],[0,2000]]}
  const draft=buildGrassCorridor(bend,[bend],1000,6000,1200,[],footprint)
  assert.ok(draft.forward?.status==='fitted')
  assert.equal(draft.forward.turns,1)
  assert.ok(draft.forward.lengthMm<draft.lengthMm-2*draft.forward.insetMm)
  assert.deepEqual(draft.forward.points[0],[-2547,-2000])
  assert.deepEqual(draft.forward.points.at(-1),[0,-453])
  const geometry=areaClearance([draft.boundary.map(([x,y])=>({x,y}))])
  const points=draft.forward.points.map(([x,y])=>({x,y}))
  assert.ok(geometry.inside(points[0]))
  assert.ok(points.every((point,index)=>!index || geometry.clear(points[index-1],point,footprint.clearanceMm)))
})

test('separates narrow, short, tight and conflicting corridor cases',()=>{
  const tight:MapFeature={...route,points:[[0,0],[3000,0],[3000,500],[6000,500]]}
  const bend:MapFeature={...route,points:[[0,0],[4000,0],[4000,4000]]}
  const exclusion=polygon('trees','stay_out',[[4800,500],[5700,500],[5700,1600],[4800,1600]])
  assert.equal(buildGrassCorridor(route,[route],2000,8000,800,[],footprint).forward?.status,'width')
  assert.equal(buildGrassCorridor(route,[route],2000,2500,2000,[],footprint).forward?.status,'length')
  assert.equal(buildGrassCorridor(tight,[tight],0,6500,2000,[],footprint).forward?.status,'turn_room')
  assert.equal(buildGrassCorridor(bend,[bend],0,8000,1000,[],{...footprint,turnRadiusMm:2000}).forward?.status,'clearance')
  const conflicted=buildGrassCorridor(route,[route,exclusion],2000,8000,2000,[],footprint)
  assert.equal(conflicted.forward?.status,'conflict')
  assert.throws(()=>makeCorridorDraft(conflicted,route,sha,readAt,true),/resolve the corridor/i)
  assert.throws(()=>buildGrassCorridor(route,[route],0,8000,2000,[],{...footprint,turnRadiusMm:0}),/turn radius/i)
})

test('compares cut area and separate starts inside the selected grass corridor',()=>{
  const draft=buildGrassCorridor(route,[route,existing],2000,8000,2000,[],{...footprint,coverage:{cutWidthMm:240}})
  const cut=draft.coverage
  assert.ok(cut?.status==='ready' && cut.forward && cut.stripes)
  assert.equal(cut.bearingDeg,90)
  const expected=5094*240+Math.PI*120**2
  assert.ok(Math.abs(cut.forward.cutMm2-expected)<expected*0.01)
  assert.equal(cut.forward.remainingMm2,draft.areaMm2-cut.forward.cutMm2)
  assert.equal(cut.forward.passes,1)
  assert.equal(cut.forward.runs,1)
  assert.ok(cut.stripes.cutMm2>cut.forward.cutMm2)
  assert.equal(cut.stripes.remainingMm2,draft.areaMm2-cut.stripes.cutMm2)
  assert.ok(cut.stripes.runs>1)
  assert.equal(cut.stripes.starts.length,cut.stripes.runs)
  assert.ok(cut.stripes.swath.flat().every(([x,y])=>x>=2000&&x<=8000&&Math.abs(y)<=1000))
  const original=buildGrassCorridor(route,[route,existing],2000,8000,2000,[])
  assert.deepEqual(makeCorridorDraft(draft,route,sha,readAt,true),makeCorridorDraft(original,route,sha,readAt,true))
})

test('counts a fitted centerline bend as cutting within signed map coordinates',()=>{
  const bend:MapFeature={...route,points:[[-4000,-2000],[0,-2000],[0,2000]]}
  const draft=buildGrassCorridor(bend,[bend],1000,6000,1200,[],{...footprint,coverage:{cutWidthMm:240,stripeBearingDeg:0}})
  assert.ok(draft.forward?.status==='fitted' && draft.coverage?.status==='ready' && draft.coverage.forward)
  assert.equal(draft.coverage.bearingDeg,0)
  assert.equal(draft.coverage.forward.passes,1)
  assert.ok(draft.coverage.forward.cutMm2>draft.forward.lengthMm*240)
  assert.ok(draft.coverage.forward.swath.flat().some(([x,y])=>x<-2000 && y<-2000))
})

test('coverage distinguishes conflicts, invalid settings, no fit and the stripe limit',()=>{
  const options={...footprint,coverage:{cutWidthMm:240}}
  const exclusion=polygon('trees','stay_out',[[4800,500],[5700,500],[5700,1600],[4800,1600]])
  assert.equal(buildGrassCorridor(route,[route,exclusion],2000,8000,2000,[],options).coverage?.status,'conflict')
  const tooWide=buildGrassCorridor(route,[route],2000,8000,2000,[],{...options,coverage:{cutWidthMm:950}})
  assert.equal(tooWide.coverage?.status,'cutter_width')
  assert.equal(tooWide.forward?.status,'fitted')
  const badBearing={...options,coverage:{cutWidthMm:240,stripeBearingDeg:360}}
  assert.equal(buildGrassCorridor(route,[route],2000,8000,2000,[],badBearing).coverage?.status,'bearing')
  const narrow=buildGrassCorridor(route,[route],2000,8000,800,[],options).coverage
  assert.ok(narrow?.status==='ready')
  assert.equal(narrow.forward,null)
  assert.equal(narrow.stripes,null)
  assert.equal(narrow.stripeLimited,false)
  const long:MapFeature={...route,points:[[0,0],[200000,0]]}
  const limited=buildGrassCorridor(long,[long],0,200000,2000,[],{...options,coverage:{cutWidthMm:240,stripeBearingDeg:0}}).coverage
  assert.ok(limited?.status==='ready' && limited.forward)
  assert.equal(limited.stripeLimited,true)
  assert.equal(limited.stripes,null)
})

test('checks each stripe start from a forward-facing point on the selected transport section',()=>{
  const near=buildGrassCorridor(route,[route],2000,8000,2000,[],{...footprint,
    coverage:{cutWidthMm:240,approachFrom:'start'}}).coverage
  assert.ok(near?.status==='ready' && near.stripes && near.approach?.status==='ready')
  assert.deepEqual(near.approach.origin,[2453,0])
  assert.ok(near.approach.forward?.status==='clear' && near.approach.forward.fit?.status==='fitted')
  assert.equal(near.approach.forward.fit.lengthMm,0)
  assert.equal(near.approach.stripes.length,near.stripes.runs)
  const fitted=near.approach.stripes.map((approach,index)=>({approach,index})).filter(({approach})=>
    approach.status==='clear' && approach.fit?.status==='fitted')
  assert.equal(fitted.length,1)
  const {approach,index}=fitted[0]
  assert.ok(approach.status==='clear' && approach.fit?.status==='fitted')
  assert.ok(approach.fit.lengthMm>0)
  assert.deepEqual(approach.fit.points,[near.approach.origin,near.stripes.starts[index]])

  const far=buildGrassCorridor(route,[route],2000,8000,2000,[],{...footprint,
    coverage:{cutWidthMm:240,approachFrom:'end'}}).coverage
  assert.ok(far?.status==='ready' && far.approach?.status==='ready')
  assert.deepEqual(far.approach.origin,[7547,0])
  assert.ok(far.approach.forward?.status==='clear' && far.approach.forward.fit?.status==='no_fit')
  assert.equal(far.forward?.cutMm2,near.forward?.cutMm2)
})

test('reports an unavailable corridor handoff separately from the cutting pattern',()=>{
  const bend:MapFeature={...route,points:[[0,0],[225,0],[225,4000],[5000,4000]]}
  const coverage=buildGrassCorridor(bend,[bend],0,9000,1600,[],{...footprint,
    coverage:{cutWidthMm:240,approachFrom:'start'}}).coverage
  assert.ok(coverage?.status==='ready' && coverage.stripes)
  assert.equal(coverage.approach?.status,'entry_clearance')
})

test('keeps a turned stripe approach inside a bent corridor',()=>{
  const hook:MapFeature={...route,points:[[0,0],[3000,0],[4500,2000],[4500,6000]]}
  const draft=buildGrassCorridor(hook,[hook],0,9500,2600,[],{...footprint,
    coverage:{cutWidthMm:240,stripeBearingDeg:75,approachFrom:'start'}})
  assert.ok(draft.coverage?.status==='ready' && draft.coverage.stripes && draft.coverage.approach?.status==='ready')
  const routeToStripe=draft.coverage.approach.stripes[0]
  assert.ok(routeToStripe.status==='clear' && routeToStripe.fit?.status==='fitted')
  assert.ok(routeToStripe.fit.lengthMm>3000 && routeToStripe.fit.turns>=2)
  assert.deepEqual(routeToStripe.fit.points[0],draft.coverage.approach.origin)
  assert.deepEqual(routeToStripe.fit.points.at(-1),draft.coverage.stripes.starts[0])
  const geometry=areaClearance([draft.boundary.map(([x,y])=>({x,y}))])
  const points=routeToStripe.fit.points.map(([x,y])=>({x,y}))
  assert.ok(geometry.inside(points[0]))
  assert.ok(points.every((point,index)=>!index || geometry.clear(points[index-1],point,footprint.clearanceMm)))
})

test('fits a continuous visit through more than one stripe run in a bent corridor',()=>{
  const hook:MapFeature={...route,points:[[0,0],[3000,0],[4500,2000],[4500,6000]]}
  const options={...footprint,coverage:{cutWidthMm:240,stripeBearingDeg:75,approachFrom:'start' as const}}
  const draft=buildGrassCorridor(hook,[hook],0,9500,2600,[],{...options,coverage:{...options.coverage,estimateVisit:true}})
  const coverage=draft.coverage
  assert.ok(coverage?.status==='ready' && coverage.approach?.status==='ready' && coverage.stripes && coverage.visit?.status==='ready')
  const {visit}=coverage
  assert.equal(visit.reservedEnds,true)
  assert.ok(visit.order.length>=2 && visit.order.length<=8)
  assert.equal(new Set(visit.order).size,visit.order.length)
  assert.ok(visit.order.every(index=>index>=1 && index<=8))
  assert.equal(visit.transfers.length,visit.order.length)
  assert.deepEqual(visit.transfers[0].points[0],coverage.approach.origin)
  assert.ok(visit.transfers.slice(1).every(link=>link.lengthMm>0))
  assert.equal(visit.transferMm,visit.transfers.reduce((sum,link)=>sum+link.lengthMm,0))
  assert.ok(visit.cutMm2>0 && visit.cutMm2<coverage.stripes.cutMm2)
  assert.equal(visit.remainingMm2,draft.areaMm2-visit.cutMm2)
  const geometry=areaClearance([draft.boundary.map(([x,y])=>({x,y}))])
  for (const link of visit.transfers) {
    const points=link.points.map(([x,y])=>({x,y}))
    assert.ok(geometry.inside(points[0]))
    assert.ok(points.every((point,index)=>!index || geometry.clear(points[index-1],point,footprint.clearanceMm)))
  }
  const base=buildGrassCorridor(hook,[hook],0,9500,2600,[],options).coverage
  assert.ok(base?.status==='ready')
  assert.equal(base.visit,undefined)
  assert.deepEqual(coverage.stripes,base.stripes)
})

test('keeps the reachable full-length stripe when reserving ends cannot add cut',()=>{
  const draft=buildGrassCorridor(route,[route],2000,8000,2000,[],{...footprint,
    coverage:{cutWidthMm:240,approachFrom:'start',estimateVisit:true}})
  assert.ok(draft.coverage?.status==='ready' && draft.coverage.stripes && draft.coverage.visit?.status==='ready')
  const {visit}=draft.coverage
  assert.deepEqual(visit.order,[3])
  assert.equal(visit.reservedEnds,false)
  assert.ok(visit.cutMm2<draft.coverage.stripes.cutMm2)
  assert.equal(visit.transfers.length,1)
  assert.deepEqual(visit.transfers[0].points.at(-1),draft.coverage.stripes.starts[2])
})

test('finds the best stripe visit that can leave the bent corridor at the selected end',()=>{
  const hook:MapFeature={...route,points:[[0,0],[3000,0],[4500,2000],[4500,6000]]}
  const options={...footprint,coverage:{cutWidthMm:240,stripeBearingDeg:75,approachFrom:'start' as const,estimateVisit:true}}
  const draft=buildGrassCorridor(hook,[hook],0,9500,2600,[],{...options,coverage:{...options.coverage,finishAt:'end'}})
  const baseline=buildGrassCorridor(hook,[hook],0,9500,2600,[],options)
  assert.ok(draft.coverage?.status==='ready' && draft.coverage.visit?.status==='ready' && draft.coverage.visit.exit?.status==='ready')
  assert.ok(baseline.coverage?.status==='ready')
  const {exit,...open}=draft.coverage.visit
  assert.deepEqual(open,baseline.coverage.visit)
  assert.equal(open.order.at(-1),6)
  assert.equal(exit.end,'end')
  assert.equal(exit.plan.order.at(-1),5)
  assert.ok(exit.plan.order.length>=2 && exit.plan.cutMm2<open.cutMm2)
  assert.deepEqual(exit.transfer.points.at(-1),[4500,5547])
  const [before,finish]=exit.transfer.points.slice(-2)
  assert.ok(finish[1]>before[1] && Math.atan2(Math.abs(finish[0]-before[0]),finish[1]-before[1])<=Math.acos(1-1/footprint.turnRadiusMm))
  const geometry=areaClearance([draft.boundary.map(([x,y])=>({x,y}))])
  const points=exit.transfer.points.map(([x,y])=>({x,y}))
  assert.ok(geometry.inside(points[0]))
  assert.ok(points.every((point,index)=>!index || geometry.clear(points[index-1],point,footprint.clearanceMm)))
})

test('keeps a direct exit separate from cutting and shows when the other exit cannot be fitted',()=>{
  const plan=(finishAt:'start'|'end')=>buildGrassCorridor(route,[route],2000,8000,2000,[],{...footprint,
    coverage:{cutWidthMm:240,approachFrom:'start',estimateVisit:true,finishAt}}).coverage
  const far=plan('end'),near=plan('start')
  assert.ok(far?.status==='ready' && far.visit?.status==='ready' && far.visit.exit?.status==='ready')
  const {exit,...open}=far.visit
  assert.equal(exit.plan.cutMm2,open.cutMm2)
  assert.deepEqual(exit.plan.swath,open.swath)
  assert.equal(exit.plan.transferMm,open.transferMm)
  assert.ok(Math.abs(exit.transfer.lengthMm-2)<1e-6)
  assert.ok(Math.abs(exit.plan.travelMm-open.travelMm-exit.transfer.lengthMm)<1e-6)
  assert.deepEqual(exit.transfer.points.at(-1),[7547,0])
  assert.ok(near?.status==='ready' && near.visit?.status==='ready')
  assert.deepEqual(near.visit.exit,{status:'no_fit',end:'start'})
  assert.equal(near.visit.cutMm2,open.cutMm2)
})
