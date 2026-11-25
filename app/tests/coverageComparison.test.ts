import assert from 'node:assert/strict'
import {test} from 'node:test'
import {compareCutCoverage} from '../src/coverageComparison.ts'
import type {MapFeature} from '../src/SiteMapView'

const area=(id:string,left:number,right:number,kind:MapFeature['kind']='work_area'):MapFeature=>({
  id,label:id,kind,shape:'polygon',points:[[left,-50],[right,-50],[right,50],[left,50]],
})
const grid=(cells:{x_mm:number;y_mm:number;subcells:[number,number][]}[])=>({cell_size_mm:250,subcell_size_mm:50,cells})
const time=Date.parse('2026-11-03T14:15:00Z')
const earlier=grid([{x_mm:-250,y_mm:0,subcells:[[4,time]]},{x_mm:0,y_mm:0,subcells:[[0,time],[1,time],[2,time]]}])
const later=grid([{x_mm:0,y_mm:0,subcells:[[0,time+1000],[2,time+1000],[3,time+1000]]}])

test('clips each window to its own map and shows precisely which earlier cuts carry across an edit',()=>{
  const result=compareCutCoverage(earlier,[area('original',-100,150)],later,[area('edited',0,200),area('exclusion',100,125,'stay_out')])
  assert.deepEqual(result.areas,{earlierMm2:10000,laterMm2:6250,retainedMm2:6250,outsideMm2:3750,unknownMm2:8750})
  assert.deepEqual(result.layers.map(({kind,areaMm2})=>[kind,areaMm2]),[['earlier',2500],['both',3750],['later',2500]])
  assert.ok(result.layers.flatMap(layer=>layer.paths).flat().every(([x,y])=>x>=0&&x<=200&&y>=0&&y<=50))
})

test('leaves an empty window unknown and counts overlapping current work areas once',()=>{
  const map=[area('left',0,150),area('right',100,200)]
  const result=compareCutCoverage(grid([]),map,grid([]),map)
  assert.equal(result.areas.unknownMm2,20000)
  assert.ok(result.layers.every(layer=>layer.areaMm2===0&&layer.paths.length===0))
})
