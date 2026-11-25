import assert from 'node:assert/strict'
import {test} from 'node:test'
import {buildContourPreview} from '../src/contourPreview.ts'
import * as patternComparison from '../src/patternComparison.ts'
import {buildResumePriority} from '../src/resumePriority.ts'
import {prepareWorkArea} from '../src/workAreaGeometry.ts'
import type {ContourRunPlan} from '../src/contourRuns.ts'
import type {CoverageGrid} from '../src/resumePriority.ts'
import type {MapFeature} from '../src/SiteMapView.tsx'

const {comparePatterns}=patternComparison

function rectangle(id:string,kind:MapFeature['kind'],left:number,bottom:number,right:number,top:number):MapFeature {
  return {id,kind,shape:'polygon',label:id,points:[[left,bottom],[right,bottom],[right,top],[left,top]]}
}

const options={turnRadiusMm:400,clearanceMm:450,levelCount:4,compare:{cutWidthMm:240,stripeBearingDeg:90}}

test('compares complete contour and stripe patterns on the same area',()=>{
  const area=rectangle('area','work_area',-5000,-2000,7000,4500)
  const result=buildContourPreview(area,[area],600,700,options).comparison
  assert.ok(result?.status==='ready')
  assert.equal(result.targetMm2,78_000_000)
  assert.equal(result.outsideLevelLoops,0)
  assert.equal(result.contours.passes,4)
  assert.equal(result.contours.links,3)
  assert.equal(result.stripes.passes,8)
  assert.equal(result.stripes.runs,2)
  assert.equal(result.stripes.links,6)
  for (const run of result.stripeMotion) {
    for (let i=1;i<run.length;i++) assert.deepEqual(run[i-1].b,run[i].a)
    assert.ok(run.filter(segment=>segment.kind==='arc').every(arc=>arc.radiusMm>=options.turnRadiusMm))
  }
  for (const stats of [result.contours,result.stripes]) {
    assert.ok(stats.cutMm2>0 && stats.cutMm2<=result.targetMm2)
    assert.ok(stats.travelMm>0)
  }
})

test('one stripe has the area of its cutter capsule and no repeated pass',()=>{
  const area=rectangle('strip','work_area',0,0,4000,1000)
  const result=buildContourPreview(area,[area],600,2000,{...options,clearanceMm:150}).comparison
  assert.ok(result?.status==='ready')
  assert.equal(result.contours.cutMm2,0)
  assert.equal(result.stripes.passes,1)
  assert.equal(result.stripes.repeatMm2,0)
  const radius=options.compare.cutWidthMm/2
  const expected=result.stripes.travelMm*radius*2+Math.PI*radius**2
  assert.ok(Math.abs(result.stripes.cutMm2-expected)<expected*.01)
})

test('a single rounded contour counts the swath around the loop rather than the interior',()=>{
  const area=rectangle('lap','work_area',0,0,6000,3000)
  const result=buildContourPreview(area,[area],600,2000,options).comparison
  assert.ok(result?.status==='ready')
  assert.equal(result.contours.passes,1)
  assert.equal(result.contours.repeatMm2,0)
  const expected=result.contours.travelMm*options.compare.cutWidthMm
  assert.ok(Math.abs(result.contours.cutMm2-expected)<expected*.01)
})

test('counts distinct-pass overlap without including unplanned contour levels',()=>{
  const area=rectangle('dense','work_area',0,0,5000,2000)
  const preview=buildContourPreview(area,[area],500,100,{...options,levelCount:2})
  const result=preview.comparison
  assert.ok(result?.status==='ready')
  assert.equal(result.outsideLevelLoops,preview.loops.length-2)
  assert.ok(result.stripes.repeatMm2>0)
  assert.ok(result.stripes.cutMm2<result.targetMm2)
})

test('leaves stripe turns disconnected across a stay-out zone',()=>{
  const area=rectangle('area','work_area',0,0,10000,6000)
  const exclusion=rectangle('divider','stay_out',4500,-500,5500,6500)
  const result=buildContourPreview(area,[area,exclusion],600,700,options).comparison
  assert.ok(result?.status==='ready')
  assert.equal(result.targetMm2,54_000_000)
  for (const run of result.stripeMotion) {
    const left=run[0].a.x<4500
    assert.ok(run.every(segment=>[segment.a,segment.b].every(p=>left?p.x<4500:p.x>5500)))
  }
  assert.ok(result.stripes.links>0)
})

test('moves a stripe turn inward when its arc would reach a headland exclusion',()=>{
  const area=rectangle('area','work_area',0,0,10000,4100)
  const exclusion=rectangle('headland','stay_out',9520,930,9780,1170)
  const preview=(features:MapFeature[])=>buildContourPreview(area,features,600,1000,{...options,clearanceMm:350}).comparison
  const open=preview([area]), blocked=preview([area,exclusion])
  assert.ok(open?.status==='ready' && blocked?.status==='ready')
  const firstTurn=(plan:typeof open)=>plan.stripeMotion[0].find(segment=>segment.kind==='arc')
  assert.ok(firstTurn(open)?.a.x>9100)
  assert.ok(firstTurn(blocked)?.a.x<8800)
})

test('uses the requested map bearing for the stripe passes',()=>{
  const area=rectangle('area','work_area',-3000,-2000,7000,4500)
  const bearing=32, radians=bearing*Math.PI/180
  const result=buildContourPreview(area,[area],600,500,{...options,compare:{...options.compare,stripeBearingDeg:bearing}}).comparison
  assert.ok(result?.status==='ready' && result.stripes.passes>0)
  for (const run of result.stripeMotion) {
    for (const segment of run) {
      if (segment.kind!=='line') continue
      const east=segment.b.x-segment.a.x, north=segment.b.y-segment.a.y
      assert.ok(Math.abs(east*Math.cos(radians)-north*Math.sin(radians))<1e-8)
    }
  }
})

test('preserves the contour preview when the stripe comparison exceeds its row limit',()=>{
  const area=rectangle('long','work_area',0,0,2000,40000)
  const preview=buildContourPreview(area,[area],600,50,options)
  assert.ok(preview.loops.length>0)
  assert.equal(preview.comparison?.status,'limited')
})

const asOf=Date.UTC(2026,10,10)
const oldCut=asOf-3*86_400_000

test('compares early cuts inside the edited area at the same travel budget',()=>{
  const before=rectangle('before','work_area',-5500,-2000,7500,4500)
  const area=rectangle('edited','work_area',-5000,-2000,7000,4500)
  const history={cell_size_mm:250,subcell_size_mm:50,cells:[
    {x_mm:4500,y_mm:3750,subcells:[[15,oldCut],[16,asOf-3_600_000]] as [number,number][]},
    {x_mm:2000,y_mm:3750,subcells:[[15,oldCut]] as [number,number][]},
    {x_mm:7250,y_mm:3750,subcells:[[15,oldCut]] as [number,number][]},
  ]}
  const plan=buildResumePriority(area,[area],history,asOf,24,true)
  assert.equal(buildResumePriority(before,[before],history,asOf,24,true).olderMm2,7500)
  assert.equal(plan.olderMm2,5000)
  const compare=(budgetMm:number)=>buildContourPreview(area,[area],600,700,{
    ...options,compare:{...options.compare,resume:{plan,budgetMm}},
  }).comparison
  const early=compare(2000),later=compare(5000)
  assert.ok(early?.status==='ready' && early.resume?.status==='ready')
  assert.ok(later?.status==='ready' && later.resume?.status==='ready')
  assert.equal(early.resume.olderTargetMm2,5000)
  assert.equal(early.resume.contours.travelMm,2000)
  assert.equal(early.resume.stripes.travelMm,2000)
  assert.equal(early.resume.contours.olderMm2,2500)
  assert.equal(early.resume.stripes.olderMm2,0)
  assert.ok((early.resume.contours.unknownMm2??0)>0)
  assert.equal(later.resume.contours.olderMm2,5000)

  const turnPlan=buildResumePriority(area,[area],{...history,cells:[
    {x_mm:6500,y_mm:-500,subcells:[[1,oldCut]]},
  ]},asOf,24,false)
  const partialTurn=buildContourPreview(area,[area],600,700,{
    ...options,compare:{...options.compare,resume:{plan:turnPlan,budgetMm:12000}},
  }).comparison
  assert.ok(partialTurn?.status==='ready' && partialTurn.resume?.status==='ready')
  const [line,turn]=partialTurn.stripeMotion[0]
  assert.ok(line.kind==='line' && turn.kind==='arc')
  const lineMm=Math.hypot(line.b.x-line.a.x,line.b.y-line.a.y)
  assert.ok(lineMm<12000 && 12000<lineMm+turn.radiusMm*Math.abs(turn.angle))
  assert.equal(partialTurn.resume.stripes.travelMm,12000)
  assert.equal(partialTurn.resume.stripes.olderMm2,0)
})

test('counts fitted link travel without crediting cuts on links or later runs',()=>{
  const area=rectangle('area','work_area',10000,-20000,16000,-17000)
  const {allowed,originX,originY}=prepareWorkArea(area,[area])
  const history={cell_size_mm:250,subcell_size_mm:50,cells:[
    {x_mm:11000,y_mm:-19250,subcells:[[0,oldCut]] as [number,number][]},
    {x_mm:12750,y_mm:-19250,subcells:[[0,oldCut]] as [number,number][]},
    {x_mm:14000,y_mm:-18250,subcells:[[0,oldCut]] as [number,number][]},
  ]}
  const plan=buildResumePriority(area,[area],history,asOf,24,false)
  const point=(x:number,y=800)=>({x,y})
  const route:ContourRunPlan={origin:{x:originX,y:originY},limited:false,unroutedLoops:0,runs:[
    {loops:2,motion:[{kind:'line',a:point(500),b:point(2500)},
      {kind:'link',a:point(2500),b:point(3500),control1:point(2800),control2:point(3200)},
      {kind:'line',a:point(3500),b:point(4500)}]},
    {loops:1,motion:[{kind:'line',a:point(3500,1800),b:point(4500,1800)}]},
  ]}
  const compare=(budgetMm:number)=>comparePatterns(allowed,route,700,options,0,{
    ...options.compare,resume:{plan,budgetMm},
  })
  const partial=compare(2600),fullRun=compare(10000)
  assert.ok(partial.status==='ready' && partial.resume?.status==='ready')
  assert.ok(fullRun.status==='ready' && fullRun.resume?.status==='ready')
  assert.equal(partial.resume.contours.travelMm,2600)
  assert.equal(fullRun.resume.contours.travelMm,4000)
  assert.equal(fullRun.contours.travelMm,5000)
  assert.equal(partial.resume.olderTargetMm2,7500)
  assert.equal(partial.resume.contours.olderMm2,2500)
  assert.equal(fullRun.resume.contours.olderMm2,2500)
  assert.equal(fullRun.resume.contours.unknownMm2,null)
})

test('ranks later passes and separate fitted runs without changing the pattern geometry',()=>{
  const area=rectangle('edited','work_area',-5000,-2000,7000,4500)
  const history:CoverageGrid={cell_size_mm:250,subcell_size_mm:50,cells:[
    {x_mm:4500,y_mm:3750,subcells:[[15,oldCut]]},
    {x_mm:3000,y_mm:3000,subcells:[[20,oldCut],[21,oldCut]]},
    {x_mm:-4000,y_mm:-500,subcells:[[0,oldCut]]},
  ]}
  const plan=buildResumePriority(area,[area],history,asOf,24,true)
  const plain=buildContourPreview(area,[area],600,700,options)
  const ranked=buildContourPreview(area,[area],600,700,{
    ...options,compare:{...options.compare,resume:{plan,budgetMm:2000,rankStarts:true}},
  })
  const result=ranked.comparison,baseline=plain.comparison
  assert.ok(result?.status==='ready' && result.resume?.status==='ready' && result.resume.ranking?.status==='ready')
  assert.ok(baseline?.status==='ready' && ranked.forward)
  const {contours,stripes}=result.resume.ranking
  assert.equal(result.resume.contours.olderMm2,2500)
  assert.equal(result.resume.stripes.olderMm2,0)
  assert.equal(contours.best.olderMm2,5000)
  assert.equal(stripes.best.olderMm2,2500)
  assert.equal(contours.best.travelMm,2000)
  assert.equal(stripes.best.travelMm,2000)
  const firstLink=ranked.forward.runs[0].motion.findIndex(motion=>motion.kind==='link')
  assert.deepEqual(contours.best.start,{run:1,pass:2,offset:firstLink+1,point:ranked.forward.runs[0].motion[firstLink+1].a,heading:{x:-1,y:0}})
  assert.equal(stripes.best.start?.run,2)
  assert.equal(stripes.best.start?.pass,1)
  assert.deepEqual(stripes.best.start?.point,result.stripeMotion[1][0].a)
  assert.equal(stripes.best.start?.heading?.x,1)
  assert.ok(Math.abs(stripes.best.start?.heading?.y??1)<1e-12)
  assert.deepEqual([contours.checked,contours.available,stripes.checked,stripes.available],[4,4,8,8])
  assert.deepEqual(ranked.forward,plain.forward)
  assert.deepEqual(result.stripeMotion,baseline.stripeMotion)
  assert.deepEqual(result.contours,baseline.contours)
  assert.deepEqual(result.stripes,baseline.stripes)
})

test('keeps the earlier start on ties and reports the candidate scan limit',()=>{
  const area=rectangle('area','work_area',0,0,5000,5000)
  const {allowed}=prepareWorkArea(area,[area])
  const history:CoverageGrid={cell_size_mm:250,subcell_size_mm:50,cells:[
    {x_mm:1000,y_mm:500,subcells:[[0,oldCut]]},
    {x_mm:1000,y_mm:750,subcells:[[0,oldCut]]},
    {x_mm:1000,y_mm:3500,subcells:[[0,oldCut],[1,oldCut]]},
  ]}
  const plan=buildResumePriority(area,[area],history,asOf,24,false)
  const route:ContourRunPlan={origin:{x:0,y:0},limited:false,unroutedLoops:0,runs:
    Array.from({length:13},(_,index)=>{
      const y=500+index*250
      return {loops:1,motion:[{kind:'line',a:{x:500,y},b:{x:2500,y}}]}
    })}
  const result=comparePatterns(allowed,route,700,options,0,{
    ...options.compare,resume:{plan,budgetMm:1000,rankStarts:true},
  })
  assert.ok(result.status==='ready' && result.resume?.status==='ready' && result.resume.ranking?.status==='ready')
  const choice=result.resume.ranking.contours
  assert.deepEqual([choice.checked,choice.available],[12,13])
  assert.equal(choice.best.olderMm2,2500)
  assert.deepEqual(choice.best,result.resume.contours)
  assert.deepEqual(choice.best.start,{run:1,pass:1,offset:0,point:{x:500,y:500},heading:{x:1,y:0}})
  assert.equal(choice.starts.length,12)
})

test('charges approach travel before mowing and can reverse the cut-only ranking',()=>{
  const area=rectangle('area','work_area',0,0,16000,8000)
  const {allowed}=prepareWorkArea(area,[area])
  const history:CoverageGrid={cell_size_mm:250,subcell_size_mm:50,cells:[
    {x_mm:3500,y_mm:1500,subcells:[[0,oldCut]]},
    {x_mm:7500,y_mm:1500,subcells:[[0,oldCut],[1,oldCut]]},
  ]}
  const plan=buildResumePriority(area,[area],history,asOf,24,false)
  const route:ContourRunPlan={origin:{x:0,y:0},limited:false,unroutedLoops:0,runs:[
    {loops:1,motion:[{kind:'line',a:{x:2000,y:1500},b:{x:5500,y:1500}}]},
    {loops:1,motion:[{kind:'line',a:{x:6500,y:1500},b:{x:11000,y:1500}}]},
  ]}
  const comparison=comparePatterns(allowed,route,700,options,0,{
    ...options.compare,resume:{plan,budgetMm:6000,rankStarts:true},
  })
  assert.ok(comparison.status==='ready' && comparison.resume?.status==='ready' && comparison.resume.ranking?.status==='ready')
  const cutOnly=comparison.resume.ranking.contours
  assert.equal(cutOnly.best.start?.run,2)
  assert.equal(cutOnly.best.olderMm2,5000)
  const routes={contours:route.runs.map(run=>run.motion),stripes:[]}
  const starts={contours:cutOnly.starts,stripes:[]}
  const budget=(limitMm:number)=>patternComparison.buildResumeTravelBudget(area,[area],[1000,1500],plan,routes,{
    starts,limitMm,cutWidthMm:240,clearanceMm:450,turnRadiusMm:400,
  }).contours
  const balanced=budget(6000)
  assert.equal(balanced.checked,2)
  assert.equal(balanced.noFit,0)
  assert.equal(balanced.overBudget,0)
  assert.ok(balanced.best && balanced.best.cut.start)
  assert.equal(balanced.best.cut.start.run,1)
  assert.equal(balanced.best.approachMm,1000)
  assert.equal(balanced.best.cut.travelMm,3500)
  assert.equal(balanced.best.cut.olderMm2,2500)
  const zero=budget(1000)
  assert.equal(zero.overBudget,1)
  assert.ok(zero.best)
  assert.equal(zero.best.approachMm,1000)
  assert.equal(zero.best.cut.travelMm,0)
  assert.equal(zero.best.cut.olderMm2,0)
  assert.deepEqual(zero.best.cut.swath,[])
})

test('counts an unfitted approach without giving it cutting credit',()=>{
  const area=rectangle('narrow','work_area',0,0,12000,1400)
  const history:CoverageGrid={cell_size_mm:250,subcell_size_mm:50,cells:[
    {x_mm:7000,y_mm:750,subcells:[[0,oldCut]]},
  ]}
  const plan=buildResumePriority(area,[area],history,asOf,24,true)
  const result=patternComparison.buildResumeTravelBudget(area,[area],[1000,700],plan,{
    contours:[],stripes:[[{kind:'line',a:{x:8000,y:700},b:{x:6000,y:700}}]],
  },{limitMm:15000,cutWidthMm:240,clearanceMm:400,turnRadiusMm:1000,starts:{contours:[],
    stripes:[{run:1,pass:1,offset:0,point:{x:8000,y:700},heading:{x:-1,y:0}}]}})
  assert.equal(result.stripes.checked,1)
  assert.equal(result.stripes.noFit,1)
  assert.equal(result.stripes.overBudget,0)
  assert.equal(result.stripes.best,null)
})
