import assert from 'node:assert/strict'
import {test} from 'node:test'
import {buildResumePriority} from '../src/resumePriority.ts'
import type {CoverageView} from '../src/CuttingCoverage.tsx'
import type {MapFeature} from '../src/SiteMapView.tsx'

const now = Date.UTC(2026,10,10)
const hour = 3_600_000
const square = 2500

function box(id:string, kind:MapFeature['kind'], x:number, y:number, right:number, bottom:number):MapFeature {
  return {id,label:id,kind,shape:'polygon',points:[[x,y],[right,y],[right,bottom],[x,bottom]]}
}

function grid(...cells:CoverageView['cells']):Pick<CoverageView,'cell_size_mm'|'subcell_size_mm'|'cells'> {
  return {cell_size_mm:250,subcell_size_mm:50,cells}
}

test('ranks older recorded ground and keeps unknown ground distinct',()=>{
  const area = box('grass','work_area',-2000,0,4000,2000)
  const history = grid(
    {x_mm:0,y_mm:0,subcells:[[0,now-72*hour]]},
    {x_mm:-250,y_mm:0,subcells:[[0,now-48*hour],[1,now-hour]]},
  )
  const result = buildResumePriority(area,[area],history,now,24,true)
  assert.equal(result.blockMm,2000)
  assert.equal(result.allowedMm2,12_000_000)
  assert.equal(result.recentMm2,square)
  assert.equal(result.olderMm2,2*square)
  assert.equal(result.unknownMm2,12_000_000-3*square)
  assert.deepEqual(result.targets.slice(0,2).map(target=>target.oldestMs),[now-72*hour,now-48*hour])
  assert.ok(result.targets.slice(2).every(target=>target.kind==='unknown' && target.oldestMs===null))
  assert.ok(result.targets.some(target=>target.kind==='unknown' && target.bounds[0]===2000))
  const recordedOnly = buildResumePriority(area,[area],history,now,24,false)
  assert.equal(recordedOnly.targets.length,2)
  assert.equal(recordedOnly.unknownMm2,result.unknownMm2)
})

test('clips partial history to the edited shape and excludes stay-out ground from ages',()=>{
  const area = box('before','work_area',-100,0,300,250)
  const history = grid(
    {x_mm:-250,y_mm:0,subcells:[[3,now-96*hour],[4,now-72*hour]]},
    {x_mm:0,y_mm:0,subcells:[[0,now-48*hour],[1,now-hour]]},
  )
  const edited = box('after','work_area',-25,0,350,250)
  const stayOut = box('out','stay_out',-25,0,0,50)
  const first = buildResumePriority(area,[area],history,now,24,true)
  assert.equal(first.targets[0].oldestMs,now-96*hour)
  const revised = buildResumePriority(edited,[edited,stayOut],history,now,24,true)
  assert.equal(revised.allowedMm2,375*250-25*50)
  assert.equal(revised.olderMm2,square)
  assert.equal(revised.recentMm2,square)
  assert.equal(revised.targets[0].oldestMs,now-48*hour)
  assert.ok(revised.targets.every(target=>target.bounds[0]>=-25))
  assert.ok(revised.targets.some(target=>target.kind==='unknown' && target.bounds[2]===350))
  assert.equal(buildResumePriority(edited,[edited],history,now,24,true).olderMm2,square+25*50)
})

test('stays empty for a recently cut area and treats future timestamps as unknown',()=>{
  const area = box('small','work_area',0,0,50,50)
  const recent = buildResumePriority(area,[area],grid({x_mm:0,y_mm:0,subcells:[[0,now-hour]]}),now,24,true)
  assert.equal(recent.recentMm2,square)
  assert.equal(recent.targets.length,0)
  const future = buildResumePriority(area,[area],grid({x_mm:0,y_mm:0,subcells:[[0,now+hour]]}),now,24,true)
  assert.equal(future.unknownMm2,square)
  assert.equal(future.targets[0].kind,'unknown')
})

test('keeps holes and refuses ambiguous or unsupported inputs',()=>{
  const area = box('area','work_area',0,0,400,400)
  const hole = box('hole','stay_out',50,50,350,350)
  hole.points.reverse()
  const result = buildResumePriority(area,[area,hole],grid({x_mm:0,y_mm:0,subcells:[[6,now-96*hour]]}),now,24,true)
  assert.equal(result.allowedMm2,70_000)
  assert.equal(result.unknownMm2,70_000)
  assert.equal(result.olderMm2,0)
  assert.equal(result.targets[0].paths.length,2)
  assert.throws(()=>buildResumePriority(area,[area,{...hole,kind:'other_boundary'}],grid(),now,24,true),/unclassified/)
  assert.throws(()=>buildResumePriority(area,[area],{...grid(),subcell_size_mm:125},now,24,true),/coverage grid/)
  assert.throws(()=>buildResumePriority(area,[area],grid(),now,0,true),/hours/)
})
