import assert from 'node:assert/strict'
import {test} from 'node:test'
import {sortedMapObjects,workAreaForObject,zoneForObject} from '../src/mapObjectModel.ts'
import type {MapFeature} from '../src/SiteMapView.tsx'

const f=(id:string,label:string,kind:MapFeature['kind']='work_area',source_id?:string):MapFeature=>
  ({id,label,kind,source_id,shape:'polygon',points:[[0,0],[10,0],[0,10]]})

test('sorts every object by type, then natural name, without changing the export',()=>{
  const features=[f('path','Path','transport_path'),f('z','Zone','stay_out'),f('10','Area 10'),f('2','Area 2'),f('dock','Dock','connection')]
  assert.deepEqual(sortedMapObjects(features).map(f=>f.id),['2','10','z','path','dock'])
  assert.equal(features[0].id,'path')
})

test('mower controls require a unique work area; zones and ambiguous names never bind',()=>{
  const area=f('a',' Front '),areas=[{workAreaId:7,name:'front',enabled:true}]
  assert.equal(workAreaForObject(area,[area],areas)?.workAreaId,7)
  assert.equal(workAreaForObject(f('zone','front','stay_out'),[area],areas),null)
  assert.equal(workAreaForObject(area,[area,f('duplicate','front')],areas),null)
  assert.equal(workAreaForObject(area,[area],[...areas,{workAreaId:8,name:'Front'}]),null)
})

test('an explicit exported work-area ID takes priority and must not fall back to another name',()=>{
  const area=f('a','Old name','work_area','7'),areas=[{workAreaId:7,name:'New name'},{workAreaId:8,name:'Old name'}]
  assert.equal(workAreaForObject(area,[area],areas)?.workAreaId,7)
  assert.equal(workAreaForObject({...area,source_id:'9'},[area],areas),null)
  assert.equal(workAreaForObject(area,[area,{...area,id:'duplicate'}],areas),null)
})

test('stay-out zones need a unique UUID or unique name; connections never bind',()=>{
  const id='00000000-1111-4222-8333-000000000001',zone={id,name:'Tree',enabled:true},feature=f('tree','Tree','stay_out')
  assert.equal(zoneForObject(feature,[feature],[zone])?.id,id)
  const byId={...feature,source_id:id.toUpperCase()}
  assert.equal(zoneForObject(byId,[byId],[zone])?.id,id)
  assert.equal(zoneForObject(feature,[feature,{...feature,id:'other'}],[zone]),null)
  assert.equal(zoneForObject(feature,[feature],[zone,{...zone,id:'00000000-1111-4222-8333-000000000002'}]),null)
  assert.equal(zoneForObject({...feature,kind:'connection'},[feature],[zone]),null)
})
