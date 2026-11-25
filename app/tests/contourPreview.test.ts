import assert from 'node:assert/strict'
import {test} from 'node:test'
import {buildContourPreview} from '../src/contourPreview.ts'
import {buildContourRuns} from '../src/contourRuns.ts'
import type {RouteMotion} from '../src/routeMotion.ts'
import {prepareWorkArea} from '../src/workAreaGeometry.ts'
import type {MapFeature} from '../src/SiteMapView.tsx'

function rectangle(id: string, kind: MapFeature['kind'], left: number, top: number, right: number, bottom: number): MapFeature {
  return {id, kind, shape:'polygon', label:id, points:[[left,top],[right,top],[right,bottom],[left,bottom]]}
}

test('insets concentric loops at the selected spacing in the original signed map coordinates', () => {
  const area = rectangle('area', 'work_area', -1000, -2000, 5000, 2000)
  const result = buildContourPreview(area, [area], 500, 1000)
  assert.equal(result.loops.length, 2)
  assert.equal(result.lengthMm, 24000)
  assert.equal(result.limited, false)
  assert.deepEqual(result.loops.map(loop => [Math.min(...loop.map(p => p[0])), Math.min(...loop.map(p => p[1]))]),
    [[-500, -1500], [500, -500]])
})

test('keeps overlapping exclusions out of the loops even with reversed input winding', () => {
  const area = rectangle('area', 'work_area', 0, 0, 10000, 10000)
  const first = rectangle('first', 'stay_out', 2000, 2000, 6000, 6000)
  const second = rectangle('second', 'stay_out', 4000, 3000, 8000, 7000)
  second.points.reverse()
  const result = buildContourPreview(area, [area, first, second], 500, 1000)
  assert.ok(result.loops.length >= 2)
  for (const loop of result.loops) {
    for (let i = 0; i < loop.length; i++) {
      const [ax, ay] = loop[i], [bx, by] = loop[(i + 1) % loop.length]
      const samples = Math.ceil(Math.hypot(bx - ax, by - ay) / 20)
      for (let j = 0; j <= samples; j++) {
        const x = ax + (bx - ax) * j / samples, y = ay + (by - ay) * j / samples
        assert.ok(x >= 500 && x <= 9500 && y >= 500 && y <= 9500)
        for (const [[left,top],,[right,bottom]] of [first.points, [...second.points].reverse()]) {
          const distance = Math.hypot(Math.max(left - x, x - right, 0), Math.max(top - y, y - bottom, 0))
          assert.ok(distance >= 497, `Exclusion clearance fell to ${distance} mm`)
        }
      }
    }
  }
})

test('splits a narrow connection into closed loops without drawing a connecting move', () => {
  const area: MapFeature = {id:'neck', label:'Neck', kind:'work_area', shape:'polygon',
    points:[[0,0],[6000,0],[6000,2700],[8000,2700],[8000,0],[14000,0],
      [14000,6000],[8000,6000],[8000,3300],[6000,3300],[6000,6000],[0,6000]]}
  const result = buildContourPreview(area, [area], 500, 1500)
  assert.equal(result.loops.length, 4)
  assert.equal(result.loops.filter(loop => loop.every(([x]) => x < 7000)).length, 2)
  assert.equal(result.loops.filter(loop => loop.every(([x]) => x > 7000)).length, 2)
})

test('returns no loops when the area is excluded and exposes the preview limit', () => {
  const area = rectangle('area', 'work_area', 0, 0, 100000, 100000)
  const excluded = {...area, id:'excluded', kind:'stay_out'} as const
  assert.deepEqual(buildContourPreview(area, [area, excluded], 500, 1000), {loops:[],lengthMm:0,limited:false})
  const bounded = buildContourPreview(area, [area], 50, 50)
  assert.equal(bounded.loops.length, 256)
  assert.equal(bounded.limited, true)
  assert.throws(() => buildContourPreview(area, [area, {...excluded, kind:'other_boundary'}], 500, 200), /unclassified/)
  assert.throws(() => buildContourPreview(area, [area], 500, 0), /spacing/)
})

const turn = {turnRadiusMm:400,clearanceMm:350}

function tangent(segment:RouteMotion,end:boolean) {
  if (segment.kind==='arc') {
    const p=end?segment.b:segment.a
    const direction=Math.sign(segment.angle)
    return {x:-(p.y-segment.center.y)*direction,y:(p.x-segment.center.x)*direction}
  }
  const a=segment.kind==='link' && end?segment.control2:segment.a
  const b=segment.kind==='link' && !end?segment.control1:segment.b
  return {x:b.x-a.x,y:b.y-a.y}
}

test('connects complete rounded passes with forward tangent links', () => {
  const area=rectangle('long','work_area',-5000,-2000,7000,4500)
  const result=buildContourPreview(area,[area],600,700,turn)
  const plan=result.forward
  assert.ok(plan)
  assert.equal(plan.runs.length,1)
  assert.equal(plan.unroutedLoops,0)
  assert.equal(plan.runs[0].loops,result.loops.length)
  const motions=plan.runs[0].motion
  assert.equal(motions.filter(m=>m.kind==='arc').length,4*result.loops.length)
  assert.equal(motions.filter(m=>m.kind==='link').length,result.loops.length-1)
  assert.deepEqual(plan.origin,{x:-5000,y:-2000})
  for (let i=1;i<motions.length;i++) {
    const previous=motions[i-1], next=motions[i]
    assert.deepEqual(previous.b,next.a)
    const a=tangent(previous,true), b=tangent(next,false)
    const alignment=(a.x*b.x+a.y*b.y)/(Math.hypot(a.x,a.y)*Math.hypot(b.x,b.y))
    assert.ok(alignment>1-1e-10)
  }
  for (const m of motions) {
    if (m.kind==='arc') assert.equal(m.radiusMm,turn.turnRadiusMm)
    if (m.kind!=='link') continue
    const a=tangent(m,false)
    const delta=(p:typeof m.a,q:typeof m.a)=>[p.x-q.x,p.y-q.y] as const
    const u=delta(m.control1,m.a), v=delta(m.control2,m.control1), w=delta(m.b,m.control2)
    for (let i=0;i<=100;i++) {
      const t=i/100, s=1-t
      const vx=3*(s*s*u[0]+2*s*t*v[0]+t*t*w[0]), vy=3*(s*s*u[1]+2*s*t*v[1]+t*t*w[1])
      const ax=6*(s*(v[0]-u[0])+t*(w[0]-v[0])), ay=6*(s*(v[1]-u[1])+t*(w[1]-v[1]))
      assert.ok(vx*a.x+vy*a.y>0)
      assert.ok(Math.abs(vx*ay-vy*ax)/Math.hypot(vx,vy)**3<=1/turn.turnRadiusMm)
    }
  }
})

test('keeps exclusion-separated lobes in separate forward runs', () => {
  const area=rectangle('separate','work_area',0,0,24700,9200)
  const exclusion=rectangle('divider','stay_out',12000,-50,12700,9250)
  const plan=buildContourPreview(area,[area,exclusion],600,2000,turn).forward
  assert.ok(plan)
  assert.equal(plan.runs.length,2)
  for (const {motion,loops} of plan.runs) {
    assert.equal(loops,2)
    const side=motion[0].a.x<12000
    assert.ok(motion.every(m=>(m.a.x<12000)===side && (m.b.x<12000)===side))
  }
})

test('rejects a candidate whose endpoints fit but whose curve crosses a stay-out', () => {
  const area=rectangle('map','work_area',0,0,14000,7000)
  const stripe=rectangle('stripe','stay_out',0,3100,14000,3500)
  const rings=[1000,4000].map((y,level)=>({level,
    points:rectangle('loop','work_area',1000,y,13000,y+1500).points.map(([x,y])=>({x,y})),
  }))
  const plan=(features:MapFeature[])=>buildContourRuns(prepareWorkArea(area,features).allowed,
    rings,2000,{x:0,y:0},turn)
  assert.equal(plan([area]).runs[0].loops,2)
  const split=plan([area,stripe])
  assert.equal(split.unroutedLoops,0)
  assert.deepEqual(split.runs.map(run=>run.loops),[1,1])
  assert.ok(split.runs.every(run=>run.motion.every(segment=>segment.kind!=='link')))
})

test('supports the rounded offset of rotated map edges', () => {
  const area=rectangle('rotated','work_area',0,0,14000,6000)
  const angle=.31
  area.points=area.points.map(([x,y])=>[Math.round(x*Math.cos(angle)-y*Math.sin(angle)),Math.round(x*Math.sin(angle)+y*Math.cos(angle))])
  const plan=buildContourPreview(area,[area],600,700,turn).forward
  assert.ok(plan?.runs.some(run=>run.loops>=3))
})

test('leaves raw loops available when the configured radius or clearance cannot fit', () => {
  const area=rectangle('tight','work_area',0,0,7000,3000)
  const raw=buildContourPreview(area,[area],500,1500)
  assert.equal(raw.loops.length,1)
  for (const options of [{...turn,turnRadiusMm:1200},{...turn,clearanceMm:500}]) {
    const result=buildContourPreview(area,[area],500,1500,options)
    assert.deepEqual(result.loops,raw.loops)
    assert.equal(result.forward?.unroutedLoops,1)
    assert.deepEqual(result.forward?.runs,[])
  }
  assert.throws(()=>buildContourPreview(area,[area],500,1500,{...turn,turnRadiusMm:0}),/turn radius/i)
})

test('limits the forward route to the requested contour levels', () => {
  const area=rectangle('long','work_area',0,0,12000,6500)
  const result=buildContourPreview(area,[area],600,700,{...turn,firstLevel:2,levelCount:2})
  assert.equal(result.loops.length,4)
  assert.equal(result.forward?.firstLevel,2)
  assert.equal(result.forward?.lastLevel,3)
  assert.deepEqual(result.forward?.runs.map(run=>run.loops),[2])
  assert.throws(()=>buildContourPreview(area,[area],600,700,{...turn,firstLevel:0,levelCount:2}),/route levels/i)
})

test('does not spend the link budget comparing distant groups', () => {
  const area=rectangle('large','work_area',0,0,1_001_000,11_000)
  const loops=(level:number)=>Array.from({length:100},(_,index)=>{
    const x=1000+index*10000+level*700, y=1000+level*700, span=8000-level*1400
    const points=[[500,0],[span-500,0],[span,500],[span,span-500],
      [span-500,span],[500,span],[0,span-500],[0,500]].map(([a,b])=>({x:x+a,y:y+b}))
    return {level,points}
  })
  const plan=buildContourRuns(prepareWorkArea(area,[area]).allowed,[...loops(0),...loops(1)],700,{x:0,y:0},turn)
  assert.equal(plan.limited,false)
  assert.equal(plan.runs.length,100)
  assert.ok(plan.runs.every(run=>run.loops===2))
})
